"""Export private Phase 5 tables, comparisons and plots from frozen runner artifacts."""

import csv
import io
import json
import os
from pathlib import Path

import pandas as pd

from src.data_engine.storage import atomic_write

LABELS = {"cash": "Cash", "buy-and-hold-95": "Passive 95%", "buy-and-hold-full": "Passive full",
          "ema-crossover": "EMA", "z-score": "Z-score", "donchian-breakout": "Donchian"}
YEARS = (2021, 2022, 2023)


def annual_calendar_returns(equity: pd.Series) -> dict[int, float | None]:
    boundaries = [pd.Timestamp(year=year, month=1, day=1, tz="UTC") for year in (*YEARS, 2024)]
    return {year: float(equity[end] / equity[start] - 1) if start in equity and end in equity else None
            for year, start, end in zip(YEARS, boundaries[:-1], boundaries[1:], strict=True)}


def _collect(summaries: dict[str, Path]) -> tuple[list[dict], dict[str, dict[str, pd.Series]], str]:
    rows, paths, kinds = [], {}, set()
    for experiment, summary_path in summaries.items():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        kinds.add(summary["data_kind"])
        paths[experiment] = {}
        for strategy in LABELS:
            source = json.loads((summary_path.parent / f"{strategy}.json").read_text(encoding="utf-8"))
            equity = source["equity"]
            series = pd.Series([float(point["equity"]) for point in equity],
                               index=pd.to_datetime([point["timestamp"] for point in equity], utc=True))
            paths[experiment][strategy] = series
            metrics = summary["summary"][strategy]
            costs = metrics["fees"] + metrics["slippage_cost"] + metrics["spread_cost"]
            rows.append({"experiment": experiment, "asset": summary["asset"], "timeframe": summary["config"]["timeframe"],
                         "strategy": strategy, "run_id": summary["run_id"], **metrics, "execution_costs_usdt": costs,
                         "execution_costs_over_initial_equity": costs / float(metrics["starting_equity"]),
                         **{f"return_{year}": value for year, value in annual_calendar_returns(series).items()}})
    if kinds == {"historical"} and set(summaries) == {"EXP-001", "EXP-002", "EXP-003", "EXP-004"}:
        return rows, paths, "Private · 2021–2023 exploratory in-sample evaluation"
    if kinds == {"synthetic"}:
        return rows, paths, "Synthetic engineering validation only"
    raise ValueError("Report requires the complete registered historical set or synthetic fixtures only")


