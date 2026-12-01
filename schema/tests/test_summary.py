"""
Tests for the summary schema and its examples.

The schema imports BDCHM from synthetic/bdchm.yaml; run synthetic/fetch-bdchm.sh first.
"""

import json
from pathlib import Path

import pytest
import yaml
from linkml.validator import validate
from linkml_runtime import SchemaView

SCHEMA_DIR = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = SCHEMA_DIR / "examples"
EXAMPLES = sorted(EXAMPLES_DIR.glob("*.yaml"))
BASE = EXAMPLES_DIR / "SYNTHETIC.SummaryResponse-t2d.yaml"
FOLLOW_UP = EXAMPLES_DIR / "SYNTHETIC.SummaryResponse-t2d-female.yaml"
OVERVIEW = EXAMPLES_DIR / "SYNTHETIC.SummaryResponse-overview.yaml"

SUMMARY_SLOTS = ("participants", "demographics", "conditions", "procedures", "drug_exposures", "measurements")
COUNT_SLOTS = ("participant_count", "record_count", "values")
CONCEPT_SLOTS = ("condition_concept", "procedure_concept", "drug_concept", "observation_type", "summarized_slot")

pytestmark = pytest.mark.skipif(
    not (SCHEMA_DIR.parent / "synthetic" / "bdchm.yaml").exists(),
    reason="BDCHM not fetched; run synthetic/fetch-bdchm.sh",
)


@pytest.fixture(scope="module")
def schema():
    """The schema with imports merged; the validator resolves them against the cwd otherwise."""
    view = SchemaView(str(SCHEMA_DIR / "summary.yaml"))
    view.merge_imports()
    return view.schema


@pytest.fixture
def errors(schema):
    return lambda instance: [r.message for r in validate(instance, schema, "SummaryResponse").results]


@pytest.fixture(params=EXAMPLES, ids=lambda p: p.name)
def example(request):
    return load(request.param)


def load(path):
    response = yaml.safe_load(path.read_text())
    for study in response["studies"]:
        for slot, nodes in response["summary"].items():
            study[slot] = project(nodes, study["research_study"])
    response["terms"] = [dict(curie=key, **value) for key, value in response.get("terms", {}).items()]
    return response


def project(nodes, study_id):
    result = []
    for node in nodes:
        contribution = next((s for s in node.get("studies", []) if s["research_study"] == study_id), None)
        if contribution is None:
            continue
        item = {k: v for k, v in node.items() if k not in ("studies", "values")}
        item["participant_count"] = contribution["participant_count"]
        if "values" in node:
            item["values"] = project(node["values"], study_id)
        result.append(item)
    return result


def summaries(study):
    """Every summary in a study, values included, paired with its parent."""
    stack = [(s, None) for slot in SUMMARY_SLOTS for s in study.get(slot) or []]
    while stack:
        summary, parent = stack.pop()
        yield summary, parent
        stack.extend((v, summary) for v in summary.get("values") or [])


def by_id(study):
    return {s["id"]: s for s, _ in summaries(study)}


def question(summary):
    """What a summary counts, without the counts."""
    return json.dumps({k: v for k, v in summary.items() if k not in COUNT_SLOTS}, sort_keys=True)


def counts(response):
    """Every count, keyed by study and the full set of ids it matches, filter included."""
    applied = frozenset(response.get("filter") or [])
    for study in response["studies"]:
        where = study["research_study"]
        yield (where, applied), study["participant_count"]
        for summary, _ in summaries(study):
            yield (where, applied | {summary["id"]}), summary["participant_count"]


def misplaced(response):
    """Records without a participant, and summaries with one."""
    records = [r for rs in (response.get("records") or {}).values() for r in rs]
    every_summary = [s for study in response["studies"] for s, _ in summaries(study)]
    return [r["id"] for r in records if "associated_participant" not in r] + [
        s["id"] for s in every_summary if "associated_participant" in s
    ]


def test_there_are_examples():
    assert EXAMPLES


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_example_validates(path, errors):
    assert errors(yaml.safe_load(path.read_text())) == []


def test_values_never_sum_past_their_concept(example):
    for study in example["studies"]:
        for summary, _ in summaries(study):
            values = summary.get("values") or []
            if values and summary.get("summarized_slot") != "race":
                assert sum(v["participant_count"] for v in values) <= summary["participant_count"], summary["id"]


def test_a_study_counts_one_granularity(example):
    parents = {t["curie"]: t.get("parents") or [] for t in example.get("terms") or []}

    def ancestors(curie):
        found, stack = set(), list(parents.get(curie, []))
        while stack:
            found.add(term := stack.pop())
            stack.extend(parents.get(term, []))
        return found

    for study in example["studies"]:
        concepts = {s["condition_concept"] for s, _ in summaries(study) if "condition_concept" in s}
        assert {c: ancestors(c) & concepts for c in concepts if ancestors(c) & concepts} == {}, study["research_study"]


