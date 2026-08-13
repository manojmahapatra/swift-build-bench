# Paper outline

## Working title

**Build-System Performance in Highly Modular Swift Projects: A Reproducible Comparison of Bazel and XCBuild**

Do not put “1,000 modules” in the final title unless the study reports a module-count series and uses 1,000 as its upper bound rather than its only observation.

## Candidate venues

- MOBILESoft research or technical track
- ICSE Software Engineering in Practice
- IEEE Software, if reframed as a rigorously supported practitioner study

Select the venue before final experiments because page limits, artifact requirements, review model, and preprint policy affect the design.

## Draft abstract structure

1. **Context:** Highly modular Swift codebases trade architectural boundaries for larger dependency graphs and build-system overhead.
2. **Gap:** Public, controlled evidence comparing Bazel and XCBuild on identical Swift graphs is limited.
3. **Method:** Generate deterministic graphs across module counts and topologies; measure clean and incremental scenarios through randomized repeated trials on declared Mac hardware and toolchains.
4. **Results:** Insert effect sizes, confidence intervals, and variability only after the final dataset is frozen.
5. **Contribution:** Open generator, workload manifests, raw observations, and analysis suitable for independent reproduction.

## Claimed contributions to test

1. An open generator that creates semantically equivalent Bazel and native Xcode build graphs from one specification.
2. A measurement protocol for clean, no-op, implementation, and public-interface changes with thermal and machine-state evidence.
3. Empirical results across three module counts in one declared layered graph family—not a single synthetic point.
4. Practical guidance about when module count and invalidation behavior dominate Swift iteration latency.

These are proposed contributions. The final paper must weaken or remove any claim the evidence does not support.

## Section plan

### 1. Introduction

- Developer iteration latency in large Swift codebases
- Why target count and dependency topology matter
- Evidence gap and study questions
- Contributions and artifact availability

### 2. Background

- Swift compilation and module boundaries
- Bazel actions, declared graphs, and local/remote caching
- Xcode project graphs and XCBuild incremental scheduling
- Why native cache-hit counts are not directly comparable

### 3. Benchmark design

- Generator and code characteristics
- Graph families and reachability
- Equivalent build products and settings
- Mutation scenarios
- Threat-reduction decisions: no simulator, signing, assets, or app packaging in the baseline

### 4. Experimental method

- Hardware and software environment
- Randomization, priming, cooldown, thermal policy, and repetitions
- Metric definitions and instrumentation overhead
- Statistical analysis and exclusion policy

### 5. Results

- RQ1: clean scaling by module count and topology
- RQ2: no-op and implementation-change reuse
- RQ3: shared public-interface invalidation
- RQ4: CPU, memory, output size, and thermal interaction
- Sensitivity and robustness checks

### 6. Discussion

- Interpreting scheduling versus compilation cost
- Implications for mobile-platform teams
- Cases where the synthetic workload does and does not transfer to production
- Follow-up experiments for iOS apps, resources, tests, macros, and mixed Swift/Objective-C

### 7. Threats to validity

- Synthetic workload realism
- One toolchain/hardware generation
- Instrumentation differences
- Task granularity mismatch
- External validity to complete iOS applications

### 8. Related work

- Build-system and incremental-build studies
- Developer productivity and build latency
- Swift compiler/build performance research
- Public large-scale mobile build migrations

### 9. Conclusion

- Evidence-backed findings only
- Artifact and replication invitation

## Figures and tables to produce

- Wall-time scaling curves by module count and scenario for the layered graph family
- Work-reuse distributions within each build system
- CPU versus wall-time scatter plot
- Peak RSS distributions
- Dependency graph descriptors and workload-size table
- Toolchain and machine configuration table
- Paired effect-size table with confidence intervals

The amended matrix is intentionally narrower than the original plan. The paper
must state that topology sensitivity is future work and must not infer results
for the unsupported graph families.

Avoid a bar chart of only median 1,000-module results; it hides variance and invites overgeneralization.

## Artifact release checklist

- Tagged source release
- Archived DOI, preferably through Zenodo or an equivalent research repository
- Exact generated manifests and SHA-256 inputs
- Raw JSONL trials and machine metadata
- Analysis CSV and scripts
- License and citation metadata
- Reproduction instructions tested on a clean Mac account
- Employer IP/publication approval
- Venue artifact-evaluation badge requirements
