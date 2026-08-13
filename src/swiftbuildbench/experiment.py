from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import shutil
import signal
import subprocess
import tempfile
import time
from typing import Iterator

from . import __version__
from .generator import generate_workload, load_manifest, verify_workload
from .measure import parse_thermal_samples, run_measured
from .model import WORKLOAD_GENERATOR_VERSION, WorkloadSpec
from .parsers import parse_bazel_bep, parse_xcode_log


SCENARIOS = (
    "clean",
    "noop",
    "leaf_implementation",
    "shared_implementation",
    "shared_public_api",
)
SYSTEMS = ("bazel", "xcode")


def _run_text(command: list[str], *, cwd: Path | None = None) -> str | None:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None
    combined = (completed.stdout or completed.stderr).strip()
    return combined or None


def _thermal_state_once(thermal_probe: str) -> str:
    output = _run_text([thermal_probe, "--once"])
    if not output:
        return "unknown"
    try:
        state = str(json.loads(output.splitlines()[0]).get("state", "unknown"))
    except (json.JSONDecodeError, IndexError):
        return "unknown"
    return state


def _wait_for_nominal_thermal(
    thermal_probe: str,
    *,
    poll_seconds: float,
    timeout_seconds: float,
) -> str:
    deadline = time.monotonic() + timeout_seconds
    while True:
        state = _thermal_state_once(thermal_probe)
        if state == "nominal":
            return state
        if time.monotonic() >= deadline:
            raise RuntimeError(
                "thermal state did not return to nominal within "
                f"{timeout_seconds:.0f} seconds (last state: {state})"
            )
        time.sleep(max(0.1, poll_seconds))


def _assert_ac_power() -> None:
    battery_status = _run_text(["pmset", "-g", "batt"]) or ""
    battery_details = _run_text(["ioreg", "-l", "-n", "AppleSmartBattery"]) or ""
    pmset_ac = "Now drawing from 'AC Power'" in battery_status
    external_connected = '"ExternalConnected" = Yes' in battery_details
    if not (pmset_ac and external_connected):
        raise RuntimeError(
            "publication run requires AC power; connect the charger and retry "
            f"(pmset_ac={pmset_ac}, external_connected={external_connected})"
        )


def _process_failure_message(
    label: str,
    command: list[str],
    completed: subprocess.CompletedProcess[str],
) -> str:
    if completed.returncode < 0:
        signal_number = -completed.returncode
        try:
            outcome = f"terminated by {signal.Signals(signal_number).name} ({signal_number})"
        except ValueError:
            outcome = f"terminated by signal {signal_number}"
    else:
        outcome = f"exited with status {completed.returncode}"
    output = "\n".join(
        part.strip() for part in (completed.stdout, completed.stderr) if part.strip()
    )
    if not output:
        output = "<the process produced no stdout or stderr>"
    return (
        f"{label} {outcome}.\n"
        f"Command: {json.dumps(command)}\n"
        f"Output:\n{output}"
    )


def _run_xcodegen(
    *,
    xcodegen: str,
    xcodebuild: str,
    workload: Path,
    project: Path,
) -> dict[str, str]:
    command = [xcodegen, "generate", "--spec", "project.json"]
    completed = subprocess.run(
        command,
        cwd=workload,
        check=False,
        capture_output=True,
        text=True,
    )
    stdout_log = workload / "xcodegen.stdout.log"
    stderr_log = workload / "xcodegen.stderr.log"
    stdout_log.write_text(completed.stdout, encoding="utf-8")
    stderr_log.write_text(completed.stderr, encoding="utf-8")
    if completed.returncode != 0:
        version = _run_text([xcodegen, "--version"]) or "unknown"
        raise RuntimeError(
            _process_failure_message("XcodeGen", command, completed)
            + f"\nXcodeGen version: {version}"
            + f"\nGenerated spec: {workload / 'project.json'}"
        )
    if not project.is_dir():
        raise RuntimeError(f"XcodeGen succeeded but did not create {project}")

    validation_command = [
        xcodebuild,
        "-list",
        "-json",
        "-project",
        str(project),
    ]
    validation = subprocess.run(
        validation_command,
        cwd=workload,
        check=False,
        capture_output=True,
        text=True,
    )
    if validation.returncode != 0:
        raise RuntimeError(
            _process_failure_message("xcodebuild project validation", validation_command, validation)
        )
    return {
        "xcodegen_stdout": str(stdout_log),
        "xcodegen_stderr": str(stderr_log),
    }


