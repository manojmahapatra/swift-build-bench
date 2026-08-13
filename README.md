# Swift Build Bench

Swift Build Bench is a reproducible research harness for comparing Bazel and Apple's native XCBuild system on the same highly modular Swift dependency graph. It deterministically generates up to 1,000 Swift library modules, produces equivalent Bazel and XcodeGen project descriptions, runs randomized trials on macOS, and preserves raw measurements plus statistical summaries.

The first workload deliberately builds a macOS command-line executable. This isolates compilation, dependency scheduling, caching, archiving, and linking from simulator startup, code signing, asset processing, and application packaging. An iOS application workload should be analyzed as a separate experiment.

## What it measures

- Wall-clock duration
- `/usr/bin/time` user and system CPU time
- Sampled process-tree CPU time and peak aggregate RSS
- Bazel actions and Swift compile/link actions from the Build Event Protocol
- XCBuild compile, archive, and link tasks from the native build log
- Bazel remote-cache hits when a remote cache is configured
- Within-system work-reuse ratio relative to the median clean trial
- Final binary size and full build-products size
- macOS `ProcessInfo.thermalState` throughout every measured build
- Toolchain, operating-system, CPU, memory, and power-mode metadata

XCBuild does not expose a Bazel-equivalent, universally available action-cache hit counter. The cross-system metric is therefore **work reuse**, defined as `1 - measured work units / median clean work units` within each build system. Absolute task counts are not compared across systems.

## Prerequisites

- Apple Silicon or Intel Mac
- Xcode and its command-line tools
- Python 3.11 or newer
- Bazelisk (the repository pins Bazel 8.7.0)
- XcodeGen 2.46.0 or newer

With Homebrew:

```bash
brew install bazelisk xcodegen python@3.13
```

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .

sbb doctor
sbb prepare --config configs/quick.json
sbb run --config configs/quick.json --output results
```

The run creates an immutable experiment directory containing the exact config,
workload manifest and hashes, a hash-manifested snapshot of the harness source,
randomized schedule, machine metadata, per-trial raw logs and executable output,
JSONL results, `summary.csv`, and `report.md`. A run is valid only when every
scheduled trial builds, its executable runs successfully, and paired Bazel and
XCBuild executions print the same result. Invalid runs are retained and
reported, and `sbb run` exits nonzero.

If a previous `0.1.0` checkout failed inside XcodeGen with `SIGTRAP`, update to
`0.1.1` before retrying. Version `0.1.1` no longer forces static-library targets
to link their own static-library dependencies, and its changed generator
fingerprint prevents reuse of the earlier malformed workload. It also preserves
XcodeGen stdout and stderr under the generated workload and validates the
resulting project with `xcodebuild -list`.

Version `0.1.2` adds the release build configuration required when XcodeGen
generates the profile and archive actions for the benchmark scheme. This avoids
XcodeGen 2.46.0 trapping while looking up a release configuration.

Version `0.1.4` fixes the generated Bzlmod repository label, validates both
generated build graphs during preparation, aligns the declared Swift language
and debug/optimization modes, corrects BSD-time and Xcode timing-summary
parsing, uses reverse-dependency reachability for change-scenario targets, and
makes dependency API use observable through recursive module calls. It also
validates executable behavior, exposes failed and missing trials in the report
and exit status, and snapshots the exact harness source with each run.

## Generate the 1,000-module workload only

```bash
sbb generate \
  --config configs/paper-1000.json \
  --output /tmp/swift-build-bench-1000
```

This command works on any platform with Python. Building and measuring the generated Xcode and Bazel graphs requires macOS.

## Run the publication-sized experiment

Run the calibration config first on AC power. It uses 50 modules and three
repetitions per cell to estimate runtime and variance before the larger series:

```bash
sbb prepare --config configs/publication-calibration.json
sbb run --config configs/publication-calibration.json --output results
```

The publication configurations refuse to start unless macOS reports both AC
power and an externally connected battery. The earlier calibration directory
is retained for harness/runtime diagnostics, but its Battery Power metadata
means its timings are not final publication evidence.

After reviewing that calibration and freezing any protocol amendment, run:

```bash
sbb prepare --config configs/paper-1000.json
sbb run --config configs/paper-1000.json --output results
```

The default paper config runs ten repetitions of five scenarios for two build systems: 100 measured builds, plus priming builds for incremental scenarios. Expect it to take hours and consume substantial temporary disk space. Build directories are removed after raw metrics and products sizes are captured.

## Scenarios

| Scenario | Cache state | Change |
| --- | --- | --- |
| `clean` | New isolated build root | None |
| `noop` | Primed | None |
| `leaf_implementation` | Primed | Private implementation marker in a module with no reverse dependencies |
| `shared_implementation` | Primed | Private implementation marker in the module with the most transitive reverse dependencies |
| `shared_public_api` | Primed | Consumed `@inlinable` public function signature/default argument in that shared module |

Every change is applied immediately before the measured build and restored afterward. Each trial receives a new isolated build root; scenario order is seeded and randomized.

## Reproducibility choices

- One workload spec produces both build graphs and all Swift source.
- The generator records a workload fingerprint and SHA-256 for every generated input.
- Bazel, rules_swift, and minimum XcodeGen versions are pinned or recorded.
- Bazel user/system rc files are ignored; extra experiment flags must be declared in the JSON config.
- Every invocation is retained in the trial record.
- Every successfully built executable is run; its exit status, stdout, and SHA-256 are retained.
- The package version, generator version, Git state when available, and a hash-manifested harness snapshot are retained.
- Failed, missing, and cross-system output-mismatched trials invalidate the experiment and are never omitted from the validity report.
- Raw observations are never replaced by rounded summary values.
- The analysis reports median, p25, p50, p75, p90, p95, sample variance, standard deviation, and coefficient of variation.

Read [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md) before collecting data intended for publication. Metric semantics and known caveats are in [METRICS.md](METRICS.md), the study plan is in [PAPER_OUTLINE.md](PAPER_OUTLINE.md), and the draft LaTeX manuscript is in [paper/README.md](paper/README.md).

The repository keeps `RESEARCH_PROTOCOL.md` as the preregistration-style
experimental record, `PAPER_OUTLINE.md` as the study and venue planning record,
and `NOTICE` as the project attribution notice. These are separate from the
arXiv submission source under `paper/` and from the Apache-2.0 terms in
`LICENSE`.

## Status

Version 0.1.4 is a validated research artifact. Its Python generator, schedule,
parsers, mutation logic, product checks, and statistics run in CI. Before
drawing publication conclusions, execute the publication-sized experiment on
the exact Mac/toolchain, keep the machine on AC power, manually inspect a clean
build from each system, and confirm target/link equivalence from the recorded
commands and products.

## License and citation

The project is licensed under Apache-2.0. Citation metadata is provided in [CITATION.cff](CITATION.cff). Archive each data-producing release with a DOI before submitting a paper.
