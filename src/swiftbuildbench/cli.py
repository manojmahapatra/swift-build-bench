from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from .analyze import analyze_experiment, experiment_status
from .experiment import doctor, load_experiment_config, prepare, run_experiment
from .generator import generate_workload
from .model import WorkloadSpec


def _repository_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sbb", description="Swift Build Bench")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor_parser = subparsers.add_parser("doctor", help="check macOS benchmark prerequisites")
    doctor_parser.set_defaults(handler=_doctor)

    generate_parser = subparsers.add_parser("generate", help="generate a deterministic workload")
    generate_parser.add_argument("--config", type=Path, required=True)
    generate_parser.add_argument("--output", type=Path, required=True)
    generate_parser.add_argument("--force", action="store_true")
    generate_parser.set_defaults(handler=_generate)

    prepare_parser = subparsers.add_parser("prepare", help="generate workload and native project")
    prepare_parser.add_argument("--config", type=Path, required=True)
    prepare_parser.add_argument("--force", action="store_true")
    prepare_parser.set_defaults(handler=_prepare)

    run_parser = subparsers.add_parser("run", help="run randomized macOS trials")
    run_parser.add_argument("--config", type=Path, required=True)
    run_parser.add_argument("--output", type=Path, default=Path("results"))
    run_parser.add_argument("--resume", type=Path, help="resume an incomplete result directory")
    run_parser.set_defaults(handler=_run)

    analyze_parser = subparsers.add_parser("analyze", help="summarize an experiment directory")
    analyze_parser.add_argument("experiment", type=Path)
    analyze_parser.set_defaults(handler=_analyze)
    return parser


def _doctor(_: argparse.Namespace) -> int:
    result = doctor()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ready"] else 1


def _generate(args: argparse.Namespace) -> int:
    config = load_experiment_config(args.config.resolve())
    spec = WorkloadSpec(**config["workload"])
    manifest = generate_workload(spec, args.output.resolve(), force=args.force)
    print(json.dumps({"output": str(args.output.resolve()), "fingerprint": manifest["fingerprint"]}, indent=2))
    return 0


def _prepare(args: argparse.Namespace) -> int:
    result = prepare(_repository_root(), args.config.resolve(), force=args.force)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def _run(args: argparse.Namespace) -> int:
    result = run_experiment(
        _repository_root(),
        args.config.resolve(),
        args.output.resolve(),
        resume_dir=args.resume.resolve() if args.resume else None,
    )
    csv_path, report_path = analyze_experiment(result)
    status = experiment_status(result)
    print(
        json.dumps(
            {
                "experiment": str(result),
                "summary": str(csv_path),
                "report": str(report_path),
                "status": status,
            },
            indent=2,
        )
    )
    return 0 if status["valid"] else 2


def _analyze(args: argparse.Namespace) -> int:
    experiment = args.experiment.resolve()
    csv_path, report_path = analyze_experiment(experiment)
    status = experiment_status(experiment)
    print(
        json.dumps(
            {"summary": str(csv_path), "report": str(report_path), "status": status},
            indent=2,
        )
    )
    return 0 if status["valid"] else 2


def main() -> None:
    try:
        args = _parser().parse_args()
        exit_code = args.handler(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        exit_code = 2
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
