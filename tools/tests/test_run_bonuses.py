"""BCMD: one command buys every bonus of a slot, one checked run each, and stops at the first failure."""

import json
import sys
from pathlib import Path

from common.config import FIXTURE_PATH
from run_bonuses import load_plans, main, planned_buy, purchase, run_bonuses
from slot_inventory.inventory import SLOTS_PATH, CaptureRun, Slot, load_slots

SLOT = Slot("slot_milk", "https://atata.games/games/slot_milk/play")  # guard-allow
PLAN = {"open": "@743,718", "buys": {"standard": "10 USD", "premium": "15 USD"}}


def bought_round(lines: list[str], stake: float | None, mode: str = "buy_x") -> list[str]:
    """The recorded frames with the spin answer of a purchase; stake None: the answer never came (a cut took it)."""
    out = []
    for line in lines:
        frame = json.loads(line)
        payload = frame["payload"]
        if frame["dir"] == "in" and payload.startswith("43/slot,") and '"event":"spin"' in payload:
            if stake is None:
                continue
            head, body = payload.split("[", 1)
            answer = json.loads("[" + body)
            answer[0]["data"].update(mode=mode, stake=stake)
            frame["payload"] = head + json.dumps(answer, separators=(",", ":"))
            line = json.dumps(frame) + "\n"
        out.append(line)
    return [json.dumps(dict(json.loads(line), seq=number)) + "\n" for number, line in enumerate(out)]


class FakeCapture:
    """Writes real recorded frames (one spin); `fail_on` names the call that fails, `empty_on` the one that buys nothing."""

    def __init__(self, fail_on: int = 0, empty_on: int = 0, unanswered_on: int = 0, stake: float | None = None,
                 mode: str = "buy_x") -> None:
        self.fail_on, self.empty_on, self.calls = fail_on, empty_on, []
        self.unanswered_on, self.stake, self.mode = unanswered_on, stake, mode

    def __call__(self, slot: Slot, out_dir: Path, spins: int, extra: tuple[str, ...] = ()) -> CaptureRun:
        self.calls.append((out_dir.name, spins, extra))
        out_dir.mkdir(parents=True)
        lines = FIXTURE_PATH.read_text(encoding="utf-8").splitlines(keepends=True)
        price = float(extra[1].split("|")[-1].split()[0])
        stake = None if len(self.calls) == self.unanswered_on else (self.stake or price)
        lines = bought_round(lines, stake, self.mode)
        if len(self.calls) == self.empty_on:
            lines = lines[:6]  # the handshake and initial_state only
        (out_dir / "frames.jsonl").write_text("".join(lines), encoding="utf-8")
        if len(self.calls) == self.fail_on:
            return CaptureRun(7, None, "STALL: the bonus did not move")
        return CaptureRun(0, 77, "")


def _run(tmp_path, fake, **kwargs):
    lines: list[str] = []
    code = run_bonuses(SLOT, PLAN, "2026-12-22", tmp_path / "evidence", tmp_path / "videos", capture=fake,
                       sleep=lambda seconds: None, log=lines.append, **kwargs)
    return code, "\n".join(lines)


def test_every_buy_is_its_own_run_with_the_store_point_the_price_and_its_own_video(tmp_path):
    fake = FakeCapture()

    code, output = _run(tmp_path, fake)

    assert code == 0
    assert [(name, spins) for name, spins, _ in fake.calls] == [("2026-12-22_buy_standard", 0), ("2026-12-22_buy_premium", 0)]
    assert fake.calls[0][2] == ("--press", "@743,718|10 USD", "--video", str(tmp_path / "videos" / "slot_milk_2026-12-22_buy_standard"),
                               "--exact-press")
    assert "standard: bought mode=buy_x stake=10.0" in output and "premium: bought" in output


def test_the_first_failed_run_stops_the_series(tmp_path):
    fake = FakeCapture(fail_on=1)

    code, output = _run(tmp_path, fake)

    assert code == 1 and len(fake.calls) == 1
    assert "standard: FAILED" in output and "premium: not run" in output


def test_a_run_that_bought_nothing_is_a_failure(tmp_path):
    fake = FakeCapture(empty_on=1)

    code, output = _run(tmp_path, fake)

    assert code == 1 and len(fake.calls) == 1 and "nothing was bought" in output


def test_only_the_named_bonuses_run_and_a_wrong_name_runs_none(tmp_path):
    fake = FakeCapture()
    code, _ = _run(tmp_path, fake, only=["premium"])
    assert code == 0 and [c[0] for c in fake.calls] == ["2026-12-22_buy_premium"]

    fake = FakeCapture()
    code, output = _run(tmp_path, fake, only=["gold"])
    assert code == 2 and not fake.calls and "gold" in output


