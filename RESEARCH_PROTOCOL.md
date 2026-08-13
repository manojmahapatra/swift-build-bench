# Research protocol

This document is the preregistration-style protocol for evaluating Bazel and XCBuild on generated, highly modular Swift projects. Amend it before data collection, commit the amendment, and archive the exact commit used for every reported experiment.

## Research questions

1. How do clean, no-op, implementation-change, and public-API-change build times vary between Bazel and XCBuild as Swift module count increases in a fixed layered graph family?
2. How much work does each build system avoid after each change type?
3. How do CPU consumption, peak aggregate memory, and build-products size vary by build system and scenario?
4. How sensitive are results to machine thermal pressure and repeated-run order under the fixed graph family?

## Initial hypotheses

- Clean-build performance will depend substantially on scheduler overhead and target count, not only source lines.
- Bazel will avoid a larger fraction of work for leaf implementation changes when the target graph is stable.
- Public-interface changes in high reverse-dependency modules will reduce reuse for both systems.
- Graph topology may interact with target count; topology effects are explicitly
  deferred by Amendment 1 and are not tested by the final matrix.

These hypotheses are directional starting points, not conclusions.

## Experimental unit

One experimental unit is one measured invocation of one build system, scenario, workload fingerprint, toolchain, and isolated build root. Incremental units have exactly one unmeasured priming build in the same build root.

## Independent variables

- Build system: Bazel or XCBuild
- Scenario: clean, no-op, leaf implementation, shared implementation, shared public API
- Module count: final series at 50, 250, and 500; the earlier 20-module pilot and 1,000-module exploratory run are not publication cells
- Graph topology: layered only for the final study; other graph families remain supported by the generator but are out of scope for this paper
- Sources and declarations per module
- Optional local or remote cache configuration, analyzed as a separate experiment

Do not mix remote-cache and local-only results in one treatment.

## Dependent variables

- Wall-clock seconds
- CPU seconds from the available system and build-tool measurements
- Peak aggregate process-tree RSS
- Work units executed and within-system work reuse
- Swift compile/module tasks, archive tasks, and link tasks
- Build-products bytes and final executable bytes
- Thermal-state distribution and maximum observed thermal pressure

Definitions are normative in `METRICS.md`.

## Controls

- Use the same physical Mac, active architecture, macOS version, Xcode/Swift toolchain, power source, and foreground/background application policy for all treatments in a run.
- Disable automatic OS and application updates during the experiment window.
- Connect AC power and record Low Power Mode state.
- The publication configurations require an AC preflight using both `pmset`
  and the battery's `ExternalConnected` state; a run will not start while the
  host is actually on battery.
- Close unrelated CPU-, disk-, and network-intensive applications.
- Do not compare results collected before and after a toolchain or OS update as one experiment.
- Generate both graphs from the same manifest. Do not hand-edit generated sources or either graph.
- Use a new isolated build root for every experimental unit.
- Randomize the full treatment schedule using the committed seed.
- Apply the configured cooldown before every measured invocation.
- Preserve failures; do not silently rerun and replace them.
- Treat a missing trial, failed prime/build/product execution, or differing paired executable output as an invalid experiment rather than analyzing it as a complete comparison.

## Trial count and summary statistics

The amended publication matrix uses five repetitions per build-system/scenario/module-count cell. It contains 150 measured cells (3 module counts x 1 topology x 5 scenarios x 2 systems x 5 repetitions). The 50-module, three-repetition calibration remains a harness diagnostic and is not pooled with the final series.

Report raw points, median, interquartile range, p90, p95, arithmetic mean, sample variance, standard deviation, and coefficient of variation. For between-system effects, report paired or blocked comparisons when the randomized schedule and machine conditions support them; include confidence intervals and an effect size. Do not rely only on a ratio of medians.

## Thermal policy

The probe samples `ProcessInfo.thermalState` during every measured build. This is an ordinal OS pressure signal (`nominal`, `fair`, `serious`, `critical`), not ambient or CPU die temperature.

The final publication configuration uses policy 3: pause until nominal before
each measured invocation and still report every observed transition. The
harness records thermal state continuously during the invocation and performs a
one-shot preflight check after the configured cooldown. A preflight timeout is
an explicit failed observation, not a silently skipped trial.

