# Changelog

All notable changes to ClinProg-Bench are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- **T2.2 (validation review) tasks were unscoreable** — every one of the 25
  T2.2 gold files scored **0.0 against itself**, and so did every submission,
  including a perfect one. `LogReviewScorer` only knew the T2.1 item shape
  (`issues[]` with `severity` + `category`), while the T2.2 prompts and golds
  use per-task arrays (`findings`, `alignment_checks`, `coding_issues`,
  `discrepancies`, `gaps`) whose items carry no `category`. With no key
  tuples on either side the confusion counts were `tp = fp = fn = 0` and the
  primary F1 was a constant 0.0. The 20 T2.2 tasks that use the pseudo-slot
  `arr[].*` additionally reported a vacuous 1.0 for that slot, because
  `parse_json_path` looked up a literal `*` field on both sides.
  - `LogReviewScorer._score_slot_fill` now takes the arrays from
    `params.slots` (falling back to the T2.1 defaults when none are named).
    Items with both `severity` and `category` keep the `(severity, category)`
    key; any other item is keyed on all of its scalar fields, with severity
    normalised (gold `info` equals agent `low`, also at slot level).
  - `arr[].*` is expanded to the scalar fields the gold items actually carry,
    so `findings[].*` yields real `findings[].check` / `.status` / `.detail`
    metrics instead of an always-1.0 placeholder.
  - `parse_json_path` now rejects `*` with `ValueError` instead of silently
    returning `[]`.
  - The `confusion_matrix` path is unchanged. T2.1 scoring is unchanged on
    the real corpus (all 25 golds still self-score 1.0); the only visible
    difference is that a T2.1 item lacking `severity` or `category` now
    counts as a reported finding under `match_mode: exact` instead of being
    dropped.
  - Tests now cover the whole real T2 corpus: all 50 golds self-score 1.0,
    empty and non-JSON submissions score 0.0 with `fn > 0`, and no slot
    metric is vacuously true.
  - **Leaderboard impact.** The published T2 column (docs/leaderboard/,
    2026-04-27 runs) sampled 3 T2.2 tasks out of 5 T2 tasks per run; those
    task-runs were a hard 0 regardless of model output. Together with the
    severity fix above, the T2 numbers should be treated as a lower bound
    until the baselines are re-run; the stored T2.2 submissions also predate
    the adapter fix and use `issues` instead of the prompt's array key, so
    they still score 0 when re-scored.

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

- **Earlier leaderboard T2/T3 numbers may be understated.** Published T2/T3
  results were produced under the old adapter instruction, so a model that
  followed the adapter instead of each task's prompt was penalised on
  severity (and on the `description` slot) through no fault of its own. Treat
  those T2/T3 figures as a lower bound until the baselines are re-run with
  this fix; the gold files and leaderboard results themselves are unchanged.

[Unreleased]: https://github.com/yanmingyu92/clinprog-bench/compare/master...HEAD
