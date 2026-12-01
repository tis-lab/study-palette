"""
The per-tier examples in schema/examples/profiles follow the disclosure policy.

They are generated from exact example counts (the overview, and the filtered T2D example) by
schema/generate_profile_examples.py. These tests check the output, not the generator's code paths:
each file passes its profile, and the released numbers satisfy the policy's counting rules when
recomputed from the exact counts.
"""

import json
from itertools import combinations, pairwise
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from linkml.generators.jsonschemagen import JsonSchemaGenerator

from schema import generate_profile_examples as gen

SCHEMA_DIR = Path(__file__).resolve().parent.parent
BDCHM = SCHEMA_DIR.parent / "synthetic" / "bdchm.yaml"
PROFILES = {suffix: profile for profile, suffix in gen.SUFFIXES.items()}
EXACT_PROFILES = {"ExactTotalsSummaryResponse", "ExactBreakdownSummaryResponse"}


def read(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


POLICY = read(gen.POLICY)
VIEWS = gen.views()
OVERVIEW = VIEWS["overview"]
DISCLOSURES = {label: gen.Disclosure(view, POLICY) for label, view in VIEWS.items()}
MIN_COUNT = POLICY["counting"]["min_count"]
NOISE = POLICY["counting"]["noise"]
EXAMPLES = sorted(gen.OUTPUT.glob("*.yaml"))
PROFILE_CLASSES = read(SCHEMA_DIR / "summary-profiles.yaml")["classes"]
COUNT_FIELDS = {"participant_count", "count_status", "count_mode"}


def parts(path):
    """Split an example's name into (source label, tier, profile)."""
    label, tier, suffix = path.stem.removeprefix("SYNTHETIC.SummaryResponse-").rsplit("-", 2)
    return label, tier, PROFILES[suffix]


def profile_of(path):
    return parts(path)[2]


def view_of(path):
    return VIEWS[parts(path)[0]]


def disclosure_of(path):
    return DISCLOSURES[parts(path)[0]]


def cells(response, path):
    """
    Every count-bearing entry, keyed by (node, column) as the generator keys them.

    A total covers every study, except in Exact Totals, where it covers the studies within exact
    scope and outside_scope covers the rest.
    """
    total, outside = gen.TOTAL, None
    if profile_of(path) == "ExactTotalsSummaryResponse":
        total, outside = gen.scope_columns(view_of(path))
    found = {}
    if "participant_count" in response or "count_mode" in response:
        found[(gen.ROOT, total)] = response
    if outside and "outside_scope" in response:
        found[(gen.ROOT, outside)] = response["outside_scope"]
    for study in response["studies"]:
        found[(gen.ROOT, study["research_study"])] = study

    def walk(node):
        found[(node["id"], total)] = node
        if outside and "outside_scope" in node:
            found[(node["id"], outside)] = node["outside_scope"]
        for contribution in node.get("studies") or []:
            found[(node["id"], contribution["research_study"])] = contribution
        for value in node.get("values") or []:
            walk(value)

    for nodes in response["summary"].values():
        for node in nodes:
            walk(node)
    return found


def declared(path):
    """Return the figures a file's profile declares it releases, and the scopes whose studies it lists."""
    annotations = PROFILE_CLASSES[profile_of(path)]["annotations"]
    return annotations["releases"]["value"], annotations["lists_studies"]["value"]


def scopes(view):
    """Map each release scope to the studies it covers, for the example caller."""
    inside, outside = gen.scope_columns(view)
    return {"ALL": frozenset(view.studies), "INSIDE_EXACT_SCOPE": inside, "OUTSIDE_EXACT_SCOPE": outside}


def lists_below(path):
    """Say whether the file's per-group figures list groups below min_count, as its stage decides."""
    _, tier, profile = parts(path)
    return profile not in gen.PER_GROUP or gen.lists_below_min_count(POLICY, tier, profile)


def figure_columns(view, figure):
    """Return the columns a declared figure fills: one per study, or one across its scope."""
    groups = scopes(view)[figure["scope"]]
    if not groups:
        return []
    if figure["split"] == "PER_CONSENT_GROUP":
        return sorted(groups)
    return [gen.TOTAL if figure["scope"] == "ALL" else groups]


def released(response, path):
    """Cells that carry a count, with how it was produced."""
    return {cell: (entry["count_mode"], entry["participant_count"])
            for cell, entry in cells(response, path).items() if "participant_count" in entry}


@pytest.fixture(params=EXAMPLES, ids=lambda p: p.name)
def example(request):
    return request.param, read(request.param)


def test_examples_are_current():
    """Rerunning the generator reproduces the committed files exactly, and nothing else is there."""
    generated = gen.generate()
    assert sorted(generated) == [p.name for p in EXAMPLES]
    for path in EXAMPLES:
        assert path.read_text(encoding="utf-8").replace("\r\n", "\n") == generated[path.name], path.name


def test_every_source_has_an_example_per_tier_profile():
    expected = {gen.filename(label, t, p) for label in gen.SOURCES for t, p in gen.tier_profiles(POLICY)
                if gen.can_run(POLICY, t, VIEWS[label])}
    assert {p.name for p in EXAMPLES} == expected
    assert {t for t, _ in gen.tier_profiles(POLICY)} == {"public", "authenticated", "authorized"}


def test_public_examples_stay_within_the_fixed_table():
    """Public examples combine no more filter terms than the public stage that reads the fixed table allows."""
    public_tier = next(t for t in POLICY["tiers"] if t["name"] == "public")
    depth = max(s.get("max_terms", 1) for s in public_tier["stages"] if s["available"] and s.get("operators"))
    public = [p for p in EXAMPLES if parts(p)[1] == "public"]
    assert all(len(view_of(p).filter) <= depth for p in public)
    assert any(len(view_of(p).filter) > 1 for p in public), "no public example combines terms, so this proves little"


def test_examples_are_labelled_synthetic():
    for path in EXAMPLES:
        assert path.name.startswith("SYNTHETIC.")
        assert path.read_text(encoding="utf-8").startswith("# SYNTHETIC:")


@pytest.mark.parametrize("label", gen.SOURCES)
def test_roster_reproduces_every_source(label):
    view = VIEWS[label]
    for study in view.studies:
        for node_id in (gen.ROOT, *view.nodes):
            assert len(view.members(node_id, study)) == view.count(node_id, study), (label, node_id, study)


def test_enrollments_belong_to_one_study():
    ids = [OVERVIEW.members(gen.ROOT, s) for s in OVERVIEW.studies]
    assert all(a.isdisjoint(b) for a, b in combinations(ids, 2))


def test_each_cohort_is_drawn_from_the_one_it_narrows():
    """The overview contains T2D, and T2D contains its female follow-up, summary by summary."""
    levels = list(VIEWS.values())
    for outer, inner in pairwise(levels):
        assert set(outer.filter) < set(inner.filter), (outer.label, inner.label)
        for study in inner.studies:
            assert inner.cohort(study) < outer.cohort(study), (inner.label, study)
            for node_id in set(inner.nodes) & set(outer.nodes):
                assert inner.members(node_id, study) <= outer.members(node_id, study), (inner.label, node_id, study)


def test_a_follow_up_cohort_is_its_base_narrowed_by_the_added_term():
    """T2D-female is exactly T2D's participants with sex FEMALE."""
    t2d, female = VIEWS["t2d"], VIEWS["t2d-female"]
    (added,) = set(female.filter) - set(t2d.filter)
    for study in female.studies:
        assert female.cohort(study) == t2d.members(added, study)


def test_sources_are_unshaped_data():
    """
    The sources follow summary.yaml: no disclosure fields, and every count, however small. The
    policy is applied only when shaping, so a source below min_count must still be shaped as one.
    """
    for view in VIEWS.values():
        assert not {"min_count", "count_mode", "suppressed_study_count", "outside_scope"} & view.source.keys()
    small = [(label, node_id, study) for label, view in VIEWS.items() for node_id in view.nodes
             for study in view.studies if 0 < view.count(node_id, study) < MIN_COUNT]
    assert small, "no source count is below min_count, so suppression is never exercised"


@pytest.mark.skipif(not BDCHM.exists(), reason="BDCHM not fetched; run synthetic/fetch-bdchm.sh")
def test_example_passes_its_profile(example):
    path, response = example
    schema = JsonSchemaGenerator(str(SCHEMA_DIR / "summary-profiles.yaml"), top_class=profile_of(path),
                                 not_closed=False).serialize()
    errors = [e.message for e in Draft202012Validator(json.loads(schema)).iter_errors(response)]
    assert errors == []


def test_examples_keep_their_query(example):
    path, response = example
    source = view_of(path).source
    for key in ("release", "focus", "filter"):
        assert response.get(key) == source.get(key), key
    assert response["min_count"] == MIN_COUNT
    assert "records" not in response


def test_obfuscated_counts_respect_min_count_and_noise(example):
    path, response = example
    disclosure = disclosure_of(path)
    for cell, (mode, count) in released(response, path).items():
        if mode != "OBFUSCATED":
            continue
        exact = disclosure.exact(cell)
        assert exact >= MIN_COUNT, f"{cell}: released a count below min_count"
        assert count >= MIN_COUNT, cell
        noisy = range(exact + NOISE["min"], exact + NOISE["max"] + 1)
        assert count in noisy or count == MIN_COUNT, cell


def test_a_participant_set_gets_the_same_noise_everywhere():
    seen, released_counts = {}, 0
    for path in EXAMPLES:
        for cell, (mode, count) in released(read(path), path).items():
            if mode == "OBFUSCATED":
                seen.setdefault(view_of(path).members(*cell), set()).add(count)
                released_counts += 1
    assert {len(m): c for m, c in seen.items() if len(c) > 1} == {}
    assert len(seen) < released_counts, "no participant set appears twice, so this test proves nothing"


def test_a_filtered_cohort_and_its_overview_share_noise():
    """The T2D filter's participants are the T2D cohort, so both files report one set the same way."""
    t2d = VIEWS["t2d"]
    filter_set = frozenset().union(*(t2d.cohort(s) for s in t2d.studies))
    assert t2d.members(gen.ROOT, gen.TOTAL) == filter_set
    assert t2d.members(t2d.filter[0], gen.TOTAL) == filter_set


def test_suppressed_counts_say_why(example):
    path, response = example
    for cell, entry in cells(response, path).items():
        status = entry.get("count_status")
        if status == "BELOW_MIN_COUNT":
            assert disclosure_of(path).exact(cell) < MIN_COUNT, cell
        if status in ("BELOW_MIN_COUNT", "WITHHELD"):
            assert "participant_count" not in entry, cell


def test_nothing_hidden_can_be_derived(example):
    """Wherever a parent and some parts are released, the hidden remainder is zero or at least min_count."""
    path, response = example
    view, disclosure = view_of(path), disclosure_of(path)
    shown = released(response, path)
    for parent, children in protected_groups(view, {c for _, c in cells(response, path)}):
        if parent not in shown or shown[parent][0] == "EXACT":
            continue
        reported = [p for p in children if p in shown]
        remainder = disclosure.exact(parent) - sum(disclosure.exact(p) for p in reported)
        if len(reported) < len(children) or remainder > 0:
            assert remainder < 0 or remainder >= MIN_COUNT, (parent, remainder)


def protected_groups(view, columns):
    """
    The parents and parts the policy protects, built from its wording rather than the generator's.

    Totals over their study contributions; each summary over its values; and the cohort total over
    each facet, and over each facet's values, counting the implied "not recorded" part. Facets are
    never grouped together: they overlap, so their sum would hide every gap.
    """
    groups = [((n, gen.TOTAL), [(n, s) for s in view.studies]) for n in (gen.ROOT, *view.nodes)]
    for column in columns:
        for node_id in view.nodes:
            if view.children[node_id]:
                groups.append(((node_id, column), [(v, column) for v in view.children[node_id]]))
        for facet in view.children[gen.ROOT]:
            groups.append(((gen.ROOT, column), [(facet, column)]))
            if view.children[facet]:
                groups.append(((gen.ROOT, column), [(v, column) for v in view.children[facet]]))
    return groups


def test_cohort_minus_a_facet_is_never_a_small_count(example):
    """Wherever both are released, cohort minus a facet (its "not recorded" part) is zero or at least min_count."""
    path, response = example
    shown, disclosure, view = released(response, path), disclosure_of(path), view_of(path)
    for column in {c for _, c in cells(response, path)}:
        if (gen.ROOT, column) not in shown or shown[(gen.ROOT, column)][0] == "EXACT":
            continue
        for facet in view.children[gen.ROOT]:
            if (facet, column) in shown:
                gap = disclosure.exact((gen.ROOT, column)) - disclosure.exact((facet, column))
                assert gap == 0 or gap >= MIN_COUNT, (facet, column, gap)


def test_the_cohort_facet_check_has_cases_to_catch():
    """The examples include a cohort whose race gap is below min_count, so the check above is exercised."""
    t2d = DISCLOSURES["t2d"]
    study_two = "palette:study_two"
    gap = t2d.exact((gen.ROOT, study_two)) - t2d.exact(("palette:demography/race", study_two))
    assert 0 < gap < MIN_COUNT


def test_exact_counts_stay_in_exact_scope(example):
    path, response = example
    exact = {cell for cell, (mode, _) in released(response, path).items() if mode == "EXACT"}
    if profile_of(path) not in EXACT_PROFILES:
        assert exact == set()
        return
    inside, _ = gen.scope_columns(view_of(path))
    assert exact and {c for _, c in exact} <= inside | {inside}
    for cell, (mode, count) in released(response, path).items():
        if mode == "EXACT":
            assert count == disclosure_of(path).exact(cell), cell


def test_exact_and_obfuscated_figures_are_never_combined(example):
    """No count covers studies both inside and outside exact scope, and each scope keeps its own mode."""
    path, response = example
    if profile_of(path) not in EXACT_PROFILES:
        return
    inside, outside = gen.scope_columns(view_of(path))
    for (_, column), (mode, _) in released(response, path).items():
        assert column != gen.TOTAL, "a total spans both scopes"
        covered = column if isinstance(column, frozenset) else frozenset({column})
        assert covered <= inside or covered <= outside, column
        assert mode == ("EXACT" if covered <= inside else "OBFUSCATED"), column


def test_no_per_study_counts_outside_scope_before_stage_5(example):
    """
    Outside exact scope, Exact Totals gives only what Totals gives: studies listed without counts,
    and one figure across all of them. Per-study counts outside scope wait for stage 5.
    """
    path, response = example
    if profile_of(path) != "ExactTotalsSummaryResponse":
        return
    _, outside = gen.scope_columns(view_of(path))
    assert outside, "every study is in scope, so this test proves nothing"
    shown = released(response, path)
    assert not [cell for cell in shown if cell[1] in outside], "a per-study count outside scope"
    for study in response["studies"]:
        if study["research_study"] in outside:
            assert study["count_status"] == "LISTED", study
    assert any(column == outside for _, column in shown), "no figure outside scope at all"


def test_examples_release_only_what_their_profile_declares(example):
    """Every count-bearing entry is a declared figure in its declared count_mode, or a study listed without a count."""
    path, response = example
    view = view_of(path)
    figures, lists = declared(path)
    expected = {column: f for f in figures for column in figure_columns(view, f)}
    listable = frozenset().union(*(scopes(view)[s] for s in lists))
    for (node_id, column), entry in cells(response, path).items():
        if not COUNT_FIELDS & entry.keys():
            continue
        if entry.get("count_status") == "LISTED":
            assert node_id == gen.ROOT and column in listable, (node_id, column)
            continue
        assert column in expected, f"{node_id}: {column} is not a declared figure"
        assert entry["count_mode"] == expected[column]["count_mode"], (node_id, column)


def test_examples_release_every_figure_their_profile_declares(example):
    """
    Each declared figure appears on the response and on every summary shown, with a status where it
    is per group. A per-group count below min_count is left out only where the stage does not list
    such groups (below_min_count_listing).
    """
    path, response = example
    view, disclosure = view_of(path), disclosure_of(path)
    found = cells(response, path)
    nodes = {node_id for node_id, _ in found}
    for figure in declared(path)[0]:
        per_group = figure["split"] == "PER_CONSENT_GROUP"
        for column in figure_columns(view, figure):
            missing = [n for n in nodes if not COUNT_FIELDS & found.get((n, column), {}).keys()]
            if per_group and not lists_below(path):
                missing = [n for n in missing if disclosure.exact((n, column)) >= MIN_COUNT]
            assert missing == [], (figure, column)
            if per_group:
                assert all("count_status" in found[(n, column)] for n in nodes if (n, column) in found)


def test_per_group_counts_below_min_count_follow_the_stage_listing(example):
    """BELOW_MIN_COUNT entries appear in per-group figures exactly where the stage lists them."""
    path, response = example
    if profile_of(path) not in gen.PER_GROUP:
        return
    below = [cell for cell, entry in cells(response, path).items() if entry.get("count_status") == "BELOW_MIN_COUNT"
             and not isinstance(cell[1], frozenset) and cell[1] != gen.TOTAL]
    assert bool(below) == lists_below(path), path.name


def test_studies_without_a_per_group_figure_are_listed_at_or_above_min_count(example):
    """
    In each scope the profile lists, studies at or above min_count are listed; the rest are only
    counted. Where a stage does not list groups below min_count, per-group studies below it are
    left off the root list and counted too.
    """
    path, response = example
    view, disclosure = view_of(path), disclosure_of(path)
    figures, lists = declared(path)
    listed = {s["research_study"] for s in response["studies"] if s.get("count_status") == "LISTED"}
    suppressed = 0
    if not lists_below(path):
        shown = {s["research_study"] for s in response["studies"]}
        suppressed = len(set(view.studies) - shown)
        assert all(disclosure.exact((gen.ROOT, s)) < MIN_COUNT for s in set(view.studies) - shown)
    for scope in lists:
        assert not any(f["scope"] == scope and f["split"] == "PER_CONSENT_GROUP" for f in figures), scope
        groups = scopes(view)[scope]
        assert listed & groups == {s for s in groups if disclosure.exact((gen.ROOT, s)) >= MIN_COUNT}, scope
        suppressed += len(groups - listed)
    assert response.get("suppressed_study_count", 0) == suppressed
