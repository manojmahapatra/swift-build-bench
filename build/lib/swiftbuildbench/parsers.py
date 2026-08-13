from __future__ import annotations

import json
from pathlib import Path
import re


def _number(value: object) -> int:
    if value in (None, ""):
        return 0
    return int(value)


def _duration_seconds(value: object) -> float:
    if not isinstance(value, dict):
        return 0.0
    seconds = float(value.get("seconds", 0))
    nanos = float(value.get("nanos", 0))
    return seconds + nanos / 1_000_000_000


def parse_bazel_bep(path: Path) -> dict[str, object]:
    result: dict[str, object] = {
        "work_units_executed": None,
        "compile_tasks_executed": None,
        "link_tasks_executed": None,
        "native_remote_cache_hits": 0,
        "build_tool_wall_time_seconds": None,
        "build_tool_cpu_time_seconds": None,
        "action_cpu_time_seconds": None,
    }
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        metrics = event.get("buildMetrics")
        if not isinstance(metrics, dict):
            continue
        summary = metrics.get("actionSummary", {})
        if isinstance(summary, dict):
            result["work_units_executed"] = _number(summary.get("actionsExecuted"))
            compile_actions = 0
            link_actions = 0
            action_cpu = 0.0
            for datum in summary.get("actionData", []):
                if not isinstance(datum, dict):
                    continue
                mnemonic = str(datum.get("mnemonic", ""))
                executed = _number(datum.get("actionsExecuted"))
                if "SwiftCompile" in mnemonic or "SwiftEmitModule" in mnemonic:
                    compile_actions += executed
                if "SwiftLink" in mnemonic or mnemonic in {"CppLink", "ObjcLink"}:
                    link_actions += executed
                action_cpu += _duration_seconds(datum.get("userTime"))
                action_cpu += _duration_seconds(datum.get("systemTime"))
            result["compile_tasks_executed"] = compile_actions
            result["link_tasks_executed"] = link_actions
            result["action_cpu_time_seconds"] = action_cpu
            runner_counts = summary.get("runnerCount", [])
            result["native_remote_cache_hits"] = sum(
                _number(item.get("count"))
                for item in runner_counts
                if isinstance(item, dict) and item.get("name") == "remote cache hit"
            )
        timing = metrics.get("timingMetrics", {})
        if isinstance(timing, dict):
            if "wallTimeInMs" in timing:
                result["build_tool_wall_time_seconds"] = _number(timing["wallTimeInMs"]) / 1_000
            if "cpuTimeInMs" in timing:
                result["build_tool_cpu_time_seconds"] = _number(timing["cpuTimeInMs"]) / 1_000
    return result


def parse_xcode_log(path: Path) -> dict[str, object]:
    result: dict[str, object] = {
        "work_units_executed": 0,
        "compile_tasks_executed": 0,
        "link_tasks_executed": 0,
        "archive_tasks_executed": 0,
        "native_remote_cache_hits": None,
        "build_tool_wall_time_seconds": None,
        "build_tool_cpu_time_seconds": None,
        "action_cpu_time_seconds": None,
    }
    if not path.exists():
        return result
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    # Xcode's timing summary is the authoritative task count. Raw logs contain
    # both a driver line and a per-file detail line for some SwiftCompile jobs,
    # so simply counting every mnemonic can double count real work.
    summary_pattern = re.compile(
        r"^(SwiftCompile|SwiftEmitModule|Ld|Libtool|CreateUniversalBinary) "
        r"\(([0-9]+) tasks?\)\s+\|"
    )
    summary_counts: dict[str, int] = {}
    for raw_line in lines:
        match = summary_pattern.match(raw_line.strip())
        if match:
            mnemonic = match.group(1)
            summary_counts[mnemonic] = summary_counts.get(mnemonic, 0) + int(match.group(2))
    if summary_counts:
        compile_count = summary_counts.get("SwiftCompile", 0) + summary_counts.get(
            "SwiftEmitModule", 0
        )
        link_count = summary_counts.get("Ld", 0)
        archive_count = summary_counts.get("Libtool", 0) + summary_counts.get(
            "CreateUniversalBinary", 0
        )
        result["compile_tasks_executed"] = compile_count
        result["link_tasks_executed"] = link_count
        result["archive_tasks_executed"] = archive_count
        result["work_units_executed"] = compile_count + link_count + archive_count
        return result

    counts = {"compile": 0, "link": 0, "archive": 0}
    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("SwiftCompile ") and " Compiling " in line:
            counts["compile"] += 1
        elif line.startswith("SwiftEmitModule "):
            counts["compile"] += 1
        elif line.startswith("Ld "):
            counts["link"] += 1
        elif line.startswith(("Libtool ", "CreateUniversalBinary ")):
            counts["archive"] += 1
    result["compile_tasks_executed"] = counts["compile"]
    result["link_tasks_executed"] = counts["link"]
    result["archive_tasks_executed"] = counts["archive"]
    result["work_units_executed"] = sum(counts.values())
    return result