def test_values_repeat_their_concept(example):
    for study in example["studies"]:
        for summary, parent in summaries(study):
            if parent is not None:
                concept = {k: parent[k] for k in CONCEPT_SLOTS if k in parent}
                assert concept and {k: summary.get(k) for k in concept} == concept, summary["id"]


def test_the_filter_is_defined_in_every_study(example):
    applied = set(example.get("filter") or [])
    assert all(applied <= by_id(study).keys() for study in example["studies"])


def test_studies_resolve_and_appear_once(example):
    studies = [s["research_study"] for s in example["studies"]]
    assert len(studies) == len(set(studies))
    assert set(studies) <= {s["id"] for s in example["research_studies"]}


def test_counts_are_consistent(example):
    seen = {}
    for key, n in counts(example):
        seen.setdefault(key, set()).add(n)
    assert {k: v for k, v in seen.items() if len(v) > 1} == {}


def test_concepts_resolve_in_terms(example):
    terms = {t["curie"]: t for t in example.get("terms") or []}
    referenced = set(example.get("focus") or [])
    referenced |= {p for t in terms.values() for p in t.get("parents") or []}
    referenced |= {r[end] for r in example.get("relations") or [] for end in ("subject", "object")}
    referenced |= {
        s["condition_concept"] for study in example["studies"] for s, _ in summaries(study) if "condition_concept" in s
    }
    assert referenced - terms.keys() == set()


def test_records_and_summaries_stay_apart(example):
    assert misplaced(example) == []


def test_a_follow_up_merges_without_conflict():
    merged = {}
    for response in (load(BASE), load(FOLLOW_UP)):
        for key, n in counts(response):
            merged.setdefault(key, set()).add(n)
    assert {k: v for k, v in merged.items() if len(v) > 1} == {}

    # The base's female count is the follow-up's total, in every study.
    shared = {k for k, _ in counts(load(BASE))} & {k for k, _ in counts(load(FOLLOW_UP))}
    assert len(shared) >= len(load(BASE)["studies"]), "the examples should overlap, or this test proves nothing"


def test_the_overview_is_unfiltered():
    overview = load(OVERVIEW)
    assert not overview.get("focus")
    assert not overview.get("filter")


def test_the_overview_counts_every_study(example):
    assert {s["research_study"] for s in example["studies"]} <= {s["research_study"] for s in load(OVERVIEW)["studies"]}


def test_a_filter_never_counts_more_than_the_overview(example):
    overview = {s["research_study"]: s for s in load(OVERVIEW)["studies"]}
    for study in example["studies"]:
        total = overview[study["research_study"]]
        assert study["participant_count"] <= total["participant_count"], study["research_study"]
        unfiltered = by_id(total)
        for summary, _ in summaries(study):
            if summary["id"] in unfiltered:
                assert summary["participant_count"] <= unfiltered[summary["id"]]["participant_count"], summary["id"]


def test_an_id_asks_one_question_everywhere():
    asked = {}
    for response in (load(BASE), load(FOLLOW_UP), load(OVERVIEW)):
        for study in response["studies"]:
            for summary, _ in summaries(study):
                asked.setdefault(summary["id"], set()).add(question(summary))
    assert {i: q for i, q in asked.items() if len(q) > 1} == {}


def test_missing_study_count_is_rejected(errors):
    response = yaml.safe_load(BASE.read_text())
    del response["studies"][0]["participant_count"]
    assert errors(response)


def test_missing_contribution_count_is_rejected(errors):
    response = yaml.safe_load(BASE.read_text())
    del response["summary"]["conditions"][0]["studies"][0]["participant_count"]
    assert errors(response)


TOTAL_CLASSES = ("SummaryResponse", "ParticipantSummary", "DemographySummary", "ConditionSummary",
                 "ProcedureSummary", "DrugExposureSummary", "MeasurementObservationSummary")


def test_released_total_is_optional(schema, errors):
    view = SchemaView(schema)
    for name in TOTAL_CLASSES:
        assert "participant_count" in view.class_slots(name), name
        assert not view.induced_slot("participant_count", name).required, name
    response = yaml.safe_load(BASE.read_text())
    assert "participant_count" not in response
    assert errors(response) == []


DISCLOSURE_SLOTS = ("min_count", "suppressed_study_count", "count_mode", "count_status", "outside_scope")


def test_the_schema_describes_data_not_disclosure(schema):
    """Disclosure fields belong to the profiles in summary-profiles.yaml, not to the data."""
    view = SchemaView(schema)
    assert [s for s in DISCLOSURE_SLOTS if s in view.all_slots()] == []
    assert not {"CountModeEnum", "CountStatusEnum"} & view.all_enums().keys()


@pytest.mark.parametrize("disclosure", ["min_count", "count_mode"])
def test_examples_carry_no_disclosure_fields(errors, disclosure):
    response = yaml.safe_load(BASE.read_text())
    assert errors(response) == []
    response[disclosure] = 10 if disclosure == "min_count" else "EXACT"
    assert errors(response)


def test_seed_is_optional(errors):
    response = yaml.safe_load(BASE.read_text())
    assert errors(response) == []
    response["seed"] = "diabetes"
    assert errors(response) == []