def _run_bazel_validation(*, bazel: str, workload: Path) -> dict[str, str]:
    stdout_log = workload / "bazel-validation.stdout.log"
    stderr_log = workload / "bazel-validation.stderr.log"
    with tempfile.TemporaryDirectory(prefix="sbb-bazel-validation-") as directory:
        output_user_root = Path(directory) / "output-root"
        command = [
            bazel,
            f"--output_user_root={output_user_root}",
            "--ignore_all_rc_files",
            "query",
            "//:BenchmarkApp",
            "--output=label",
            "--color=no",
            "--curses=no",
            "--noshow_progress",
        ]
        completed = subprocess.run(
            command,
            cwd=workload,
            check=False,
            capture_output=True,
            text=True,
        )
        stdout_log.write_text(completed.stdout, encoding="utf-8")
        stderr_log.write_text(completed.stderr, encoding="utf-8")
        subprocess.run(
            [
                bazel,
                f"--output_user_root={output_user_root}",
                "--ignore_all_rc_files",
                "shutdown",
            ],
            cwd=workload,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if completed.returncode != 0:
        version = _run_text([bazel, "--version"], cwd=workload) or "unknown"
        raise RuntimeError(
            _process_failure_message("Bazel workload validation", command, completed)
            + f"\nBazel version: {version}"
            + f"\nGenerated BUILD: {workload / 'BUILD.bazel'}"
        )
    return {
        "bazel_validation_stdout": str(stdout_log),
        "bazel_validation_stderr": str(stderr_log),
    }


def tool_paths() -> dict[str, str | None]:
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    xcrun = shutil.which("xcrun")
    xcode_swift = _run_text([xcrun, "--find", "swift"]) if xcrun else None
    xcode_swiftc = _run_text([xcrun, "--find", "swiftc"]) if xcrun else None
    return {
        "python3": shutil.which("python3"),
        "swift": xcode_swift or shutil.which("swift"),
        "swiftc": xcode_swiftc or shutil.which("swiftc"),
        "xcodebuild": shutil.which("xcodebuild"),
        "xcrun": xcrun,
        "xcodegen": shutil.which("xcodegen"),
        "bazel": bazel,
        "time": "/usr/bin/time" if Path("/usr/bin/time").exists() else None,
    }


def doctor() -> dict[str, object]:
    paths = tool_paths()
    versions = {
        "python": platform.python_version(),
        "swift": _run_text([paths["swiftc"], "--version"]) if paths["swiftc"] else None,
        "xcode": _run_text([paths["xcodebuild"], "-version"]) if paths["xcodebuild"] else None,
        "xcodegen": _run_text([paths["xcodegen"], "--version"]) if paths["xcodegen"] else None,
        "bazel": _run_text([paths["bazel"], "--version"]) if paths["bazel"] else None,
    }
    required = ("swiftc", "xcodebuild", "xcrun", "xcodegen", "bazel", "time")
    return {
        "platform": platform.platform(),
        "is_macos": platform.system() == "Darwin",
        "paths": paths,
        "versions": versions,
        "ready": platform.system() == "Darwin" and all(paths[name] for name in required),
        "missing": [name for name in required if not paths[name]],
    }


def load_experiment_config(path: Path) -> dict[str, object]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("only experiment schema_version 1 is supported")
    systems = config.get("systems", [])
    scenarios = config.get("scenarios", [])
    if not systems or any(system not in SYSTEMS for system in systems):
        raise ValueError(f"systems must contain values from {SYSTEMS}")
    if not scenarios or any(scenario not in SCENARIOS for scenario in scenarios):
        raise ValueError(f"scenarios must contain values from {SCENARIOS}")
    if int(config.get("trials", 0)) < 1:
        raise ValueError("trials must be at least 1")
    thermal_policy = config.get("thermal_policy", "record_only")
    if thermal_policy not in {"record_only", "pause_until_nominal"}:
        raise ValueError(
            "thermal_policy must be 'record_only' or 'pause_until_nominal'"
        )
    if float(config.get("product_validation_timeout_seconds", 30.0)) <= 0:
        raise ValueError("product_validation_timeout_seconds must be positive")
    if config.get("require_ac_power", False) not in {True, False}:
        raise ValueError("require_ac_power must be boolean")
    WorkloadSpec(**config["workload"]).validate()
    return config


def _workload_dir(repository: Path, spec: WorkloadSpec) -> Path:
    return repository / ".sbb" / "workloads" / spec.fingerprint


def prepare(repository: Path, config_path: Path, *, force: bool = False) -> dict[str, object]:
    config = load_experiment_config(config_path)
    if config.get("require_ac_power", False):
        _assert_ac_power()
    spec = WorkloadSpec(**config["workload"])
    workload = _workload_dir(repository, spec)
    if not workload.exists() or force:
        generate_workload(spec, workload, force=force and workload.exists())
    manifest = load_manifest(workload)
    if manifest.get("fingerprint") != spec.fingerprint:
        raise RuntimeError("existing workload fingerprint does not match the requested config")
    mismatches = verify_workload(workload, manifest)
    if mismatches:
        raise RuntimeError(f"generated workload verification failed: {mismatches[:5]}")

    paths = tool_paths()
    generated_project = workload / f"{spec.project_name}.xcodeproj"
    thermal_probe = repository / ".sbb" / "tools" / "thermal_probe"
    xcodegen_diagnostics: dict[str, str] = {}
    bazel_diagnostics: dict[str, str] = {}
    if platform.system() == "Darwin":
        if (
            not paths["xcodegen"]
            or not paths["xcodebuild"]
            or not paths["xcrun"]
            or not paths["swiftc"]
            or not paths["bazel"]
        ):
            raise RuntimeError(
                "xcodegen, xcodebuild, xcrun, swiftc, and bazel are required to prepare a macOS experiment"
            )
        xcodegen_diagnostics = _run_xcodegen(
            xcodegen=str(paths["xcodegen"]),
            xcodebuild=str(paths["xcodebuild"]),
            workload=workload,
            project=generated_project,
        )
        bazel_diagnostics = _run_bazel_validation(
            bazel=str(paths["bazel"]), workload=workload
        )
        thermal_probe.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                paths["xcrun"],
                "swiftc",
                str(repository / "scripts" / "thermal_probe.swift"),
                "-o",
                str(thermal_probe),
            ],
            check=True,
        )
    return {
        "workload": str(workload),
        "fingerprint": spec.fingerprint,
        "xcode_project": str(generated_project),
        "thermal_probe": str(thermal_probe),
        "prepared_for_execution": platform.system() == "Darwin",
        **xcodegen_diagnostics,
        **bazel_diagnostics,
    }


