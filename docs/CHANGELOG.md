# Changelog

All notable changes to ClinProg-Bench are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- Aligned the author and maintainer fields in the citation, package metadata,
  data card and Croissant record with the name Jaime Yan in the README and
  license. Earlier records used the name Yanming Yu for the same maintainer.
  Removed an invalid ORCID from the current metadata. The historical review
  materials, archived release, tasks, scoring code and results are unchanged.

- **Severity vocabulary mismatch between the baseline adapter and the T2 gold
  files** (reported in [#1](https://github.com/yanmingyu92/clinprog-bench/issues/1)).
  The baseline adapter (`runners/adapters/_base.py`) instructed models to
  return `severity: "error|warning|info"`, while every T2 gold file uses
  `high|medium|low`, and `LogReviewScorer` compared the literal
  `(severity, category)` tuples with no mapping. A model that obeyed the
  adapter literally could therefore never match on severity.
  - The adapter instruction for T2 now asks for `"severity": "high|medium|low"`,
    keeps `issues` as the default array key, and defers to the task prompt for
    the array key and field names (the example fields are now `category` and
    `description`, which are the fields the T2 task prompts and gold slots use,
    instead of `line`/`message`).
  - `LogReviewScorer` now normalises severities through a single explicit map
    (`SEVERITY_ALIASES`, applied to both gold and submission in
    `_extract_issue_tuples`): `critical|error|high -> high`,
    `warning|medium -> medium`, `info|low -> low`. Any other non-empty string is
    kept as-is (lowercased, stripped) so an unrecognised vocabulary still
    matches itself rather than crashing; values already in `high|medium|low`
    are unchanged.

- **Severity vocabulary mismatch between the baseline adapter and the T2 gold
  files** (reported in [#1](https://github.com/yanmingyu92/clinprog-bench/issues/1)).
  The baseline adapter (`runners/adapters/_base.py`) instructed models to
  return `severity: "error|warning|info"`, while every T2 gold file uses
  `high|medium|low`, and `LogReviewScorer` compared the literal
  `(severity, category)` tuples with no mapping. A model that obeyed the
  adapter literally could therefore never match on severity.
  - The adapter instruction for T2 now asks for `"severity": "high|medium|low"`,
    keeps `issues` as the default array key, and defers to the task prompt for
    the array key and field names (the example fields are now `category` and
    `description`, which are the fields the T2 task prompts and gold slots use,
    instead of `line`/`message`).
  - `LogReviewScorer` now normalises severities through a single explicit map
    (`SEVERITY_ALIASES`, applied to both gold and submission in
    `_extract_issue_tuples`): `critical|error|high -> high`,
    `warning|medium -> medium`, `info|low -> low`. Any other non-empty string is
    kept as-is (lowercased, stripped) so an unrecognised vocabulary still
    matches itself rather than crashing; values already in `high|medium|low`
    are unchanged.

- **T3 output written under the wrong key by the baseline adapter.** T2 and
  T3 share the output kind `json`, and `runners/adapters/_base.py` chose the
  submission key from the kind, so every T3 LLM run was stored under
  `review.json` instead of the `extraction.json` named in the runner
  contract and by `SpecExtractScorer`. Scoring only worked because
  `extract_content` falls back to the first output value. The key is now
  chosen by category (T2 → `review.json`, T3 → `extraction.json`); stored
  leaderboard submissions are unchanged and still score as before.
- **Runner contract and docs now describe the real T2 output.**
  `contract.md` §3.1 documented `{line, severity, category, message}`,
  which matches no gold file; it now describes `issues[]` with
  `severity|category|description` for T2.1 and the per-task array key for
  T2.2, and names `extraction.json` for T3. `DATA_CARD.md` listed the T2
  oracle as `set_match / confusion_matrix`; all 50 T2 tasks are `slot_fill`.



### Changed

- **Earlier leaderboard T2/T3 numbers may be understated.** Published T2/T3
  results were produced under the old adapter instruction, so a model that
  followed the adapter instead of each task's prompt was penalised on
  severity (and on the `description` slot) through no fault of its own. Treat
  those T2/T3 figures as a lower bound until the baselines are re-run with
  this fix; the gold files and leaderboard results themselves are unchanged.

[Unreleased]: https://github.com/yanmingyu92/clinprog-bench/compare/master...HEAD
