"""Structural disclosure guarantees for the draft access profiles."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from linkml.generators.jsonschemagen import JsonSchemaGenerator

from schema.validate_public_summary import validate_public_summary

SCHEMA_DIR = Path(__file__).resolve().parent.parent
PUBLIC = {
    'release': 'synthetic', 'min_count': 11, 'count_mode': 'OBFUSCATED',
    'count_status': 'REPORTED', 'participant_count': 1200, 'suppressed_study_count': 2,
    'studies': [{'research_study': 'palette:study_one', 'name': 'Example Study One', 'count_status': 'LISTED'}],
    'summary': {'conditions': [{
        'id': 'palette:condition/t2d', 'condition_concept': 'MONDO:0005148',
        'participant_count': 300, 'count_mode': 'OBFUSCATED', 'count_status': 'REPORTED',
    }]},
}
FACETS = {
    'conditions': {'condition_concept': 'MONDO:0005148'},
    'demographics': {'summarized_slot': 'sex'},
    'participants': {'summarized_slot': 'age_at_index'},
    'procedures': {'procedure_concept': 'palette:procedure'},
    'drug_exposures': {'drug_concept': 'palette:drug', 'exposure_status': 'PRESENT'},
    'measurements': {'observation_type': 'FAST_GLUC_BLD'},
}


@pytest.fixture(scope='module')
def validators():
    return {name: Draft202012Validator(json.loads(JsonSchemaGenerator(
        str(SCHEMA_DIR / 'summary-profiles.yaml'), top_class=name, not_closed=False,
    ).serialize())) for name in ['PublicSummaryResponse', 'SignedInBreakdownResponse', 'ApprovedSummaryResponse']}


def test_public_validates(validators):
    assert list(validators['PublicSummaryResponse'].iter_errors(PUBLIC)) == []


@pytest.mark.parametrize('missing', ['root-mode', 'facet-mode', 'study-status'])
def test_required_disclosure_metadata(validators, missing):
    data = copy.deepcopy(PUBLIC)
    if missing == 'root-mode':
        del data['count_mode']
    elif missing == 'facet-mode':
        del data['summary']['conditions'][0]['count_mode']
    else:
        del data['studies'][0]['count_status']
    assert not validators['PublicSummaryResponse'].is_valid(data)


@pytest.mark.parametrize('slot', FACETS)
@pytest.mark.parametrize('violation', ['exact', 'missing', 'record-count', 'contribution', 'nested-exact'])
def test_every_public_facet_restricts_disclosure(validators, slot, violation):
    data = copy.deepcopy(PUBLIC)
    node = dict(id='palette:facet', count_mode='OBFUSCATED', count_status='WITHHELD', **FACETS[slot])
    data['summary'] = {slot: [node]}
    assert validators['PublicSummaryResponse'].is_valid(data)
    if violation == 'exact':
        node['count_mode'] = 'EXACT'
    elif violation == 'missing':
        del node['count_mode']
    elif violation == 'record-count':
        node['record_count'] = 1
    elif violation == 'contribution':
        node['studies'] = [{'research_study': 'palette:study_one', 'participant_count': 12}]
    else:
        node['values'] = [dict(id='palette:value', count_mode='EXACT', **FACETS[slot])]
    assert not validators['PublicSummaryResponse'].is_valid(data)


@pytest.mark.parametrize('violation', ['root-exact', 'study-count', 'records'])
def test_public_rejects_forbidden_fields(validators, violation):
    data = copy.deepcopy(PUBLIC)
    if violation == 'root-exact':
        data['count_mode'] = 'EXACT'
    elif violation == 'study-count':
        data['studies'][0]['participant_count'] = 40
    else:
        data['records'] = {}
    assert not validators['PublicSummaryResponse'].is_valid(data)


def breakdown():
    data = copy.deepcopy(PUBLIC)
    data.pop('count_status')
    data['summary']['conditions'][0].pop('count_status')
    entry = {'research_study': 'palette:study_one', 'count_status': 'REPORTED',
             'count_mode': 'OBFUSCATED', 'participant_count': 300, 'consent_group': 'palette:study_one/c1'}
    data['studies'] = [entry]
    data['summary']['conditions'][0]['studies'] = [copy.deepcopy(entry)]
    return data


@pytest.mark.parametrize('location', ['root-study', 'contribution'])
@pytest.mark.parametrize('change', ['missing-mode', 'missing-status', 'missing-count', 'exact', 'withheld-count'])
def test_signed_in_entry_rules(validators, location, change):
    data = breakdown()
    validator = validators['SignedInBreakdownResponse']
    assert list(validator.iter_errors(data)) == []
    entry = data['studies'][0] if location == 'root-study' else data['summary']['conditions'][0]['studies'][0]
    if change.startswith('missing-'):
        entry.pop({'missing-mode': 'count_mode', 'missing-status': 'count_status',
                   'missing-count': 'participant_count'}[change])
    elif change == 'exact':
        entry['count_mode'] = 'EXACT'
    else:
        entry['count_status'] = 'WITHHELD'
    assert not validator.is_valid(data)


def test_withheld_entry_has_no_count(validators):
    data = breakdown()
    entry = data['summary']['conditions'][0]['studies'][0]
    entry['count_status'] = 'WITHHELD'
    del entry['participant_count']
    assert validators['SignedInBreakdownResponse'].is_valid(data)


def test_approved_profile_is_structural_only(validators):
    data = breakdown()
    data['count_mode'] = 'EXACT'
    assert validators['ApprovedSummaryResponse'].is_valid(data)
    data['records'] = {}
    assert not validators['ApprovedSummaryResponse'].is_valid(data)


def test_generator_is_reproducible():
    path = SCHEMA_DIR / 'summary-profiles.yaml'
    before = path.read_text()
    subprocess.run([sys.executable, str(SCHEMA_DIR / 'generate_summary_profiles.py')], check=True)  # noqa: S603
    assert path.read_text() == before


@pytest.mark.parametrize('location', ['root', *FACETS])
@pytest.mark.parametrize('status', ['REPORTED', 'BELOW_MIN_COUNT', 'WITHHELD'])
def test_public_total_status_rules(validators, location, status):
    data = copy.deepcopy(PUBLIC)
    node = data
    if location != 'root':
        node = dict(id='palette:facet', count_mode='OBFUSCATED', **FACETS[location])
        data['summary'] = {location: [node]}
    node['count_status'] = status
    node.pop('participant_count', None)
    if status == 'REPORTED':
        node['participant_count'] = 100
    validator = validators['PublicSummaryResponse']
    assert validator.is_valid(data)
    if status == 'REPORTED':
        del node['participant_count']
    else:
        node['participant_count'] = 0
    assert not validator.is_valid(data)


@pytest.mark.parametrize('location', ['root', *FACETS])
@pytest.mark.parametrize('status', [None, 'LISTED', 'UNKNOWN'])
def test_public_totals_require_valid_status(validators, location, status):
    data = copy.deepcopy(PUBLIC)
    node = data
    if location != 'root':
        node = dict(id='palette:facet', count_mode='OBFUSCATED', **FACETS[location])
        data['summary'] = {location: [node]}
    node.pop('count_status', None)
    if status is not None:
        node['count_status'] = status
    assert not validators['PublicSummaryResponse'].is_valid(data)


def test_public_nested_value_status(validators):
    data = copy.deepcopy(PUBLIC)
    node = dict(id='palette:nested', condition_concept='MONDO:0005148',
                count_mode='OBFUSCATED', count_status='WITHHELD')
    data['summary']['conditions'][0]['values'] = [node]
    assert validators['PublicSummaryResponse'].is_valid(data)
    node['participant_count'] = 10
    assert not validators['PublicSummaryResponse'].is_valid(data)


@pytest.mark.parametrize('path', sorted((SCHEMA_DIR / 'examples' / 'public-summary').glob('*.yaml')))
def test_public_database_examples(validators, path):
    data = yaml.safe_load(path.read_text())
    assert list(validators['PublicSummaryResponse'].iter_errors(data)) == []
    validate_public_summary(data, validators['PublicSummaryResponse'])


@pytest.mark.parametrize('value', [None, -1])
def test_reported_total_rejects_null_or_negative_count(validators, value):
    data = copy.deepcopy(PUBLIC)
    data['participant_count'] = value
    with pytest.raises(ValueError):
        validate_public_summary(data, validators['PublicSummaryResponse'])


@pytest.mark.parametrize('location', ['root', *FACETS])
def test_public_null_count_rejected_at_every_level(validators, location):
    data = copy.deepcopy(PUBLIC)
    node = data
    if location != 'root':
        node = dict(id='palette:facet', count_mode='OBFUSCATED', count_status='REPORTED', **FACETS[location])
        data['summary'] = {location: [node]}
    node['participant_count'] = None
    with pytest.raises(ValueError):
        validate_public_summary(data, validators['PublicSummaryResponse'])


def test_nested_null_reported_count_rejected(validators):
    data = copy.deepcopy(PUBLIC)
    data['summary']['conditions'][0]['values'] = [{
        'id': 'palette:nested', 'condition_concept': 'MONDO:0005148',
        'count_status': 'REPORTED', 'count_mode': 'OBFUSCATED', 'participant_count': None,
    }]
    with pytest.raises(ValueError):
        validate_public_summary(data, validators['PublicSummaryResponse'])
