from __future__ import annotations

import csv
from collections import Counter
import json
import math
from pathlib import Path
import statistics
from typing import Iterable


PERCENTILES = (25, 50, 75, 90, 95)


def _percentile(values: list[float], percentile: int) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * percentile / 100
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize(values: Iterable[float]) -> dict[str, float | int | None]:
    data = list(values)
    if not data:
        return {"n": 0}
    result: dict[str, float | int | None] = {
        "n": len(data),
        "mean": statistics.fmean(data),
        "median": statistics.median(data),
        "min": min(data),
        "max": max(data),
        "variance": statistics.variance(data) if len(data) > 1 else 0.0,
        "standard_deviation": statistics.stdev(data) if len(data) > 1 else 0.0,
    }
    result["coefficient_of_variation"] = (
        result["standard_deviation"] / result["mean"] if result["mean"] else None
    )
    for percentile in PERCENTILES:
        result[f"p{percentile}"] = _percentile(data, percentile)
    return result


def _load_trials(experiment_dir: Path) -> list[dict[str, object]]:
    trials: list[dict[str, object]] = []
    for line in (experiment_dir / "trials.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            trials.append(json.loads(line))
    return trials


def _failure_stage(trial: dict[str, object]) -> str:
    prime_returncode = trial.get("prime_returncode")
    if isinstance(prime_returncode, int) and prime_returncode != 0:
        return "prime"
    returncode = trial.get("returncode")
    if isinstance(returncode, int) and returncode != 0:
        return "build"
    product = trial.get("product_validation")
    if isinstance(product, dict) and product.get("returncode") != 0:
        return "product"
    return "unknown"


def experiment_status(experiment_dir: Path) -> dict[str, object]:
    config = json.loads((experiment_dir / "config.json").read_text(encoding="utf-8"))
    trials = _load_trials(experiment_dir)
    expected = int(config["trials"]) * len(config["systems"]) * len(config["scenarios"])
    expected_keys = {
        (trial, system, scenario)
        for trial in range(1, int(config["trials"]) + 1)
        for system in config["systems"]
        for scenario in config["scenarios"]
    }
    actual_keys = [
        (trial.get("trial"), trial.get("system"), trial.get("scenario"))
        for trial in trials
    ]
    key_counts = Counter(actual_keys)
    duplicate_keys = [list(key) for key, count in key_counts.items() if count > 1]
    unexpected_keys = [list(key) for key in key_counts if key not in expected_keys]
    missing_keys = [list(key) for key in sorted(expected_keys - set(key_counts))]
    successful = [trial for trial in trials if trial.get("success") is True]
    failed = [trial for trial in trials if trial.get("success") is not True]

    output_groups: dict[tuple[object, object], dict[str, str]] = {}
    for trial in successful:
        validation = trial.get("product_validation")
        if not isinstance(validation, dict) or not isinstance(validation.get("stdout"), str):
            continue
        key = (trial.get("trial"), trial.get("scenario"))
        output_groups.setdefault(key, {})[str(trial.get("system"))] = str(
            validation["stdout"]
        )
    output_mismatches = []
    for (trial_number, scenario), outputs in sorted(output_groups.items()):
        if len(outputs) == len(config["systems"]) and len(set(outputs.values())) > 1:
            output_mismatches.append(
                {"trial": trial_number, "scenario": scenario, "outputs": outputs}
            )

    public_api_output_mismatches = []
    if "clean" in config["scenarios"] and "shared_public_api" in config["scenarios"]:
        by_system_trial: dict[tuple[object, object], dict[str, str]] = {}
        for trial in successful:
            validation = trial.get("product_validation")
            if not isinstance(validation, dict) or not isinstance(validation.get("stdout"), str):
                continue
            if trial.get("scenario") not in {"clean", "shared_public_api"}:
                continue
            key = (trial.get("trial"), trial.get("system"))
            by_system_trial.setdefault(key, {})[str(trial["scenario"])] = str(
                validation["stdout"]
            )
        for (trial_number, system), outputs in sorted(by_system_trial.items()):
            if (
                "clean" in outputs
                and "shared_public_api" in outputs
                and outputs["clean"] == outputs["shared_public_api"]
            ):
                public_api_output_mismatches.append(
                    {"trial": trial_number, "system": system, "output": outputs["clean"]}
                )

    failure_stages = {"prime": 0, "build": 0, "product": 0, "unknown": 0}
    for trial in failed:
        failure_stages[_failure_stage(trial)] += 1
    complete = (
        len(trials) == expected
        and not duplicate_keys
        and not unexpected_keys
        and not missing_keys
    )
    return {
        "expected_trials": expected,
        "recorded_trials": len(trials),
        "successful_trials": len(successful),
        "failed_trials": len(failed),
        "missing_trials": max(0, expected - len(trials)),
        "missing_keys": missing_keys,
        "unexpected_keys": unexpected_keys,
        "duplicate_keys": duplicate_keys,
        "complete": complete,
        "failure_stages": failure_stages,
        "product_output_mismatches": output_mismatches,
        "public_api_output_mismatches": public_api_output_mismatches,
        "valid": (
            complete
            and not failed
            and not output_mismatches
            and not public_api_output_mismatches
        ),
    }


def _metric_values(
    trials: list[dict[str, object]], system: str, scenario: str, metric: str
) -> list[float]:
    values = []
    for trial in trials:
        if trial["system"] != system or trial["scenario"] != scenario:
            continue
        value = trial.get("metrics", {}).get(metric)
        if isinstance(value, (int, float)):
            values.append(float(value))
    return values


def analyze_experiment(experiment_dir: Path) -> tuple[Path, Path]:
    all_trials = _load_trials(experiment_dir)
    trials = [trial for trial in all_trials if trial.get("success") is True]
    config = json.loads((experiment_dir / "config.json").read_text(encoding="utf-8"))
    status = experiment_status(experiment_dir)
    metrics = (
        "wall_time_seconds",
        "time_cpu_seconds",
        "sampled_tree_cpu_seconds",
        "peak_tree_rss_bytes",
        "work_units_executed",
        "compile_tasks_executed",
        "build_output_bytes",
        "final_product_bytes",
    )
    rows: list[dict[str, object]] = []
    clean_baselines: dict[str, float] = {}
    for system in config["systems"]:
        clean_units = _metric_values(trials, system, "clean", "work_units_executed")
        if clean_units:
            clean_baselines[system] = statistics.median(clean_units)
        for scenario in config["scenarios"]:
            for metric in metrics:
                summary = summarize(_metric_values(trials, system, scenario, metric))
                rows.append({"system": system, "scenario": scenario, "metric": metric, **summary})
            baseline = clean_baselines.get(system)
            units = _metric_values(trials, system, scenario, "work_units_executed")
            reuse = (
                [0.0 for _ in units]
                if scenario == "clean"
                else [max(0.0, 1.0 - value / baseline) for value in units]
                if baseline
                else []
            )
            rows.append(
                {
                    "system": system,
                    "scenario": scenario,
                    "metric": "work_reuse_ratio",
                    **summarize(reuse),
                }
            )

    csv_path = experiment_dir / "summary.csv"
    fieldnames = [
        "system",
        "scenario",
        "metric",
        "n",
        "mean",
        "median",
        "p25",
        "p50",
        "p75",
        "p90",
        "p95",
        "min",
        "max",
        "variance",
        "standard_deviation",
        "coefficient_of_variation",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    def median_for(system: str, scenario: str, metric: str) -> float | None:
        values = _metric_values(trials, system, scenario, metric)
        return statistics.median(values) if values else None

    report = [
        f"# {config['experiment_name']} results",
        "",
        "## Validity",
        "",
        f"Overall status: **{'VALID' if status['valid'] else 'INVALID'}**.",
        "",
        (
            f"Scheduled: **{status['expected_trials']}**; recorded: "
            f"**{status['recorded_trials']}**; successful: "
            f"**{status['successful_trials']}**; failed: "
            f"**{status['failed_trials']}**; missing: **{status['missing_trials']}**."
        ),
        "",
        "| System | Scenario | Success | Failed | Prime failures | Build failures | Product failures |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for system in config["systems"]:
        for scenario in config["scenarios"]:
            selected = [
                trial
                for trial in all_trials
                if trial.get("system") == system and trial.get("scenario") == scenario
            ]
            failures = [trial for trial in selected if trial.get("success") is not True]
            stages = [_failure_stage(trial) for trial in failures]
            report.append(
                f"| {system} | {scenario} | "
                f"{sum(trial.get('success') is True for trial in selected)} | "
                f"{len(failures)} | {stages.count('prime')} | {stages.count('build')} | "
                f"{stages.count('product')} |"
            )
    if status["product_output_mismatches"]:
        report.extend(
            [
                "",
                "Cross-system product-output mismatches were detected; see the JSON trial records.",
            ]
        )
    if status["public_api_output_mismatches"]:
        report.extend(
            [
                "",
                "Shared-public-API output did not change from clean for these trials; see the JSON trial records.",
            ]
        )
    for label in ("missing_keys", "unexpected_keys", "duplicate_keys"):
        if status[label]:
            report.extend(["", f"Trial-key anomalies (`{label}`): `{status[label]}`."])
    report.extend(
        [
            "",
            "## Median wall time and work reuse",
            "",
            "| System | Scenario | Wall time (s) | CPU time (s) | Peak tree RSS (MiB) | Work units | Reuse |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for system in config["systems"]:
        baseline = clean_baselines.get(system)
        for scenario in config["scenarios"]:
            wall = median_for(system, scenario, "wall_time_seconds")
            cpu = median_for(system, scenario, "time_cpu_seconds")
            rss = median_for(system, scenario, "peak_tree_rss_bytes")
            units = median_for(system, scenario, "work_units_executed")
            reuse = (
                0.0
                if scenario == "clean" and units is not None
                else max(0.0, 1.0 - units / baseline)
                if baseline and units is not None
                else None
            )
            report.append(
                "| {system} | {scenario} | {wall} | {cpu} | {rss} | {units} | {reuse} |".format(
                    system=system,
                    scenario=scenario,
                    wall=f"{wall:.3f}" if wall is not None else "—",
                    cpu=f"{cpu:.3f}" if cpu is not None else "—",
                    rss=f"{rss / 1_048_576:.1f}" if rss is not None else "—",
                    units=f"{units:.0f}" if units is not None else "—",
                    reuse=f"{reuse:.1%}" if reuse is not None else "—",
                )
            )
    report.extend(
        [
            "",
            "## Interpretation guardrails",
            "",
            "- Work-unit counts are comparable across scenarios within a build system, not as absolute Bazel-versus-XCBuild counts.",
            "- Reuse is normalized against that build system's median clean work count. It is work avoided, not a claim that XCBuild exposes a Bazel-equivalent action-cache hit.",
            "- `/usr/bin/time` CPU is retained with sampled process-tree CPU. Bazel BEP timing is also preserved in raw trial data.",
            "- ProcessInfo thermal state describes OS thermal pressure; it is not ambient or die temperature.",
            "",
        ]
    )
    report_path = experiment_dir / "report.md"
    report_path.write_text("\n".join(report), encoding="utf-8")
    return csv_path, report_path
