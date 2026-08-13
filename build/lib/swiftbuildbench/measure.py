from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Callable, Iterable


def _parse_cpu_time(value: str) -> float:
    value = value.strip()
    days = 0
    if "-" in value:
        day_text, value = value.split("-", 1)
        days = int(day_text)
    parts = [float(part) for part in value.split(":")]
    if len(parts) == 2:
        hours = 0
        minutes, seconds = parts
    elif len(parts) == 3:
        hours, minutes, seconds = parts
    else:
        return 0.0
    return days * 86_400 + hours * 3_600 + minutes * 60 + seconds


def _process_table() -> dict[int, tuple[int, int, float]]:
    completed = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,rss=,time="],
        check=False,
        capture_output=True,
        text=True,
    )
    table: dict[int, tuple[int, int, float]] = {}
    for line in completed.stdout.splitlines():
        fields = line.split()
        if len(fields) != 4:
            continue
        try:
            pid, ppid, rss_kib = map(int, fields[:3])
            table[pid] = (ppid, rss_kib * 1_024, _parse_cpu_time(fields[3]))
        except ValueError:
            continue
    return table


def _descendants(table: dict[int, tuple[int, int, float]], roots: set[int]) -> set[int]:
    selected = set(roots)
    changed = True
    while changed:
        changed = False
        for pid, (ppid, _, _) in table.items():
            if ppid in selected and pid not in selected:
                selected.add(pid)
                changed = True
    return selected


class ProcessTreeSampler:
    def __init__(
        self,
        root_pid: int,
        extra_pids: Callable[[], Iterable[int]] | None = None,
        interval_seconds: float = 0.1,
    ) -> None:
        self.root_pid = root_pid
        self.extra_pids = extra_pids or (lambda: ())
        self.interval_seconds = interval_seconds
        self.peak_rss_bytes = 0
        self._cpu_baselines: dict[int, float] = {}
        self._cpu_maxima: dict[int, float] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample_loop, daemon=True)

    def start(self) -> None:
        preexisting = set(self.extra_pids())
        table = _process_table()
        for pid in preexisting:
            if pid in table:
                self._cpu_baselines[pid] = table[pid][2]
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._sample_once()

    def _sample_loop(self) -> None:
        while not self._stop.is_set():
            self._sample_once()
            self._stop.wait(self.interval_seconds)

    def _sample_once(self) -> None:
        table = _process_table()
        roots = {self.root_pid, *self.extra_pids()}
        selected = _descendants(table, roots)
        rss = 0
        for pid in selected:
            process = table.get(pid)
            if process is None:
                continue
            _, rss_bytes, cpu_seconds = process
            rss += rss_bytes
            self._cpu_baselines.setdefault(pid, 0.0)
            self._cpu_maxima[pid] = max(self._cpu_maxima.get(pid, 0.0), cpu_seconds)
        self.peak_rss_bytes = max(self.peak_rss_bytes, rss)

    @property
    def sampled_cpu_seconds(self) -> float:
        return sum(
            max(0.0, maximum - self._cpu_baselines.get(pid, 0.0))
            for pid, maximum in self._cpu_maxima.items()
        )


@dataclass(frozen=True)
class MeasuredProcess:
    returncode: int
    wall_time_seconds: float
    user_cpu_seconds: float | None
    system_cpu_seconds: float | None
    maximum_process_rss_bytes: int | None
    peak_tree_rss_bytes: int
    sampled_tree_cpu_seconds: float


def parse_bsd_time(path: Path) -> dict[str, float | int]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    parsed: dict[str, float | int] = {}
    for key in ("real", "user", "sys"):
        # POSIX `time -p` prints `real 1.23`; accept the historical reversed
        # spelling too so existing result fixtures remain readable.
        match = re.search(
            rf"^\s*(?:{key}\s+([0-9.]+)|([0-9.]+)\s+{key})\s*$",
            text,
            flags=re.MULTILINE,
        )
        if match:
            parsed[key] = float(match.group(1) or match.group(2))
    rss_match = re.search(
        r"^\s*([0-9]+)\s+maximum resident set size\s*$",
        text,
        flags=re.MULTILINE,
    )
    if rss_match:
        parsed["maximum_rss"] = int(rss_match.group(1))
    return parsed


def run_measured(
    command: list[str],
    *,
    cwd: Path,
    stdout_path: Path,
    stderr_path: Path,
    time_path: Path,
    extra_pids: Callable[[], Iterable[int]] | None = None,
) -> MeasuredProcess:
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    wrapper = ["/usr/bin/time", "-l", "-p", "-o", str(time_path), *command]
    started = time.monotonic()
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        process = subprocess.Popen(wrapper, cwd=cwd, stdout=stdout, stderr=stderr)
        sampler = ProcessTreeSampler(process.pid, extra_pids=extra_pids)
        sampler.start()
        returncode = process.wait()
        sampler.stop()
    elapsed = time.monotonic() - started
    time_metrics = parse_bsd_time(time_path)
    return MeasuredProcess(
        returncode=returncode,
        wall_time_seconds=float(time_metrics.get("real", elapsed)),
        user_cpu_seconds=(
            float(time_metrics["user"]) if "user" in time_metrics else None
        ),
        system_cpu_seconds=(
            float(time_metrics["sys"]) if "sys" in time_metrics else None
        ),
        maximum_process_rss_bytes=(
            int(time_metrics["maximum_rss"]) if "maximum_rss" in time_metrics else None
        ),
        peak_tree_rss_bytes=sampler.peak_rss_bytes,
        sampled_tree_cpu_seconds=sampler.sampled_cpu_seconds,
    )


def parse_thermal_samples(path: Path) -> dict[str, object]:
    severity = {"nominal": 0, "fair": 1, "serious": 2, "critical": 3, "unknown": -1}
    counts = {name: 0 for name in severity}
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                state = str(json.loads(line).get("state", "unknown"))
            except json.JSONDecodeError:
                state = "unknown"
            counts[state if state in counts else "unknown"] += 1
    observed = [name for name, count in counts.items() if count]
    maximum = max(observed, key=lambda name: severity[name]) if observed else "unknown"
    total = sum(counts.values())
    return {
        "sample_count": total,
        "maximum_state": maximum,
        "counts": counts,
        "fractions": {
            name: (count / total if total else None) for name, count in counts.items()
        },
    }
