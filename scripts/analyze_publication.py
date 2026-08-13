#!/usr/bin/env python3
"""Aggregate the sanitized result directories for the amended paper matrix."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import statistics
from typing import Iterable

from swiftbuildbench.analyze import experiment_status, summarize


METRICS = (
    "wall_time_seconds",
    "time_cpu_seconds",
    "sampled_tree_cpu_seconds",
    "peak_tree_rss_bytes",
    "work_units_executed",
    "compile_tasks_executed",
    "build_output_bytes",
    "final_product_bytes",
)


def _trials(path: Path) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for line in (path / "trials.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            result.append(json.loads(line))
    return result


def _write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _values(rows: Iterable[dict[str, object]], key: str) -> list[float]:
    return [float(row[key]) for row in rows if isinstance(row.get(key), (int, float))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="sanitized experiment directories")
    parser.add_argument("--output", type=Path, default=Path("data/publication-v1/analysis"))
    parser.add_argument("--allow-invalid", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    raw_rows: list[dict[str, object]] = []
    statuses: list[dict[str, object]] = []
    for experiment_arg in args.inputs:
        experiment = experiment_arg.resolve()
        config = json.loads((experiment / "config.json").read_text(encoding="utf-8"))
        status = experiment_status(experiment)
        statuses.append({"experiment": experiment.name, "status": status})
        if not status["valid"] and not args.allow_invalid:
            raise SystemExit(f"invalid experiment: {experiment}")
        workload = config["workload"]
        for trial in _trials(experiment):
            if trial.get("success") is not True:
                continue
            metrics = trial.get("metrics")
            if not isinstance(metrics, dict):
                continue
            row: dict[str, object] = {
                "experiment": experiment.name,
                "module_count": workload["module_count"],
                "graph_shape": workload["graph_shape"],
                "trial": trial.get("trial"),
                "system": trial.get("system"),
                "scenario": trial.get("scenario"),
            }
            row.update({metric: metrics.get(metric) for metric in METRICS})
            raw_rows.append(row)

    raw_fields = ["experiment", "module_count", "graph_shape", "trial", "system", "scenario", *METRICS]
    _write_csv(output / "trials.csv", raw_rows, raw_fields)
    summary_rows: list[dict[str, object]] = []
    groups: dict[tuple[object, object, object], list[dict[str, object]]] = {}
    for row in raw_rows:
        groups.setdefault((row["module_count"], row["system"], row["scenario"]), []).append(row)
    for (module_count, system, scenario), rows in sorted(groups.items(), key=str):
        for metric in METRICS:
            stats = summarize(_values(rows, metric))
            summary_rows.append({"module_count": module_count, "system": system, "scenario": scenario, "metric": metric, **stats})
    summary_fields = ["module_count", "system", "scenario", "metric", "n", "mean", "median", "p25", "p50", "p75", "p90", "p95", "min", "max", "variance", "standard_deviation", "coefficient_of_variation"]
    _write_csv(output / "summary.csv", summary_rows, summary_fields)

    paired: dict[tuple[object, object, object], dict[str, dict[str, object]]] = {}
    for row in raw_rows:
        paired.setdefault((row["module_count"], row["scenario"], row["trial"]), {})[str(row["system"])] = row
    effect_rows: list[dict[str, object]] = []
    for (module_count, scenario, trial), systems in sorted(paired.items(), key=str):
        bazel = systems.get("bazel")
        xcode = systems.get("xcode")
        if not bazel or not xcode:
            continue
        bazel_wall = bazel.get("wall_time_seconds")
        xcode_wall = xcode.get("wall_time_seconds")
        if isinstance(bazel_wall, (int, float)) and isinstance(xcode_wall, (int, float)) and bazel_wall > 0:
            effect_rows.append({"module_count": module_count, "scenario": scenario, "trial": trial, "xcode_minus_bazel_seconds": xcode_wall - bazel_wall, "xcode_over_bazel": xcode_wall / bazel_wall})
    _write_csv(output / "paired_effects.csv", effect_rows, ["module_count", "scenario", "trial", "xcode_minus_bazel_seconds", "xcode_over_bazel"])

    (output / "matrix-status.json").write_text(json.dumps(statuses, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    line_end = r"\\"
    tex_lines = [
        "% Generated by scripts/analyze_publication.py; do not edit by hand.",
        "\\begin{table*}[t]",
        "\\caption{Median wall-clock time by module count and scenario.}",
        "\\label{tab:wall-time}",
        "\\centering",
        "\\begin{tabular}{llrrrrrr}",
        "\\toprule",
        "System & Scenario & 50 & 250 & 500 & Mean & p90 & $n$ " + line_end,
        "\\midrule",
    ]
    for system in ("bazel", "xcode"):
        for scenario in ("clean", "noop", "leaf_implementation", "shared_implementation", "shared_public_api"):
            medians: list[float] = []
            p90s: list[float] = []
            ns: list[int] = []
            cells: list[str] = []
            for count in (50, 250, 500):
                match = next((row for row in summary_rows if row["module_count"] == count and row["system"] == system and row["scenario"] == scenario and row["metric"] == "wall_time_seconds"), None)
                if match and isinstance(match.get("median"), (int, float)):
                    cells.append(f"{float(match['median']):.3f}")
                    medians.append(float(match["median"]))
                    p90s.append(float(match.get("p90", match["median"])))
                    ns.append(int(match.get("n", 0)))
                else:
                    cells.append("--")
            mean = f"{statistics.fmean(medians):.3f}" if medians else "--"
            p90 = f"{max(p90s):.3f}" if p90s else "--"
            n_value = min(ns) if ns else 0
            escaped_scenario = scenario.replace("_", r"\_")
            tex_lines.append(f"{system} & {escaped_scenario} & {' & '.join(cells)} & {mean} & {p90} & {n_value} " + line_end)
    tex_lines += ["\\bottomrule", "\\end{tabular}", "\\end{table*}", ""]
    generated = Path(__file__).resolve().parents[1] / "paper" / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    (generated / "results.tex").write_text("\n".join(tex_lines), encoding="utf-8")
    print(json.dumps({"output": str(output), "successful_rows": len(raw_rows), "paired_rows": len(effect_rows)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