def machine_metadata(workload: Path | None = None) -> dict[str, object]:
    paths = tool_paths()
    metadata: dict[str, object] = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "tool_paths": paths,
        "harness": {
            "package_version": __version__,
            "workload_generator_version": WORKLOAD_GENERATOR_VERSION,
        },
        "versions": {
            "python": platform.python_version(),
            "swift": _run_text([paths["swiftc"], "--version"]) if paths["swiftc"] else None,
            "xcode": _run_text([paths["xcodebuild"], "-version"]) if paths["xcodebuild"] else None,
            "xcodegen": _run_text([paths["xcodegen"], "--version"]) if paths["xcodegen"] else None,
            "bazel": (
                _run_text([paths["bazel"], "--version"], cwd=workload)
                if paths["bazel"]
                else None
            ),
        },
    }
    if platform.system() == "Darwin":
        metadata["macos"] = {
            "product_version": _run_text(["sw_vers", "-productVersion"]),
            "build_version": _run_text(["sw_vers", "-buildVersion"]),
            "hardware_model": _run_text(["sysctl", "-n", "hw.model"]),
            "physical_memory_bytes": _run_text(["sysctl", "-n", "hw.memsize"]),
            "physical_cpu_count": _run_text(["sysctl", "-n", "hw.physicalcpu"]),
            "logical_cpu_count": _run_text(["sysctl", "-n", "hw.logicalcpu"]),
            "power_status": _run_text(["pmset", "-g", "batt"]),
            "power_profiles": _run_text(["pmset", "-g", "custom"]),
            "developer_directory": _run_text(["xcode-select", "-p"]),
        }
    return metadata


