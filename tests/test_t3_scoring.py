"""Regression tests for the T3 scoring issues in #6."""

from __future__ import annotations

import json
import runpy
from pathlib import Path

import pytest

from clinprog_bench.runners import Submission
from clinprog_bench.schema import validate_task_file
from clinprog_bench.scorers._utils import read_gold
from clinprog_bench.scorers.spec_extract import SpecExtractScorer

TASKS = Path("tasks/T3_spec")
TASK_FILES = sorted(TASKS.glob("T3.*.json"))
POPULATIONS = "T3.3.populations.033"
ADTTE = ["T3.2.adam_adtte_extract.019", "T3.2.adam_adtte_event_extract.029"]


def _task(task_id):
    return validate_task_file(TASKS / f"{task_id}.json")


def _gold(task):
    return json.loads(read_gold(task.expected_outputs.gold_path))


def _score(task, data):
    submission = Submission(
        task_id=task.task_id,
        agent_name="regression",
        outputs={"extraction.json": json.dumps(data)},
    )
    return SpecExtractScorer().score(task, submission, task.expected_outputs.gold_path)


@pytest.mark.parametrize("path", TASK_FILES, ids=lambda p: p.stem)
def test_gold_and_empty_controls(path):
    task = validate_task_file(path)
    assert task.expected_outputs.oracle.params["slots"]
    gold = _score(task, _gold(task))
    assert gold.primary_metric == gold.secondary_metrics["exact_match"] == 1
    assert gold.pass_flag
    empty = _score(task, {})
    assert empty.primary_metric == 0
    assert not empty.pass_flag


def test_generator_matches_shipped_rubrics():
    assert len(TASK_FILES) == 50
    tasks, gold = runpy.run_path("scripts/build_T3.py")["_build_scale"]()
    affected = [t for t in tasks if t["task_id"] in ADTTE or t["subcategory"] == "T3.3"]
    assert len(affected) == 12
    for generated in affected:
        task_id = generated["task_id"]
        task = _task(task_id)
        assert task.inputs.prompt == generated["inputs"]["prompt"]
        assert (
            task.expected_outputs.oracle.params
            == generated["expected_outputs"]["oracle"]["params"]
        )
        assert _gold(task) == gold[task_id]


def test_empty_or_broken_rubric_fails_closed():
    task = _task(POPULATIONS)
    for slots in ([], ["populations[].name", "populations[].missing"]):
        task.expected_outputs.oracle.params["slots"] = slots
        result = _score(task, _gold(task))
        assert result.primary_metric == 0
        assert not result.pass_flag


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        1,
        {"populations": [None]},
        {"populations": [{"name": "ITT", "n": 999}]},
    ],
)
def test_invalid_and_reported_population_examples(data):
    result = _score(_task(POPULATIONS), data)
    assert result.primary_metric == 0
    assert not result.pass_flag


def test_population_counts_belong_to_named_rows():
    task = _task(POPULATIONS)
    data = _gold(task)
    rows = data["populations"]
    rows[0], rows[1] = rows[1], rows[0]
    assert _score(task, data).primary_metric == 1
    # A second group also has 254 participants. Its count cannot cover both.
    count = rows[0].pop("n")
    partial = _score(task, data)
    assert 0 < partial.secondary_metrics["populations[].n"] < 1
    rows[0]["n"], rows[2]["n"] = rows[2]["n"], count
    swapped = _score(task, data)
    assert swapped.secondary_metrics["exact_match"] == 0
    assert swapped.secondary_metrics["populations[].n"] == pytest.approx(1 / 3)
    rows.append(rows[0])
    assert not _score(task, data).pass_flag


def test_visit_lists_and_scalar_types():
    task = _task("T3.3.schedule_assess.037")
    data = _gold(task)
    data["assessments_per_visit"]["Week 8"].pop()
    assert (
        0 < _score(task, data).secondary_metrics["assessments_per_visit.Week 8[]"] < 1
    )
    task = _task("T3.3.primary_endpoint.034")
    data = _gold(task)
    data["primary_endpoint"]["type_iii_ss"] = "True"
    assert _score(task, data).secondary_metrics["primary_endpoint.type_iii_ss"] == 0


@pytest.mark.parametrize(
    ("task_id", "fraction"), [(ADTTE[0], 1 / 4), (ADTTE[1], 1 / 3)]
)
def test_adtte_requires_censoring_rule(task_id, fraction):
    task = _task(task_id)
    code_only = _score(task, {"parameters": [{"paramcd": "TTDE"}]})
    assert code_only.primary_metric == pytest.approx(fraction)
    assert not code_only.pass_flag
    data = _gold(task)
    row = data["parameters"][0]
    row["cnsr_logic"] = ", ".join(reversed(row["cnsr_logic"].split(", ")))
    assert _score(task, data).primary_metric == 1
    row["cnsr_logic"] = "0=event, 1=censored"  # ADaM Specifications, section 3.5
    assert _score(task, data).primary_metric == 1
    row["cnsr_logic"] = "0=censored, 1=event"
    assert not _score(task, data).pass_flag
    del row["cnsr_logic"]
    assert not _score(task, data).pass_flag
    row["cnsr_logic"] = "CNSR=1 for an event, CNSR=0 for censoring"
    result = _score(task, data)
    assert result.secondary_metrics["parameters[].cnsr_logic"] == 0
    assert not result.pass_flag
