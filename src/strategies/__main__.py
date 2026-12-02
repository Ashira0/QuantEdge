"""Command-line entry point for baseline and benchmark comparisons."""

import argparse
import json
import sys
from pathlib import Path

from src.backtesting.engine import Config
from src.data_engine.candles import Window
from src.execution.models import COST_SCENARIOS, Costs

from .baselines import BASELINES
from .runner import ASSETS, FIXTURE_WINDOW, Comparison, run_comparison


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="synthetic", help="synthetic or the path to a processed dataset manifest")
    parser.add_argument("--asset", choices=ASSETS, default=ASSETS[0])
    parser.add_argument("--timeframe", choices=("1h", "4h"), default="1h")
    parser.add_argument("--native-four-hour", action="store_true")
    parser.add_argument("--start", help="Inclusive UTC ISO timestamp")
    parser.add_argument("--end", help="Exclusive UTC ISO timestamp")
    parser.add_argument("--strategy", choices=("all", *BASELINES), default="all")
    parser.add_argument("--params", type=Path, help="JSON mapping selected strategy IDs to parameter overrides")
    parser.add_argument("--capital", default="10000")
    parser.add_argument("--costs", choices=tuple(COST_SCENARIOS), default="base")
    parser.add_argument("--fee-bps")
    parser.add_argument("--slippage-bps")
    parser.add_argument("--half-spread-bps")
    parser.add_argument("--output", type=Path, default=Path("experiments/runs"))
    args = parser.parse_args()
    try:
        dataset = None if args.dataset == "synthetic" else Path(args.dataset)
        if dataset is not None and (args.start is None or args.end is None):
            raise ValueError("Historical comparisons require explicit start and end timestamps")
        window = Window(args.start or FIXTURE_WINDOW.start, args.end or FIXTURE_WINDOW.end)
        base = COST_SCENARIOS[args.costs]
        costs = Costs(args.fee_bps or base.fee_bps, args.slippage_bps or base.slippage_bps, args.half_spread_bps or base.half_spread_bps)
        spec = Comparison(args.asset, window, Config(initial_cash=args.capital, timeframe=args.timeframe, costs=costs),
                          args.strategy, dataset, args.native_four_hour)
        params = json.loads(args.params.read_text(encoding="utf-8")) if args.params else {}
        result = run_comparison(spec, params, args.output)
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError) as exc:
        print(f"Comparison rejected: {exc}", file=sys.stderr)
        return 1
    print(result.read_text(encoding="utf-8"), end="")
    print(f"Artifacts: {result.parent}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