The alternatives considered before freezing the configuration were:

1. Include all trials and model thermal state as a covariate.
2. Exclude trials that begin above nominal or ever reach serious/critical.
3. Pause until nominal before starting and still report all transitions.

Never choose the policy after seeing which option favors a build system.

## Randomization and priming

The schedule contains every build-system/scenario/repetition tuple and shuffles it once with the configured seed. A clean scenario is measured in a fresh root. Every incremental scenario performs an unmeasured clean-to-warm priming build in its fresh root, waits for the configured cooldown, applies its change when applicable, and then measures.

This design makes incremental state reproducible, but priming cost is intentionally not included in incremental latency. Report priming failures separately.

`leaf` is the first module with no reverse dependencies, so its change is
localized to a consumer-side graph leaf. `shared` is the module with the largest
transitive reverse-dependency closure, with direct reverse dependencies and
stable module order as tie-breakers. The public-API scenario changes the
signature/default argument of a consumed `@inlinable` public function and
recursively uses dependency APIs, so the treatment affects downstream
compilation and runtime output rather than adding an unused declaration.

## Equivalence checks required before final collection

- Both systems compile the same generated Swift files and module edges from the manifest.
- Both use the same selected Xcode/Swift toolchain and active architecture.
- The final executables run successfully and print the same value.
- Product validation has a five-minute timeout for the publication workload;
  a timeout is a failed observation and remains in the raw trial record.
- Optimization, compilation mode, index-store, debug-information, and linking settings are inspected from representative verbose commands.
- No unexpected system libraries, plugins, scripts, or code-signing tasks dominate one graph.
- The clean build includes every generated module.

If exact compiler flags cannot be made identical, document the differences and explain whether they represent each build system's conventional configuration or a confounder.

The harness performs build-graph preflight, product execution, and paired-output
checks automatically. Before publication, still inspect representative recorded
commands (or verbose/aquery output) to confirm effective toolchain and compiler
flags rather than relying only on requested configuration.

## Exclusions and missing observations

A trial may be excluded only for a preregistered cause such as build failure, machine sleep, user interruption, insufficient disk, tool crash, or selected thermal policy. Preserve its directory and status in `trials.jsonl`. The report must state scheduled, recorded, successful, failed, and missing counts before presenting successful-trial summaries. Never delete an outlier solely because its duration is inconvenient.

## Threats to validity

- A synthetic codebase may not reproduce real Swift type-checking, macro, resource, test, Objective-C, or package-resolution costs.
- One Mac and toolchain do not establish general performance across hardware or versions.
- Xcode log task records and Bazel actions have different granularity.
- Static Swift libraries and a command-line executable do not model a complete iOS application build.
- Instrumentation adds overhead. It is applied consistently within each system, but not all metrics use identical native sources.
- Public-API invalidation behavior depends on Swift's dependency analysis and may change by toolchain.

## Publication sequence

1. Commit and tag the harness used for the pilot.
2. Run quick pilots; repair correctness and instrumentation issues without treating pilot data as final.
3. Freeze and preregister the final protocol, configurations, versions, and exclusion policy.
4. Run the 50-module calibration, review runtime/variance, then run the
   amended 50/250/500 layered matrix. The paper must not make topology claims.
5. Sanitize and checksum the raw data; retain the unsanitized source locally.
6. Publish raw data, analysis code, artifact checksums, and a DOI-backed release.
7. Draft the paper from the frozen data and disclose all deviations from this protocol.

## Amendment 1: reduced publication matrix (2026-08-13)

The original plan was not operationally proportionate: a full five-topology,
five-size series would require 2,500 measured cells, while a single 1,000-module
XCBuild priming/build observation took tens of minutes on the declared host.
Before collecting final data, the study is therefore narrowed to the
module-count question and the invalidation scenarios. The final matrix is
defined by `configs/publication-matrix.json` and the three size-specific configs
it names. It uses one deterministic layered graph family, module counts 50,
250, and 500, five repetitions, both build systems, and all five scenarios.

This amendment removes topology comparisons and any claim of universal scaling.
The generator's other graph families remain available for a future study. The
calibration and incomplete 1,000-module attempts are retained as development
history but are excluded from publication summaries.
