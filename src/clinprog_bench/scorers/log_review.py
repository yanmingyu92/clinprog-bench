"""Log review scorer for T2 tasks.

Computes a TP / FP / FN confusion matrix by matching agent-reported
findings against gold findings, then derives F1 as the primary metric.

The key used for matching follows the arrays named in the task's
``params.slots``. T2.1 items (``issues[]`` with ``severity`` and
``category``) are keyed on ``(severity, category)``. T2.2 validation
items (``findings``, ``alignment_checks``, ``coding_issues``,
``discrepancies``, ``gaps``) carry no ``category`` and are keyed on all
of their scalar fields, with severity normalised.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

from clinprog_bench.scorers import BaseScorer, Score
from clinprog_bench.scorers._utils import (
    compute_f1,
    extract_content,
    extract_json,
    parse_json_path,
    read_gold,
)

# Submission output keys for T2 tasks.
_T2_KEYS = ["review.json"]

# Default array field names in T2 JSON outputs, used when the task's slots
# name no array (T2.1 without slots, confusion_matrix path).
_ISSUE_ARRAY_FIELDS = ["issues", "discrepancies", "findings"]

# Wildcard suffix in a slot path: ``arr[].*`` names every scalar field.
_WILDCARD_SLOT_SUFFIX = "[].*"

# Scalar field types that can take part in a key tuple.
_SCALAR_TYPES = (str, int, float, bool)

# Canonical severity vocabulary used by the T2 gold files.
SEVERITY_VOCABULARY: tuple[str, ...] = ("high", "medium", "low")

# Single source of truth mapping every accepted severity label onto the gold
# vocabulary. Applied identically to gold and submission values before the
# (severity, category) tuples are compared, so a submission written in the
# conventional error|warning|info vocabulary scores the same as one written
# in high|medium|low.
SEVERITY_ALIASES: dict[str, str] = {
    "critical": "high",
    "error": "high",
    "fatal": "high",
    "blocker": "high",
    "high": "high",
    "warning": "medium",
    "warn": "medium",
    "moderate": "medium",
    "medium": "medium",
    "info": "low",
    "note": "low",
    "minor": "low",
    "low": "low",
}


def normalize_severity(value: Any) -> str:
    """Map a raw severity label onto the gold vocabulary ``high|medium|low``.

    Values already in the gold vocabulary are returned unchanged. Known
    synonyms (``critical|error -> high``, ``warning -> medium``,
    ``info -> low``) are mapped to their canonical level. Any other
    non-empty string is kept as-is (lowercased and stripped) so that an
    unrecognised vocabulary still matches itself on both sides instead of
    crashing or being silently promoted; an empty value stays empty.
    """
    raw = str(value).lower().strip()
    return SEVERITY_ALIASES.get(raw, raw)


class LogReviewScorer(BaseScorer):
    """Scorer for T2 code review tasks.

    Primary metric: F1 over the seeded-defect set (TP, FP, FN at
    severity + category granularity).
    """

    def score(
        self,
        task: Any,
        submission: Any,
        gold: Any,
    ) -> Score:
        oracle_type = task.expected_outputs.oracle.type
        if oracle_type == "slot_fill":
            return self._score_slot_fill(task, submission, gold)
        if oracle_type == "confusion_matrix":
            return self._score_confusion_matrix(task, submission, gold)
        msg = f"Unsupported oracle type: {oracle_type}"
        raise ValueError(msg)

    # ------------------------------------------------------------------
    # slot_fill path
    # ------------------------------------------------------------------

    def _score_slot_fill(self, task: Any, submission: Any, gold: Any) -> Score:
        params = task.expected_outputs.oracle.params
        slots: list[str] = params.get("slots", [])
        match_mode: str = params.get("match_mode", "superset")

        gold_text = read_gold(gold)
        sub_text = extract_content(submission, _T2_KEYS)

        if not sub_text.strip():
            return Score(
                task_id=task.task_id,
                category=task.category,
                pass_flag=False,
                primary_metric=0.0,
                secondary_metrics={"precision": 0.0, "recall": 0.0},
            )

        try:
            import json

            gold_data: dict[str, Any] = json.loads(gold_text)
            sub_data: dict[str, Any] = json.loads(sub_text)
        except (json.JSONDecodeError, TypeError):
            return Score(
                task_id=task.task_id,
                category=task.category,
                pass_flag=False,
                primary_metric=0.0,
            )

        gold_tuples = self._extract_issue_tuples(gold_data, slots)
        sub_tuples = self._extract_issue_tuples(sub_data, slots)

        tp, fp, fn = self._compute_confusion(sub_tuples, gold_tuples, match_mode)
        f1 = compute_f1(tp, fp, fn)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0

        # Also compute per-slot match rates
        secondary: dict[str, float] = {
            "precision": precision,
            "recall": recall,
            "tp": float(tp),
            "fp": float(fp),
            "fn": float(fn),
        }

        # ``arr[].*`` is not a path parse_json_path understands: expand it to
        # the scalar fields the gold items actually carry.
        for slot in self._expand_wildcard_slots(slots, gold_data):
            gold_vals = set(parse_json_path(gold_data, slot))
            sub_vals = set(parse_json_path(sub_data, slot))
            if slot.endswith(".severity"):
                gold_vals = {normalize_severity(v) for v in gold_vals}
                sub_vals = {normalize_severity(v) for v in sub_vals}
            if match_mode == "superset":
                secondary[slot] = 1.0 if gold_vals.issubset(sub_vals) else 0.0
            else:
                secondary[slot] = 1.0 if gold_vals == sub_vals else 0.0

        return Score(
            task_id=task.task_id,
            category=task.category,
            pass_flag=f1 >= 0.5,
            primary_metric=f1,
            secondary_metrics=secondary,
        )

    # ------------------------------------------------------------------
    # confusion_matrix path
    # ------------------------------------------------------------------

    def _score_confusion_matrix(self, task: Any, submission: Any, gold: Any) -> Score:
        params = task.expected_outputs.oracle.params
        expected_tp: int = params.get("expected_tp", 0)
        expected_fn: int = params.get("expected_fn", 0)

        sub_data = extract_json(submission, _T2_KEYS)

        if not sub_data:
            return Score(
                task_id=task.task_id,
                category=task.category,
                pass_flag=False,
                primary_metric=0.0,
            )

        sub_tuples = self._extract_issue_tuples(sub_data)
        # In confusion_matrix mode, every reported issue counts
        reported = len(sub_tuples)
        tp = min(reported, expected_tp)
        fp = max(0, reported - expected_tp)
        fn = max(0, expected_tp - tp)
        f1 = compute_f1(tp, fp, fn)

        return Score(
            task_id=task.task_id,
            category=task.category,
            pass_flag=f1 >= 0.5,
            primary_metric=f1,
            secondary_metrics={
                "tp": float(tp),
                "fp": float(fp),
                "fn": float(fn + expected_fn),
            },
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _issue_arrays(slots: Sequence[str] | None) -> list[str]:
        """Array names named by *slots* (``arr[].field``), in first-seen order.

        Falls back to ``_ISSUE_ARRAY_FIELDS`` when *slots* is empty or None.
        """
        if not slots:
            return list(_ISSUE_ARRAY_FIELDS)
        named = [slot.split("[]")[0] for slot in slots if "[]" in slot]
        return list(dict.fromkeys(named)) or list(_ISSUE_ARRAY_FIELDS)

    @staticmethod
    def _expand_wildcard_slots(
        slots: Iterable[str], gold_data: dict[str, Any]
    ) -> list[str]:
        """Replace ``arr[].*`` with ``arr[].<field>`` for each scalar gold field.

        Every other slot is passed through unchanged. A wildcard whose array
        is missing from the gold expands to nothing.
        """
        out: list[str] = []
        for slot in slots:
            if not slot.endswith(_WILDCARD_SLOT_SUFFIX):
                out.append(slot)
                continue
            array = slot[: -len(_WILDCARD_SLOT_SUFFIX)]
            items = gold_data.get(array)
            fields: list[str] = []
            for item in items if isinstance(items, list) else []:
                if isinstance(item, dict):
                    for key, val in item.items():
                        if isinstance(val, _SCALAR_TYPES) and key not in fields:
                            fields.append(key)
            out.extend(f"{array}[].{key}" for key in fields)
        return out

    @classmethod
    def _extract_issue_tuples(
        cls,
        data: dict[str, Any],
        slots: Sequence[str] | None = None,
    ) -> set[tuple[Any, ...]]:
        """Extract the key tuple of every finding in a review JSON.

        Items carrying both ``severity`` and ``category`` (every T2.1 gold
        item) are keyed on ``(severity, category)``, with the severity
        normalised through ``SEVERITY_ALIASES`` on both sides.

        When *slots* is given (slot_fill path), any other item is keyed on
        all of its scalar ``(field, value)`` pairs, so T2.2 shapes such as
        ``findings[{check, status, detail}]`` are scoreable. Without *slots*
        (confusion_matrix path) such items are ignored, as before.
        """
        tuples: set[tuple[Any, ...]] = set()

        for field in cls._issue_arrays(slots):
            items = data.get(field)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        severity = normalize_severity(item.get("severity", ""))
                        category = str(item.get("category", "")).lower().strip()
                        if severity and category:
                            tuples.add((severity, category))
                        elif slots is not None:
                            row = tuple(
                                (key, cls._normalize_field(key, val))
                                for key, val in sorted(item.items())
                                if isinstance(val, _SCALAR_TYPES)
                            )
                            if row:
                                tuples.add(row)

        return tuples

    @staticmethod
    def _normalize_field(key: str, val: Any) -> str:
        """Normalise one scalar field value for key comparison."""
        if key == "severity":
            return normalize_severity(val)
        return str(val).strip().lower()

    @staticmethod
    def _compute_confusion(
        sub_tuples: set[tuple[Any, ...]],
        gold_tuples: set[tuple[Any, ...]],
        match_mode: str,
    ) -> tuple[int, int, int]:
        """Compute TP, FP, FN for finding matching."""
        tp = len(sub_tuples & gold_tuples)
        fp = len(sub_tuples - gold_tuples)

        if match_mode == "superset":
            # Extra submissions are acceptable, not false positives
            fp = 0
            fn = len(gold_tuples - sub_tuples)
        else:
            fn = len(gold_tuples - sub_tuples)

        return tp, fp, fn


__all__ = [
    "SEVERITY_ALIASES",
    "SEVERITY_VOCABULARY",
    "LogReviewScorer",
    "normalize_severity",
]