def _schedule(config: dict[str, object]) -> list[dict[str, object]]:
    schedule = []
    for trial in range(1, int(config["trials"]) + 1):
        for system in config["systems"]:
            for scenario in config["scenarios"]:
                schedule.append({"trial": trial, "system": system, "scenario": scenario})
    random.Random(int(config["randomization_seed"])).shuffle(schedule)
    for index, item in enumerate(schedule, start=1):
        item["sequence"] = index
        item["id"] = f"{index:04d}-{item['system']}-{item['scenario']}-t{item['trial']:02d}"
    return schedule


def _directory_size(path: Path) -> int | None:
    if not path.exists():
        return None
    resolved = path.resolve()
    total = 0
    for candidate in resolved.rglob("*"):
        try:
            if candidate.is_file() and not candidate.is_symlink():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _file_size(path: Path) -> int | None:
    try:
        return path.resolve().stat().st_size
    except OSError:
        return None


def _git_metadata(repository: Path) -> dict[str, object]:
    git = shutil.which("git")
    if not git:
        return {"commit": None, "status": None}
    commit = subprocess.run(
        [git, "rev-parse", "HEAD"],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )
    status = subprocess.run(
        [git, "status", "--short"],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )
    return {
        "commit": commit.stdout.strip() if commit.returncode == 0 else None,
        "status": status.stdout.splitlines() if status.returncode == 0 else None,
    }


