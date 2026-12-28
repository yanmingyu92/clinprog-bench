"""Spec extraction scorer for T3 tasks.

The slot_fill primary metric is mean per-slot set F1.
Handles both ``slot_fill`` and ``set_match`` oracle types.
"""

from __future__ import annotations

import json
from typing import Any

from clinprog_bench.scorers import BaseScorer, Score
from clinprog_bench.scorers._utils import (
    compute_f1,
    compute_set_metrics,
    extract_content,
    parse_json_path,
    read_gold,
)

# Submission output keys for T3 tasks.
_T3_KEYS = ["extraction.json"]


def _cnsr_rule(text: str) -> str:
    """Recognize the ADTTE fixture and reference clauses in either order."""
    clauses = sorted(" ".join(part.lower().split()) for part in text.split(","))
    if clauses in (
        ["0=event", "1=censored"],
        [
            "cnsr=0 if event occurred",
            "cnsr=1 if no event occurred before cutoff (censored)",
        ],
    ):
        return "0=event, 1=censored"
    return text


def _slot_values(data: dict[str, Any], slot: str, params: dict[str, Any]) -> set[str]:
    """Preserve row identity and JSON types for tasks that specify them."""
    row_key = params.get("row_key")
    if row_key and "[]." in slot:
        table, field = slot.split("[].", 1)
        rows = data.get(table, [])
        if not isinstance(rows, list):
            raise ValueError("Expected an array of records")
        seen: set[str] = set()
        values: set[str] = set()
        for row in rows:
            key = row.get(row_key) if isinstance(row, dict) else None
            if not isinstance(key, str) or not key.strip() or key in seen:
                raise ValueError("Missing or duplicate row identifier")
            seen.add(key)
            # Counts may coincide across groups or be absent for some groups.
            value = row.get(field)
            if slot == "parameters[].cnsr_logic" and isinstance(value, str):
                value = _cnsr_rule(value)
            if value is not None:
                values.add(json.dumps([key, value]))
        return values

    if not params.get("typed_values"):
        return set(parse_json_path(data, slot))

    value = data
    for part in slot.removesuffix("[]").split("."):
        if not isinstance(value, dict):
            return set()
        value = value.get(part)
    if slot.endswith("[]"):
        return {json.dumps(v) for v in value} if isinstance(value, list) else set()
    return {json.dumps(value)} if value is not None else set()


class SpecExtractScorer(BaseScorer):
    """Scorer for T3 spec interpretation tasks.

    The slot_fill primary metric is mean per-slot set F1.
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
        if oracle_type == "set_match":
            return self._score_set_match(task, submission, gold)
        msg = f"Unsupported oracle type: {oracle_type}"
        raise ValueError(msg)

    # ------------------------------------------------------------------
    # slot_fill path
    # ------------------------------------------------------------------

    def _score_slot_fill(self, task: Any, submission: Any, gold: Any) -> Score:
        params = task.expected_outputs.oracle.params
        slots: list[str] = params.get("slots", [])

        gold_text = read_gold(gold)
        sub_text = extract_content(submission, _T3_KEYS)

        failed = Score(
            task_id=task.task_id,
            category=task.category,
            pass_flag=False,
            primary_metric=0.0,
            secondary_metrics={s: 0.0 for s in slots},
        )
        if not slots or not sub_text.strip():
            return failed

        try:
            gold_data = json.loads(gold_text)
            sub_data = json.loads(sub_text)
        except (ValueError, TypeError):
            return failed
        if not isinstance(gold_data, dict) or not isinstance(sub_data, dict):
            return failed

        secondary: dict[str, float] = {}
        all_tp, all_fp, all_fn = 0, 0, 0
        for slot in slots:
            try:
                gold_vals = _slot_values(gold_data, slot, params)
                sub_vals = _slot_values(sub_data, slot, params)
            except ValueError:
                return failed
            if not gold_vals:
                # A path missing from the reference is a broken rubric.
                return failed

            f1, precision, recall = compute_set_metrics(sub_vals, gold_vals)
            secondary[slot] = f1
            secondary[f"{slot}_precision"] = precision
            secondary[f"{slot}_recall"] = recall
            all_tp += len(sub_vals & gold_vals)
            all_fp += len(sub_vals - gold_vals)
            all_fn += len(gold_vals - sub_vals)

        primary = sum(secondary[s] for s in slots) / len(slots)
        secondary["micro_f1"] = compute_f1(all_tp, all_fp, all_fn)
        secondary["exact_match"] = float(all_fp == 0 and all_fn == 0)
        # Preserve partial credit without passing a missing or reversed CNSR rule.
        required_ok = all(
            secondary.get(s) == 1.0 for s in params.get("required_slots", [])
        )
        return Score(
            task_id=task.task_id,
            category=task.category,
            pass_flag=primary >= 0.5 and required_ok,
            primary_metric=primary,
            secondary_metrics=secondary,
        )

    # ------------------------------------------------------------------
    # set_match path
    # ------------------------------------------------------------------

    def _score_set_match(self, task: Any, submission: Any, gold: Any) -> Score:
        params = task.expected_outputs.oracle.params
        expected_set: list[str] = params.get("expected_set", [])
        match_mode: str = params.get("match_mode", "exact")

        gold_text = read_gold(gold)
        sub_text = extract_content(submission, _T3_KEYS)

        if not sub_text.strip():
            return Score(
                task_id=task.task_id,
                category=task.category,
                pass_flag=False,
                primary_metric=0.0,
            )

        try:
            gold_data: dict[str, Any] = json.loads(gold_text)
            sub_data: dict[str, Any] = json.loads(sub_text)
        except (json.JSONDecodeError, TypeError):
            return Score(
                task_id=task.task_id,
                category=task.category,
                pass_flag=False,
                primary_metric=0.0,
            )

        gold_set = set(expected_set) if expected_set else set()

        # Try to extract items from submission
        sub_set: set[str] = set()
        for field in ("variables", "domains", "items"):
            items = sub_data.get(field)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        name = item.get("variable_name") or item.get("domain_code")
                        if name:
                            sub_set.add(str(name))
                    elif isinstance(item, str):
                        sub_set.add(item)

        # Also extract from gold if expected_set is empty
        if not gold_set:
            for field in ("variables", "domains", "items"):
                items = gold_data.get(field)
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            name = item.get("variable_name") or item.get("domain_code")
                            if name:
                                gold_set.add(str(name))

        f1, precision, recall = compute_set_metrics(sub_set, gold_set)

        if match_mode == "exact":
            primary = 1.0 if sub_set == gold_set else f1
        elif match_mode == "superset":
            primary = 1.0 if gold_set.issubset(sub_set) else f1
        else:
            primary = f1

        return Score(
            task_id=task.task_id,
            category=task.category,
            pass_flag=primary >= 0.5,
            primary_metric=primary,
            secondary_metrics={
                "f1": f1,
                "precision": precision,
                "recall": recall,
            },
        )


__all__ = ["SpecExtractScorer"]
