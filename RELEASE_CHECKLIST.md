# Publication release checklist

This checklist is the handoff from a validated harness to a citable paper and
artifact. Do not mark a step complete from a pilot or an incomplete run.

## Data

- [ ] Connect AC power and verify both `pmset -g batt` and
      `ioreg -l -n AppleSmartBattery` report an externally connected charger.
- [ ] Run `make prepare-publication-matrix` and inspect one generated workload
      from each size.
- [ ] Run `make run-publication-matrix`.
- [ ] Confirm all 150 cells are recorded, successful, product-valid, and have
      no paired-output mismatches.
- [ ] Record the exact commit, toolchain, host, and matrix fingerprints.
- [ ] Exclude the calibration, quick smoke, and incomplete 1,000-module runs.

## Analysis and manuscript

- [ ] Run `make sanitize-results` and review the sanitized files for paths,
      usernames, credentials, and unrelated environment values.
- [ ] Run `make analyze-publication` and review `summary.csv`,
      `paired_effects.csv`, `matrix-status.json`, and the generated LaTeX table.
- [ ] Create and inspect the final figures from the generated CSV files.
- [ ] Replace the Results and Abstract placeholders with values generated from
      the frozen dataset; report uncertainty and invalid-cell accounting.
- [ ] State the layered-topology scope and the one-host/toolchain limitation.
- [ ] Rebuild the manuscript and inspect every page visually.

## Release and citation

- [ ] Remove generated build artifacts from Git and run the complete test suite.
- [ ] Update the software version, `CITATION.cff`, release date, and manuscript
      links in one release commit.
- [ ] Create a signed or otherwise reviewed GitHub release from the data-
      producing tag.
- [ ] Enable the repository in Zenodo, archive the GitHub release, and record
      the DOI.
- [ ] Insert the GitHub release URL and DOI into the manuscript and citation
      metadata.
- [ ] Run `make package-arxiv`; upload only the cleaned archive under `dist/`.
- [ ] Verify arXiv's generated PDF and metadata before final submission.
- [ ] After the arXiv identifier exists, add it to the paper, README, and
      citation metadata in a follow-up release.