def _snapshot_harness(
    repository: Path, destination: Path, git_metadata: dict[str, object]
) -> dict[str, object]:
    roots = (
        ".bazelversion",
        ".gitignore",
        "Brewfile",
        "pyproject.toml",
        "Makefile",
        "LICENSE",
        "NOTICE",
        "PAPER_OUTLINE.md",
        "README.md",
        "METRICS.md",
        "RESEARCH_PROTOCOL.md",
        "CITATION.cff",
        ".github",
        "configs",
        "scripts",
        "src/swiftbuildbench",
        "tests",
    )
    hashes: dict[str, str] = {}
    for relative_root in roots:
        source = repository / relative_root
        candidates = [source] if source.is_file() else sorted(source.rglob("*"))
        for candidate in candidates:
            if not candidate.is_file():
                continue
            relative = candidate.relative_to(repository)
            if "__pycache__" in relative.parts or candidate.suffix == ".pyc":
                continue
            copied = destination / relative
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate, copied)
            hashes[relative.as_posix()] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    manifest: dict[str, object] = {
        "schema_version": 1,
        "package_version": __version__,
        "workload_generator_version": WORKLOAD_GENERATOR_VERSION,
        "git": git_metadata,
        "files": hashes,
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def _validate_product(
    product: Path, trial_dir: Path, *, timeout_seconds: float = 30.0
) -> dict[str, object]:
    stdout_path = trial_dir / "product.stdout.log"
    stderr_path = trial_dir / "product.stderr.log"
    if not product.is_file():
        stdout_path.write_text("", encoding="utf-8")
        stderr_path.write_text("final product is missing\n", encoding="utf-8")
        return {
            "exists": False,
            "returncode": None,
            "sha256": None,
            "stdout": None,
        }
    try:
        completed = subprocess.run(
            [str(product.resolve())],
            cwd=trial_dir,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        stdout_path.write_text("", encoding="utf-8")
        stderr_path.write_text(f"{error}\n", encoding="utf-8")
        return {
            "exists": True,
            "returncode": None,
            "sha256": hashlib.sha256(product.resolve().read_bytes()).hexdigest(),
            "stdout": None,
        }
    stdout_path.write_text(completed.stdout, encoding="utf-8")
    stderr_path.write_text(completed.stderr, encoding="utf-8")
    return {
        "exists": True,
        "returncode": completed.returncode,
        "sha256": hashlib.sha256(product.resolve().read_bytes()).hexdigest(),
        "stdout": completed.stdout,
    }


@contextmanager
def _mutation(workload: Path, manifest: dict[str, object], scenario: str, token: int) -> Iterator[None]:
    if scenario in {"clean", "noop"}:
        yield
        return
    graph = manifest["graph"]
    module_index = (
        int(graph["leaf_module"])
        if scenario == "leaf_implementation"
        else int(graph["shared_module"])
    )
    path = workload / "Sources" / f"Module{module_index:04d}" / "Public.swift"
    original = path.read_text(encoding="utf-8")
    if scenario in {"leaf_implementation", "shared_implementation"}:
        marker = " = 0 // SBB_IMPL_MUTATION_POINT"
        replacement = f" = {token} // SBB_IMPL_MUTATION_POINT"
        changed = original.replace(marker, replacement, 1)
    elif scenario == "shared_public_api":
        marker = (
            "    public static func publicStamp() -> Int "
            "{ // SBB_API_MUTATION_POINT\n"
            f"        return {module_index + 1}\n"
        )
        replacement = (
            f"    public static func publicStamp(_ apiToken: Int = {token}) "
            f"-> Int {{ // SBB_API_MUTATION_POINT\n"
            f"        return {module_index + 1} &+ apiToken\n"
        )
        changed = original.replace(marker, replacement, 1)
    else:
        raise ValueError(f"unsupported scenario: {scenario}")
    if changed == original:
        raise RuntimeError(f"could not apply {scenario} mutation to {path}")
    path.write_text(changed, encoding="utf-8", newline="\n")
    try:
        yield
    finally:
        path.write_text(original, encoding="utf-8", newline="\n")


def _bazel_server_pids(output_user_root: Path) -> list[int]:
    pids = []
    for pid_file in output_user_root.glob("*/server/server.pid.txt"):
        try:
            pids.append(int(pid_file.read_text(encoding="utf-8").strip()))
        except (OSError, ValueError):
            continue
    return pids


def _command(
    system: str,
    *,
    config: dict[str, object],
    paths: dict[str, str | None],
    workload: Path,
    spec: WorkloadSpec,
    build_root: Path,
    trial_dir: Path,
) -> tuple[list[str], Path, Path, Path]:
    if system == "bazel":
        bep = trial_dir / "build_event.jsonl"
        symlink_prefix = trial_dir / "bazel-"
        command = [
            str(paths["bazel"]),
            f"--output_user_root={build_root}",
            "--ignore_all_rc_files",
            "build",
            "//:BenchmarkApp",
            f"--build_event_json_file={bep}",
            f"--symlink_prefix={symlink_prefix}",
            "--compilation_mode=fastbuild",
            "--color=no",
            "--curses=no",
            "--noshow_progress",
            *[str(flag) for flag in config.get("bazel_build_flags", [])],
        ]
        return command, trial_dir / "bazel-bin", trial_dir / "bazel-bin" / "BenchmarkApp", bep
    project = workload / f"{spec.project_name}.xcodeproj"
    command = [
        str(paths["xcodebuild"]),
        "-project",
        str(project),
        "-scheme",
        "BenchmarkApp",
        "-configuration",
        "Debug",
        "-derivedDataPath",
        str(build_root),
        "-destination",
        "platform=macOS",
        "-showBuildTimingSummary",
        *[str(flag) for flag in config.get("xcodebuild_flags", [])],
        "build",
    ]
    products = build_root / "Build" / "Products" / "Debug"
    return command, products, products / "BenchmarkApp", trial_dir / "stdout.log"


def _prime(command: list[str], workload: Path, trial_dir: Path) -> int:
    with (trial_dir / "prime.stdout.log").open("wb") as stdout, (
        trial_dir / "prime.stderr.log"
    ).open("wb") as stderr:
        return subprocess.run(command, cwd=workload, stdout=stdout, stderr=stderr, check=False).returncode


def _finish_trial_build(
    *,
    system: str,
    paths: dict[str, str | None],
    workload: Path,
    build_root: Path,
    trial_dir: Path,
    keep_build_directory: bool,
) -> None:
    if system == "bazel":
        subprocess.run(
            [str(paths["bazel"]), f"--output_user_root={build_root}", "shutdown"],
            cwd=workload,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    if not keep_build_directory and build_root.exists():
        shutil.rmtree(build_root)
    if system == "bazel" and not keep_build_directory:
        for name in ("bazel-bin", "bazel-out", "bazel-testlogs", "bazel-workspace"):
            symlink = trial_dir / name
            if symlink.is_symlink():
                symlink.unlink()


def run_experiment(
    repository: Path,
    config_path: Path,
    output_parent: Path,
    *,
    resume_dir: Path | None = None,
) -> Path:
    readiness = doctor()
    if not readiness["ready"]:
        raise RuntimeError(f"macOS benchmark prerequisites are missing: {readiness['missing']}")
    config = load_experiment_config(config_path)
    prepared = prepare(repository, config_path)
    spec = WorkloadSpec(**config["workload"])
    workload = Path(prepared["workload"])
    manifest = load_manifest(workload)
    paths = tool_paths()
    git_metadata = _git_metadata(repository)

    if resume_dir is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        experiment_dir = output_parent / f"{config['experiment_name']}-{timestamp}"
        experiment_dir.mkdir(parents=True, exist_ok=False)
        harness_manifest = _snapshot_harness(
            repository, experiment_dir / "harness", git_metadata
        )
        schedule = _schedule(config)
        (experiment_dir / "config.json").write_text(
            json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        machine = machine_metadata(workload)
        machine["harness"]["git"] = harness_manifest["git"]
        machine["harness"]["snapshot_manifest"] = "harness/manifest.json"
        (experiment_dir / "machine.json").write_text(
            json.dumps(machine, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (experiment_dir / "workload_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (experiment_dir / "schedule.json").write_text(
            json.dumps(schedule, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        completed_keys: set[tuple[object, object, object]] = set()
    else:
        experiment_dir = resume_dir.resolve()
        if not experiment_dir.is_dir():
            raise ValueError(f"resume directory does not exist: {experiment_dir}")
        stored_config = json.loads(
            (experiment_dir / "config.json").read_text(encoding="utf-8")
        )
        if stored_config != config:
            raise ValueError("resume config does not match the stored experiment config")
        schedule = json.loads(
            (experiment_dir / "schedule.json").read_text(encoding="utf-8")
        )
        results_path = experiment_dir / "trials.jsonl"
        completed_keys = set()
        if results_path.exists():
            for line in results_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    trial = json.loads(line)
                    completed_keys.add(
                        (trial.get("trial"), trial.get("system"), trial.get("scenario"))
                    )

    results_path = experiment_dir / "trials.jsonl"
    keep_build_directory = bool(config.get("keep_build_directories", False))
    for item in schedule:
        key = (item["trial"], item["system"], item["scenario"])
        if key in completed_keys:
            continue
        trial_dir = experiment_dir / "trials" / str(item["id"])
        if trial_dir.exists():
            interrupted = trial_dir.with_name(trial_dir.name + ".interrupted")
            counter = 2
            while interrupted.exists():
                interrupted = trial_dir.with_name(
                    trial_dir.name + f".interrupted-{counter}"
                )
                counter += 1
            shutil.move(str(trial_dir), str(interrupted))
        trial_dir.mkdir(parents=True)
        if item["system"] == "bazel" and not keep_build_directory:
            build_root = Path(tempfile.mkdtemp(prefix=f"sbb-{item['id']}-"))
        else:
            build_root = trial_dir / "build"
        command, products, final_product, parser_input = _command(
            str(item["system"]),
            config=config,
            paths=paths,
            workload=workload,
            spec=spec,
            build_root=build_root,
            trial_dir=trial_dir,
        )
        prime_returncode = None
        if item["scenario"] != "clean":
            prime_returncode = _prime(command, workload, trial_dir)
            if prime_returncode != 0:
                result = {**item, "success": False, "prime_returncode": prime_returncode}
                (trial_dir / "trial.json").write_text(
                    json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
                )
                with results_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(result, sort_keys=True) + "\n")
                _finish_trial_build(
                    system=str(item["system"]),
                    paths=paths,
                    workload=workload,
                    build_root=build_root,
                    trial_dir=trial_dir,
                    keep_build_directory=keep_build_directory,
                )
                continue
        if parser_input.exists():
            parser_input.unlink()
        time.sleep(float(config.get("cooldown_seconds", 0)))
        thermal_preflight_state = None
        if config.get("thermal_policy", "record_only") == "pause_until_nominal":
            thermal_preflight_state = _wait_for_nominal_thermal(
                str(prepared["thermal_probe"]),
                poll_seconds=float(config.get("thermal_poll_seconds", 5.0)),
                timeout_seconds=float(
                    config.get("thermal_wait_timeout_seconds", 900.0)
                ),
            )

        thermal_path = trial_dir / "thermal.jsonl"
        with thermal_path.open("wb") as thermal_stream:
            thermal_process = subprocess.Popen(
                [
                    str(prepared["thermal_probe"]),
                    "--interval",
                    str(config.get("thermal_sample_interval_seconds", 1.0)),
                ],
                stdout=thermal_stream,
                stderr=subprocess.DEVNULL,
            )
            try:
                with _mutation(
                    workload, manifest, str(item["scenario"]), int(item["trial"])
                ):
                    measured = run_measured(
                        command,
                        cwd=workload,
                        stdout_path=trial_dir / "stdout.log",
                        stderr_path=trial_dir / "stderr.log",
                        time_path=trial_dir / "time.txt",
                        extra_pids=(
                            (lambda: _bazel_server_pids(build_root))
                            if item["system"] == "bazel"
                            else None
                        ),
                    )
            finally:
                thermal_process.terminate()
                try:
                    thermal_process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    thermal_process.kill()
                    thermal_process.wait()

        parsed = (
            parse_bazel_bep(parser_input)
            if item["system"] == "bazel"
            else parse_xcode_log(parser_input)
        )
        cpu_total = None
        if measured.user_cpu_seconds is not None and measured.system_cpu_seconds is not None:
            cpu_total = measured.user_cpu_seconds + measured.system_cpu_seconds
        product_validation = (
            _validate_product(
                final_product,
                trial_dir,
                timeout_seconds=float(
                    config.get("product_validation_timeout_seconds", 30.0)
                ),
            )
            if measured.returncode == 0
            else {
                "exists": final_product.is_file(),
                "returncode": None,
                "sha256": None,
                "stdout": None,
            }
        )
        result = {
            **item,
            "success": (
                measured.returncode == 0
                and product_validation["returncode"] == 0
            ),
            "returncode": measured.returncode,
            "prime_returncode": prime_returncode,
            "command": command,
            "product_validation": product_validation,
            "thermal_preflight_state": thermal_preflight_state,
            "metrics": {
                "wall_time_seconds": measured.wall_time_seconds,
                "time_cpu_seconds": cpu_total,
                "time_user_cpu_seconds": measured.user_cpu_seconds,
                "time_system_cpu_seconds": measured.system_cpu_seconds,
                "sampled_tree_cpu_seconds": measured.sampled_tree_cpu_seconds,
                "maximum_process_rss_bytes": measured.maximum_process_rss_bytes,
                "peak_tree_rss_bytes": measured.peak_tree_rss_bytes,
                "build_output_bytes": _directory_size(products),
                "final_product_bytes": _file_size(final_product),
                **parsed,
            },
            "thermal": parse_thermal_samples(thermal_path),
        }
        (trial_dir / "trial.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        with results_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(result, sort_keys=True) + "\n")

        _finish_trial_build(
            system=str(item["system"]),
            paths=paths,
            workload=workload,
            build_root=build_root,
            trial_dir=trial_dir,
            keep_build_directory=keep_build_directory,
        )
    mismatches = verify_workload(workload, manifest)
    if mismatches:
        raise RuntimeError(f"workload changed after experiment: {mismatches[:5]}")
    return experiment_dir
