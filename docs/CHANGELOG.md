# Changelog

All notable changes to ClinProg-Bench are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- [T3 scoring (#6)](https://github.com/yanmingyu92/clinprog-bench/issues/6).
  T3.3 tasks 032–041 now declare their study fields and preserve the association
  between each group and its values. Empty rubrics and unavailable reference
  fields fail closed. ADTTE 019 and 029 now score the parameter code, label and
  censoring rule. Only 019 requests and scores the time unit. The primary score
  remains mean per-field set F1. Passing these two tasks also requires the
  correct censoring rule. Both the reference clauses and the compact mapping
  in ADaM Specifications §3.5 are accepted in either order. Other free-text
  paraphrases can still lose credit. Run `uv run pytest -q tests/test_t3_scoring.py`
  to check all 50 T3 references and empty objects through `extraction.json`.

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

### Changed

- Historical T2 scores may be understated by the old severity vocabulary.
  Earlier T3 scores can be biased in either direction. Empty study rubrics
  awarded unearned credit, while ADTTE references received only partial
  credit. Rerun on the same revision for comparisons. No historical scores
  or reference answers were replaced.

[Unreleased]: https://github.com/yanmingyu92/clinprog-bench/compare/master...HEAD
