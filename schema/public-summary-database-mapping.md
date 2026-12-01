# Public PostgreSQL summaries in the class-first contract

## Decision requested

Approve completion of the existing **draft** `PublicSummaryResponse` profile for
published PostgreSQL responses. This does not promote the profile to production,
authorize disclosure, or change the canonical `SummaryResponse`.

Current main branch already has `summary-disclosure.yaml` and generated
`summary-profiles.yaml`. They support overall `participant_count`,
`count_mode: OBFUSCATED`, and `studies` entries with `count_status: LISTED` and no
participant count. We will reuse these fields rather than introduce parallel
`total_count`, `total_status`, or `listed_studies` API fields.

The missing piece is the status of the overall count and each public facet/value.
Without it, an omitted count is ambiguous. Add required `count_status` to public
response and facet classes, restricted to REPORTED, BELOW_MIN_COUNT, WITHHELD.
REPORTED requires a nonnegative participant_count. The other statuses prohibit
that field; serialize absence, not null or zero. LISTED remains a study-only status.
The existing count_mode requirement remains OBFUSCATED, even for withheld totals;
it describes the public release method, not evidence that a count was returned.

## Changes and justification

| File/change | Reason |
| --- | --- |
| `generate_summary_profiles.py`: public status enum and conditional rules | Public root, all six facets, and recursive values need an unambiguous publication state. |
| `summary-profiles.yaml`: regenerated public classes | Keep generated output reproducible; signed-in and approved profiles retain their current contracts. |
| `validate_public_summary.py` | Supplement generated JSON Schema with a non-null integer check for REPORTED counts; middleware adapters must enforce the same invariant. |
| Tests and three public examples | Demonstrate reported and suppressed responses and reject accidentally released withheld counts. |
| This mapping and rollout document | Separate a response-format approval from database publication, middleware, and policy work. |

No change to `summary.yaml`, required study contribution counts, BDCHM, terms,
request filters, or database grants is proposed. Existing canonical examples
remain valid. Existing **draft public-profile** producers must add count_status
at root and on every supplied public facet/value; this is a deliberate tightening.

## Database-to-response mapping

Source: [hm_index.sql](https://github.com/tis-lab/bdc-dp-middleware/blob/191-disclosure-policy-sync/schema/db/hm_index.sql),
with [database README](https://github.com/tis-lab/bdc-dp-middleware/blob/191-disclosure-policy-sync/schema/db/README.md).
Read `hm.public_summary` using api_public; do not query participant tables.

| Database value | PublicSummaryResponse field | Rule |
| --- | --- | --- |
| release | release | Serve only an active release. |
| total_count | participant_count | Copy the published value only for REPORTED. Do not recompute or sum study counts. |
| total_status | count_status | Preserve the three status values exactly. |
| Published obfuscation contract | count_mode | OBFUSCATED; not a database column and not permission to skip the release process. |
| listed_studies[] | studies[].research_study | One LISTED entry per released ID, with no participant_count. |
| catalog.study.title, when available | studies[].name | Optional; no invented metadata. |
| suppressed_study_count | suppressed_study_count | Copy the released number; not a participant count. |
| filter_terms[] | filter / terms | Adapter must resolve the approved stable summary IDs and term metadata. CURIEs are not automatically summary IDs. |
| Release publication threshold | min_count | Required existing field; match the builder's threshold, not an independent runtime suppression rule. |

PublicStudyEntry already provides the lightweight listing needed here. Do not fill
`research_studies` with incomplete ResearchStudy objects: catalog.study does not
supply every required BDCHM ResearchStudy property. Omit that dictionary unless
complete authoritative metadata exists. IDs in the lightweight entries remain
usable without embedding full ResearchStudy records.

Withheld counts must not erase or fabricate the independently published study
listing or suppressed-study count. Copy those columns as released, even when a
total is withheld. An absent database row means unavailable, not zero and not
BELOW_MIN_COUNT; middleware must handle that separately.