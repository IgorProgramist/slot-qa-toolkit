// The arguments of the Launch settings driver: only what the window offers is accepted.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseArgs, setFreeBets } from '../launch.mjs';

test('a game without free bets has no switch: it is said and nothing is pressed', async () => {
  const said = [];
  const window = { getByRole: () => ({ isVisible: async () => false }) };

  assert.equal(await setFreeBets(window, 5, (...a) => said.push(a.join(' '))), 0);
  assert.match(said[0], /no free bets/);
});

test('a slot, a currency and a folder are needed', () => {
  assert.throws(() => parseArgs(['--slot', 'slot_milk', '--out', 'x']), /--currency/);
});

test('a free bet count the window does not offer is refused', () => {
  assert.throws(() => parseArgs(['--slot', 's', '--currency', 'UAH', '--out', 'x', '--free-bets', '7']), /--free-bets/);
});

test('the defaults are no free bets and one paid spin', () => {
  const args = parseArgs(['--slot', 's', '--currency', 'EUR', '--out', 'x']);

  assert.deepEqual([args.freeBets, args.spins], [0, 1]);
});