def test_with_a_cut_the_runs_are_named_reconnect_and_pass_the_cut_on(tmp_path):
    fake = FakeCapture()

    _run(tmp_path, fake, only=["standard"], drop_after_spin=800)

    name, _, extra = fake.calls[0]
    assert name == "2026-12-22_reconnect_standard" and extra[-2:] == ("--drop-after-spin", "800")
    assert extra[3].endswith("slot_milk_2026-12-22_reconnect_standard")


def test_the_committed_plans_name_only_known_slots_and_every_buy_has_a_button():
    known = {slot.slug for slot in load_slots(SLOTS_PATH)}
    plans = load_plans()

    assert plans and set(plans) <= known
    assert all(plan["open"] and plan["buys"] and all(plan["buys"].values()) for plan in plans.values())


def test_a_slot_with_no_plan_is_a_usage_error(capsys):
    assert main(["slot_minotaur_temple"]) == 2
    assert "no bonus plan" in capsys.readouterr().err


def test_a_bet_whose_answer_never_came_is_not_a_bought_bonus(tmp_path):
    code, output = _run(tmp_path, FakeCapture(unanswered_on=1))

    assert code == 1 and "standard: FAILED" in output and "not confirmed" in output


def test_a_round_bought_at_another_price_or_as_a_plain_spin_is_a_failure(tmp_path):
    code, output = _run(tmp_path / "price", FakeCapture(stake=15.0))
    assert code == 1 and "the plan says 10" in output

    code, output = _run(tmp_path / "plain", FakeCapture(mode="base"))
    assert code == 1 and "mode=base" in output


def test_every_run_of_a_bonus_has_its_own_video_folder(tmp_path):
    fake = FakeCapture()
    _run(tmp_path, fake, only=["standard"])
    _run(tmp_path, fake, only=["standard"])

    videos = [extra[3] for _, _, extra in fake.calls]
    assert videos[0].endswith("buy_standard") and videos[1].endswith("buy_standard2")


def test_an_empty_list_of_bonuses_is_not_every_bonus(monkeypatch, capsys):
    monkeypatch.setattr("run_bonuses.run_live", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not run")))

    assert main(["slot_milk", "--only", ""]) == 2


def test_frames_that_cannot_be_read_are_a_failed_run_not_a_crash(tmp_path):
    class Broken(FakeCapture):
        def __call__(self, slot, out_dir, spins, extra=()):
            run = super().__call__(slot, out_dir, spins, extra)
            (out_dir / "frames.jsonl").write_text("not a frame\n", encoding="utf-8")
            return run

    code, output = _run(tmp_path, Broken())

    assert code != 0 and "standard: FAILED" in output and "premium: not run" in output


def test_every_bonus_of_every_slot_is_planned_with_its_price_and_server_mode() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test_cases"))
    import kit

    plans = load_plans()
    for slot in kit.slots():
        buys = slot.config.buy if slot.config else {}
        if not buys:
            assert slot.name not in plans, slot.name
            continue
        planned = [planned_buy(buy) for buy in plans[slot.name]["buys"].values()]
        # The usual bet is 0.5 USD: the price on the button is 0.5 times the cost of the config.
        assert {mode: price for price, mode in planned} == {m: f"{(cost / 2).normalize():f} USD" for m, cost in buys.items()}, slot.name


def test_a_point_read_on_another_screen_is_not_pressed(capsys) -> None:
    plans = load_plans()
    assert all(plan.get("viewport") == "1920x1080" for plan in plans.values() if plan["open"].startswith("@"))

    assert main(["slot_milk", "--viewport", "1280x720"]) == 2
    assert "1280x720" in capsys.readouterr().err

def test_a_second_spin_request_fails_the_purchase(tmp_path) -> None:
    lines = bought_round(FIXTURE_PATH.read_text(encoding="utf-8").splitlines(keepends=True), 10.0)
    requests = [line for line in lines if json.loads(line)["dir"] == "out" and '["spin",' in json.loads(line)["payload"]]
    frames = tmp_path / "frames.jsonl"
    again = [dict(json.loads(requests[0]), seq=len(lines))]
    frames.write_text("".join(lines) + "".join(json.dumps(frame) + "\n" for frame in again), encoding="utf-8")

    bought, what = purchase(frames, "10 USD")

    assert bought is False and "two bets" in what
