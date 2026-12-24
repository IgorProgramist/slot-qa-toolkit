"""How many spins an RTP or hit-frequency check needs, and how wide the answer is after N spins (T12, S3).

    py -3.14 -I TOOLS/spin_stats/stats.py --sigma 10 --points 1 --spins 1000 [--hit 0.25]

Units: `sigma` is the standard deviation of one spin's return in bets (slot volatility); "RTP points" are percents
of the bet (96 % RTP is 0.96 bets). The interval is 95 % (z = 1.96) and assumes independent spins.
"""

from __future__ import annotations

import argparse
import math
import sys
from decimal import ROUND_CEILING, Decimal

Z = 1.96


def std_error(n: int, sigma: float) -> float:
    """Standard error of the mean return of n spins, in bets."""
    return sigma / math.sqrt(n)


def rtp_points_halfwidth(n: int, sigma: float) -> float:
    """Half the width of the 95 % interval of the measured RTP after n spins, in RTP points."""
    return 100 * Z * std_error(n, sigma)


def spins_needed(sigma: float, points: float) -> int:
    """Spins until the measured RTP is within +-points (95 %). Decimal: float noise would add a spin."""
    if sigma <= 0 or points <= 0:
        raise ValueError("sigma and points are positive numbers")
    root = Decimal(100) * Decimal(str(Z)) * Decimal(str(sigma)) / Decimal(str(points))
    return int((root * root).to_integral_value(rounding=ROUND_CEILING))


def hit_range(n: int, p: float) -> tuple[float, float]:
    """95 % range of the number of winning spins out of n, if each wins with probability p."""
    if n <= 0 or not 0 <= p <= 1:
        raise ValueError("n is positive and p is a probability")
    spread = Z * math.sqrt(n * p * (1 - p))
    return max(0.0, n * p - spread), min(float(n), n * p + spread)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sigma", type=float, required=True)
    parser.add_argument("--points", type=float, default=1.0)
    parser.add_argument("--spins", type=int, default=1000)
    parser.add_argument("--hit", type=float)
    args = parser.parse_args(argv)
    if args.spins < 1 or not all(math.isfinite(v) for v in (args.sigma, args.points)):
        print("spins is at least 1; sigma and points are finite numbers", file=sys.stderr)
        return 2
    try:
        print(f"RTP within +-{args.points:g} RTP points (95 %): {spins_needed(args.sigma, args.points):,} spins")
        print(f"after {args.spins:,} spins the RTP is known to +-{rtp_points_halfwidth(args.spins, args.sigma):.1f} RTP points")
        if args.hit is not None:
            low, high = hit_range(args.spins, args.hit)
            print(f"winning spins out of {args.spins:,} at hit rate {args.hit:g}: {low:.0f} to {high:.0f}")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
