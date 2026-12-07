# Public summary table to `TotalsSummaryResponse`

Public stages read the fixed public table through the `api_public` pool. This maps one row of
`hm.public_summary` onto a [`TotalsSummaryResponse`](summary-profiles.yaml).

Source: [hm_index.sql](https://github.com/tis-lab/bdc-dp-middleware/blob/dev/schema/db/hm_index.sql)
and the [database README](https://github.com/tis-lab/bdc-dp-middleware/blob/dev/schema/db/README.md).

The threshold, noise, suppression and overlap check are applied when the table is built, as
[`policy/disclosure-policy.yaml`](../policy/disclosure-policy.yaml) decides (`counting`, and the
`api_public` pool in [`schema/policy.yaml`](policy.yaml)). The mapping copies released values; it
never recomputes, sums or suppresses them.

| Database value | Response field | Rule |
| --- | --- | --- |
| `release` | `release` | Only an active release is served. |
| `total_count` | `participant_count` | Copied only when `total_status` is `REPORTED`; otherwise left out. |
| `total_status` | `count_status` | Copied as is: `REPORTED`, `BELOW_MIN_COUNT` or `WITHHELD`. |
| — | `count_mode` | `OBFUSCATED`, as the profile requires, whatever the status. |
| `listed_studies[]` | `studies[].research_study` | One entry per ID, with `count_status: LISTED` and no `participant_count`. |
| `catalog.study.title`, when available | `studies[].name` | Optional. |
| `suppressed_study_count` | `suppressed_study_count` | Copied as released, even when the total is withheld. |
| `filter_terms[]` | `filter`, `terms` | Resolved to stable summary IDs and term metadata; a CURIE is not a summary ID. |
| — | `min_count` | The `counting.min_count` of the policy version the table was built under. |

- The table has no facet columns, so `summary` is `{}`.
- `research_studies` is left out: `catalog.study` does not supply every required BDCHM
  `ResearchStudy` property, and the IDs in `studies` stand on their own.
- A field with no value is left out, never written as `null`. Responses are validated against
  `generate_summary_profiles.json_schema("TotalsSummaryResponse")`, which rejects nulls.
- No row means the summary is unavailable. That is not zero and not `BELOW_MIN_COUNT`.