def _csv(path: Path, records: list[dict]) -> None:
    content = io.StringIO(newline="")
    writer = csv.DictWriter(content, records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    atomic_write(path, content.getvalue().encode("utf-8"))


def _charts(output: Path, rows: list[dict], paths: dict[str, dict[str, pd.Series]], label: str) -> None:
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter

    records = {(record["experiment"], record["strategy"]): record for record in rows}
    for title, filename in (("Equity curves", "equity"), ("Candle-close drawdown from peak", "drawdown"),
                            ("Calendar-year returns", "annual_returns"), ("Execution costs", "transaction_costs")):
        figure = Figure(figsize=(12, 8), layout="constrained")
        FigureCanvasAgg(figure)
        axes = figure.subplots(2, 2)
        for axis, (experiment, strategies) in zip(axes.flat, paths.items(), strict=True):
            first = records[experiment, "cash"]
            axis.set_title(f"{experiment} · {first['asset']} · {first['timeframe']}")
            axis.grid(axis="y", alpha=0.25)
            if filename == "transaction_costs":
                labels = [LABELS[strategy] for strategy in strategies]
                fees = [records[experiment, strategy]["fees"] for strategy in strategies]
                slips = [records[experiment, strategy]["slippage_cost"] for strategy in strategies]
                spreads = [records[experiment, strategy]["spread_cost"] for strategy in strategies]
                axis.bar(labels, fees, label="Fees")
                axis.bar(labels, slips, bottom=fees, label="Adverse slippage")
                if any(spreads):
                    axis.bar(labels, spreads, bottom=[a + b for a, b in zip(fees, slips, strict=True)], label="Spread")
                axis.tick_params(axis="x", labelrotation=20)
                axis.set_ylabel("USDT")
            else:
                for index, (strategy, series) in enumerate(strategies.items()):
                    if filename == "annual_returns":
                        values = [records[experiment, strategy][f"return_{year}"] for year in YEARS]
                        observed = [(year, value) for year, value in zip(YEARS, values, strict=True) if value is not None]
                        axis.bar([year + (index - 2.5) * 0.12 for year, _ in observed],
                                 [value for _, value in observed], width=0.12, label=LABELS[strategy])
                        axis.set_xticks(YEARS)
                    else:
                        values = series / series.cummax() - 1 if filename == "drawdown" else series
                        axis.plot(values.index, values, linewidth=1.05, label=LABELS[strategy])
                if filename in {"drawdown", "annual_returns"}:
                    axis.yaxis.set_major_formatter(PercentFormatter(1))
                else:
                    axis.set_ylabel("USDT")
        handles, labels = axes[0, 0].get_legend_handles_labels()
        figure.legend(handles, labels, loc="outside lower center", ncols=3 if filename == "transaction_costs" else 6)
        figure.suptitle(f"{title} — {label}")
        png = io.BytesIO()
        figure.savefig(png, format="png", dpi=125)
        atomic_write(output / f"{filename}.png", png.getvalue())


def _interpretation(rows: list[dict]) -> list[str]:
    paragraphs = []
    for exp in dict.fromkeys(row["experiment"] for row in rows):
        group = [row for row in rows if row["experiment"] == exp]
        passive = next(row for row in group if row["strategy"] == "buy-and-hold-95")
        full = next(row for row in group if row["strategy"] == "buy-and-hold-full")
        candidates = [row for row in group if row["strategy"] in {"ema-crossover", "z-score", "donchian-breakout"}]
        positive = [LABELS[row["strategy"]] for row in candidates if row["total_net_return"] > 0]
        higher_sharpe = [LABELS[row["strategy"]] for row in candidates if all(value is not None for value in (row["sharpe"], passive["sharpe"], full["sharpe"]))
                         and row["sharpe"] > max(passive["sharpe"], full["sharpe"])]
        costly = max(candidates, key=lambda row: row["execution_costs_usdt"])
        paragraphs.extend([f"- **{exp} · {passive['asset']} · {passive['timeframe']}.** Positive net return among active strategies: "
                           f"{', '.join(positive) or 'none'}. Higher Sharpe than both passive benchmarks: {', '.join(higher_sharpe) or 'none'}. "
                           f"{LABELS[costly['strategy']]} incurred the largest estimated execution costs at "
                           f"{costly['execution_costs_usdt']:,.2f} USDT, {costly['execution_costs_over_initial_equity']:.1%} of starting equity, "
                           f"with turnover of {costly['turnover']:.2f}. Mean allocation among active strategies ranged from "
                           f"{min(row['mean_close_allocation'] for row in candidates):.1%} to {max(row['mean_close_allocation'] for row in candidates):.1%}, "
                           f"and the 95% passive benchmark averaged {passive['mean_close_allocation']:.1%}."])
    return paragraphs


def export_research(summaries: dict[str, Path], output: Path, report: Path) -> Path:
    rows, paths, label = _collect(summaries)
    _csv(output / "strategy_performance.csv", rows)
    cost_fields = ("experiment", "asset", "timeframe", "strategy", "fees", "slippage_cost", "spread_cost",
                   "execution_costs_usdt", "execution_costs_over_initial_equity", "turnover")
    _csv(output / "transaction_costs.csv", [{key: row[key] for key in cost_fields} for row in rows])
    _charts(output, rows, paths, label)
    base = Path(os.path.relpath(output, report.parent)).as_posix()
    lines = ["# Phase 5 initial development research", "", f"**{label}.**", "",
             f"Completed {len(rows)} independent strategy and benchmark evaluations. Each account starts with 10,000 USDT. "
             "Fees are 10 bps per executed side and slippage is 5 bps with zero separate spread. These are assumptions. Cash Sharpe and Sortino are undefined.",
             "", "## Complete results", "", f"- [All performance metrics and annual returns]({base}/strategy_performance.csv)",
             f"- [Equity curves]({base}/equity.png)", f"- [Drawdown comparisons]({base}/drawdown.png)",
             f"- [Annual returns]({base}/annual_returns.png)",
             f"- [Cost summary]({base}/transaction_costs.csv) and [cost comparison]({base}/transaction_costs.png)",
             "", "## Comparisons", "", *_interpretation(rows), "", "## Reading the evidence", "",
             "Compare asset and timeframe results separately using matched strategy rules. Candle lookbacks span different elapsed times at different resolutions. "
             "Calendar-year returns use exact year boundary equity marks. Starting and ending equity include open positions marked to the final valid close. "
             "The detailed CSV leaves mathematically undefined metrics blank. The terminal 2024-01-01 mark is from the last 2023 candle.",
             "", "These simulations use one venue and a stablecoin quote. Fixed fees and slippage omit order-book depth, latency, changing spreads, and venue rules. "
             "Exposure differs across accounts and may explain part of their risk differences. Statistical significance and a sustainable edge require separate evidence. "
             "No 2024–2025 strategy validation or 2026 holdout evaluation was performed."]
    atomic_write(report, ("\n".join(lines) + "\n").encode("utf-8"))
    return report
