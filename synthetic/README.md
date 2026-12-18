# Synthetic corpus

Six synthetic studies, standing in for ARIC, MESA, FHS, JHS, CHS and WHI, for
teams building against the portal without touching participant data. Each has
300 participants and is valid BDCHM, with the concepts, visits and volumes of
the study it stands for.

The corpus is built from public sources alone: each study's transformation
specs, the summary statistics dbGaP publishes for every variable, and BDCHM.
No participant-level data and nothing from the enclave goes into it. Every
coded value — CURIEs, enum members, units — is taken from RTI's
`priority_variables_transform` specs or from BDCHM itself, so the corpus
resolves against the same vocabulary as real harmonized data.

## Building the corpus

[linkml-data-synth](https://github.com/tis-lab/linkml-data-synth) draws the
records. `corpus-public.yaml` names the six studies and what describes each:

```bash
./fetch-bdchm.sh
uv run linkml-data-synth emit --config corpus-public.yaml --out output/
```

Each study is written as `output/SYNTHETIC.<study>/harmonized/`, one
`SYNTHETIC.<Class>.jsonl` and `.tsv` per BDCHM class, the layout a release
gives harmonized data. `provenance.json` beside them says what each class was
drawn from.

`universe/<study>.yaml` lists what a study can carry, with the units, methods
and statuses its transformation specs give each concept. dbGaP publishes
summary statistics for every variable of every study. Given those,
`universe.py` also writes how common each concept is, at which visits, the
range of its numbers and the share of each mapped value, and describes each
study's demographics and which measurements are recorded together. It gives each
participant an `age_at_index`, the age at the earliest visit most of them
attended, which no spec maps and real harmonized data does not yet carry:

```bash
./fetch-dbgap.sh phs000280 v8 path/to/trans_specs/ARIC/ARIC-v8 dbgap/phs000280
python universe.py path/to/trans_specs/ARIC/ARIC-v8 --summaries dbgap/phs000280 \
    --out universe/aric.yaml --records records/aric.yaml
```

`records/<study>.yaml` holds the records the specs state outright about no
participant: the study's own ResearchStudy record. They are written as they
are, so a synthetic study names the real study it stands for; the `SYNTHETIC.`
prefix on every file and the `SYNTH-` prefix on every identifier mark the data
as synthetic. Build both files from the specs dm-bip mapped the study with, and
regenerate them when those change.

Only what a spec reads straight from one variable is described this way.
Anything else is drawn from BDCHM itself, and slots are drawn independently
within a record, so a diagnosis does not shift the measurements it explains.

To check a study, validate it against BDCHM:

```bash
uv run linkml-data-synth validate --schema bdchm-harmonized.yaml \
    --mapped-dir output/SYNTHETIC.ARIC/harmonized --prefix SYNTHETIC.
```

## A closer likeness, from profiles

For the project team only. Inside the enclave, `linkml-data-synth profile`
reads a study's harmonized output and writes an aggregate-only description of
it: which concepts each class carries, how many participants have them, how
often each slot is filled and how its values are distributed, with small cells
suppressed. `corpus.yaml` draws the same six studies to match one profile each,
so a synthetic study has the gaps and granularity of its real counterpart:

```bash
uv run linkml-data-synth emit --config corpus.yaml --out output/
```

Profiles are read from `profiles/`, which is not committed: a profile is
reviewed and released from the enclave first, and neither a profile nor a
corpus drawn from one is published.

A profile leaves out every concept that 20 or fewer participants have, so
nothing in it speaks about a handful of people. Those concepts are still
emitted: every concept in the study's universe file that the profile does not
describe is given to `rare_floor` participants, using the pooled description of
all such concepts in the class. Because the list comes from the public specs
and not from the data, a concept appearing this way may be held by a few real
participants or by none, and the corpus is the same either way. Each study's
`provenance.json` names the concepts emitted this way.

A class named in `corpus.yaml` that neither a profile nor a universe file
covers is drawn from BDCHM itself.

To check a study, profile the synthetic output and compare that with the
profile it was drawn from:

```bash
uv run linkml-data-synth profile --mapped-dir output/SYNTHETIC.ARIC/harmonized \
    --study ARIC --prefix SYNTHETIC. --output synth_aric_profile.json
uv run linkml-data-synth compare profiles/aric_profile.json synth_aric_profile.json \
    --config corpus.yaml --study ARIC
```

What a profile does not record cannot be reproduced. Slots are drawn
independently within a record, and a participant's status for a condition can
differ between visits.

## The designed cohorts (deprecated)

`generate.py` built the first corpus, and the rest of this document describes
it: two hand-built fictional cohorts written as raw dbGaP-style tables and
transformed by dm-bip. It is deprecated in favour of the six studies above,
which carry far more of BDCHM. It still runs, and it has relationships they
lack: incident diagnoses that change later measurements, and individuals shared
between studies.

## Why it goes through dm-bip

The generator emits **dbGaP-style raw tables**, not harmonized output, and those
are transformed by dm-bip against BDCHM. Emitting BDCHM directly would be a
second implementation of the transformation, free to drift from the real one in
ways nobody would notice until a portal built on it met real data.

```
generate.py  ->  data/raw/*/SYNTHETIC.*.txt.gz  ->  dm-bip map-data  ->  harmonized BDCHM
specs.py     ->  specs/*/*.yaml                 ->  ^
```

The raw tables follow the dbGaP naming convention exactly apart from a
`SYNTHETIC.` prefix. Without it a file lifted out of its directory is
indistinguishable from a controlled-access export, and a file is identified by
its name rather than by the citation line in its header.

## Running it

```bash
python generate.py          # raw tables, per study
python specs.py             # BDCHM-targeted transformation specs
python validate.py          # distributions and invariants
```

After the pipeline has run:

```bash
python schema.py --study study_one   # JSONL -> Parquet, typed from BDCHM
```

The pipeline emits YAML and JSONL side by side — YAML is what makes the
published corpus readable, JSONL is the machine-facing form with the same
nesting. `schema.py` reads BDCHM for leaf types and the transformation specs for
which slots nest, because the model alone does not decide that: BDCHM gives
`associated_participant` a range of `Participant`, but the spec materialises it
as a uuid5 string while `value_quantity` is nested inline.

It also reports where the model and the data disagree on cardinality. That is
not hypothetical — BDCHM declares `identity` and `Condition.associated_evidence`
multivalued, and every transformation spec, RTI's included, emits a scalar for
both.

The `associated_evidence` case has a sharp edge worth knowing about: in
linkml-map a `value:` derivation emits a scalar, while `populated_from` with
`value_mappings` honours the multivalued declaration and emits a list. Using
both for one slot leaves it carrying two shapes, and `schema.py` types a column
from the first record it sees — so it would get the rest wrong. The specs here
branch with `case()` instead, which stays scalar and matches what RTI emits.

Then, from a dm-bip checkout:

```bash
SYNTH=/path/to/synthetic
make pipeline CONFIG=$SYNTH/pipeline/example_study_one.mk \
              SYNTH_DIR=$SYNTH SYNTH_OUTPUT_DIR=$SYNTH/output/study_one
```

BDCHM is fetched rather than vendored, pinned to a release so an upstream change
is a deliberate bump here rather than a silent change in what the pipeline
produces:

```bash
./fetch-bdchm.sh
```

It fetches two versions: v1.3.0, which this pipeline transforms to, and v1.6.0,
which real harmonized output uses and the profile-driven corpus is checked
against.

## What is and isn't committed

The generator is committed. The corpus is not: it is 14MB of YAML, deterministic
given `SEED`, and would produce a 14MB diff every time the seed or the model
changed. Built corpora are distributed as release assets — 3MB compressed, with
a stable URL and a version, which is what a consuming team needs anyway.

`sample/` **is** committed — 40KB of hand-selected records covering every
structural feature the corpus claims. It exists so a reviewer, or a team
deciding whether this is the reference data they want, can see the output shape
without running the pipeline. Regenerate it with `python sample.py` after a run.

## The cohorts

|  | Example Study One | Example Study Two |
|---|---|---|
| Participants | 500 | 500 |
| Visits | 3 | 5 |
| Sex skew | slightly male | slightly female |
| Race | 50/30/10/10 white, black, Asian, American Indian | 60/20/10/10 white, black, Middle Eastern, Native Hawaiian |
| BMI | continuous | categorical |

Both carry the same five conditions — heart failure, family history of stroke,
hypertension, Type 2 diabetes, and myocardial infarction — and the same
measurements, including fasting glucose and HbA1c.

5% of Study Two's participants are the same individuals as in Study One. They
share a `dbGaP_Subject_ID`, so harmonization resolves them to one `Person` with
two `Participant` records — the same way real cross-study participation appears.

One visit per participant is `TELEHEALTH`; the rest are `STUDY_SITE_VISIT`.
Deceased participants stop attending, so nobody is measured after they die.

## Time

Conditions carry `age_at_condition_start`, `age_at_condition_end` where they
resolved, and the `associated_visit` that recorded them. Measurements carry
`age_at_observation` and their own `associated_visit` — including the systolic
and diastolic observations nested inside a blood pressure set, which are
queryable on their own and should not need a join back through the set to be
placed in time.

The reason to populate those slots is that a quarter of diagnoses are **incident**:
made between two visits rather than before enrolment. A condition only makes
the measurements it explains abnormal from its diagnosis onwards, and stops
once it resolves, so the same participant's results fall into two distinct
distributions:

```
glucose at or above 126 mg/dL, participants diagnosed with T2D mid-study
  before the diagnosis   10.3%     (the corpus-wide rate)
  after  the diagnosis   52.2%     (the diabetic rate)
```

A corpus where every diagnosis predates every visit answers "measurements after
diagnosis" with the whole cohort, and the temporal slots are decoration.
`validate.py` checks the separation rather than merely checking the slots are
non-null.

Family history is the exception: `age_at_condition_start` is defined as the
*participant's* age, which means nothing for a condition a parent had, so
family-history records carry the recording visit and no ages.

## Concepts and source terminology

Hypertension and Type 2 diabetes are coded from the BDC cohort-readiness
code-set reference — 13 hypertension subtypes and 11 for T2D, against the
single `HP:0000822` and no diabetes at all that the corpus started with. A
participant screened and found negative is coded to the hierarchy root, since a
questionnaire asks about hypertension in general; a subtype is recorded once
there is a diagnosis.

SNOMED CT and ICD-10-CM appear **only in the raw dbGaP-style tables**. BDCHM has
no slot for source terminology anywhere — `condition_concept` is single-valued
over `ConditionConceptEnum`, which is MONDO ∪ HPO — so mapping source codes into
harmonized output would mean inventing a place to put them. Leaving them in the
raw layer is also what real data looks like, and it means the transformation
exercises the code-mapping path rather than assuming it away.

That matters most for T2D, where the reference gives `MONDO:0005148` for nearly
every row and puts the complication-level detail in ICD-10-CM. The granularity
this corpus offers for diabetes complications lives in the source codes.

Two reference rows are deliberately not used, and one class of cell is not
guessed at:

- **Pregnancy-related hypertension** — both cohorts enrol at 45-78.
- **T2D with ophthalmic complications** — its ICD-10-CM cell is the bare
  wildcard `E11.3*` and its MONDO is the shared root, so it would be
  indistinguishable from every other T2D record.
- Cells naming a hierarchy rather than a term (`"44054006 hierarchy + renal
  complication descendants"`) or a wildcard rather than a code become `None`
  rather than a guess. A subtype with no concrete source code emits none, which
  is a shape real data has too.

## Known shapes that surprise people

**`cause_of_death` is present for living participants**, multivalued, with a null
cause:

```yaml
cause_of_death:
- cause: null
  order: null
  id: 73e3cc59-...
vital_status: OMOP:4230556
```

Test `vital_status`, not the presence of `cause_of_death`.

This is not an artifact of the synthetic corpus — it is how the real
transformation behaves. RTI's MESA spec derives `cause_of_death` the same way,
with `cause` set to `None` for the living and no mechanism to suppress the
object, because `ClassDerivation` in linkml-map has no conditional emission
(see linkml/linkml-map#187). Real harmonized BDC data therefore carries the same
shape, and the corpus reproduces it deliberately. A portal built against a
tidied-up version would break on real data.

## Structural features exercised

Beyond the clinical values, the corpus is meant to exercise the shapes a portal
has to render:

- `MeasurementObservationSet` with nested systolic and diastolic observations
- `Quantity.operator` for results censored below an assay's detection limit
- `Assay` with `lower_limit_of_detection` / `upper_limit_of_detection` (HDL)
- `associated_assay` referencing a CBC instance (WBC)
- `qualifier` marking a value as an average (BUN)
- `Condition.relationship_to_participant` for family history
- `associated_evidence` distinguishing an ECG-backed infarction from self-report
- `age_at_condition_start` / `_end` and `associated_visit` on conditions
- `age_at_observation` on every measurement, nested ones included
- `exposure_status` distinguishing absent from present drug exposures
- Continuous and categorical presentations of the same concept across cohorts

Coverage against BDCHM's full slot inventory — the percentage of slots appearing
at least once — is intended as the acceptance number for broadening the corpus
beyond this first pass. **That measurement is not built yet.** This pass covers
the brief only.
