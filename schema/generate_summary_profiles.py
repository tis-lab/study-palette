"""
Generate the disclosure profiles from the summary schema's facet classes.

summary.yaml describes the data: exact counts, every study, nothing withheld. Everything the
disclosure policy decides lives here instead: how a released count was produced (count_mode),
why one is missing (count_status), the threshold applied (min_count), studies left off the list
(suppressed_study_count), and the figure for consent groups outside a caller's exact scope
(outside_scope). The Disclosed classes add that vocabulary to the summary classes; each profile
then narrows it to what one tier may receive.

    python schema/generate_summary_profiles.py
"""
from pathlib import Path

import yaml

OBFUSCATED = {"required": True, "equals_string": "OBFUSCATED"}
OUTSIDE_SCOPE = {"range": "ObfuscatedOutsideScope"}


def status_rule(status, postconditions):
    """Return a rule that applies postconditions when count_status is status."""
    return {"preconditions": {"slot_conditions": {"count_status": {"equals_string": status}}},
            "postconditions": {"slot_conditions": postconditions}}


NO_COUNT = {"participant_count": {"value_presence": "ABSENT"}}
REPORTED_RULE = status_rule("REPORTED", {"participant_count": {"required": True}, "count_mode": {"required": True}})
OMITTED_RULES = [status_rule(status, NO_COUNT) for status in ("LISTED", "BELOW_MIN_COUNT", "WITHHELD")]
# A study entry or contribution with no status is a plain count; with one, the status says whether it is there.
ENTRY_RULES = [
    {"preconditions": {"slot_conditions": {"count_status": {"value_presence": "ABSENT"}}},
     "postconditions": {"slot_conditions": {"participant_count": {"required": True}}}},
    REPORTED_RULE,
    *OMITTED_RULES,
]
# A released total states how it was produced.
TOTAL_RULE = {"preconditions": {"slot_conditions": {"participant_count": {"value_presence": "PRESENT"}}},
              "postconditions": {"slot_conditions": {"count_mode": {"required": True}}}}

SLOTS = {
    "min_count": {
        "description": "The disclosure policy's threshold: the smallest obfuscated count reported. Smaller counts "
                       "are left out.",
        "range": "integer",
        "required": True,
        "minimum_value": 1,
    },
    "suppressed_study_count": {
        "description": "Number of matching studies omitted from the root study list because their counts are below "
                       "min_count. This is not a participant count.",
        "range": "integer",
        "minimum_value": 0,
    },
    "count_mode": {
        "description": "How the released participant count was produced. A label alone does not implement "
                       "obfuscation.",
        "range": "CountModeEnum",
    },
    "count_status": {
        "description": "Whether a count is reported or intentionally omitted.",
        "range": "CountStatusEnum",
    },
    "outside_scope": {
        "description": "Participants in consent groups outside the caller's exact scope, counted apart from the "
                       "exact figure.",
        "range": "OutsideScopeCount",
        "inlined": True,
    },
    "consent_group_count": {
        "description": "How many consent groups the figure covers.",
        "range": "integer",
        "minimum_value": 1,
    },
}
ENUMS = {
    "CountModeEnum": {"permissible_values": {
        "EXACT": {"description": "Exact count; release requires authorization for its full scope."},
        "OBFUSCATED": {"description": "Count transformed by an approved disclosure method; the algorithm is not "
                                      "defined here."},
    }},
    "CountStatusEnum": {"permissible_values": {
        "REPORTED": {"description": "A participant count is provided."},
        "LISTED": {"description": "Study listed without a count."},
        "BELOW_MIN_COUNT": {"description": "Count omitted because it is below the reporting threshold."},
        "WITHHELD": {"description": "Count withheld by disclosure policy."},
    }},
}

# Per profile: what each facet summary, and the response itself, may carry. Totals and Breakdown are
# for tiers with no exact scope. Exact Totals gives exact counts within scope and only one obfuscated
# figure outside it, matching what Totals gives at the same stage; Exact Breakdown, at stage 5 only,
# adds obfuscated per-study counts outside scope, matching Breakdown.
FACETS = {
    "Totals": {
        "record_count": {"value_presence": "ABSENT"},
        "count_mode": OBFUSCATED,
        "studies": {"maximum_cardinality": 0},
    },
    "Breakdown": {
        "record_count": {"value_presence": "ABSENT"},
        "count_mode": OBFUSCATED,
        "studies": {"range": "ObfuscatedContribution"},
    },
    "ExactTotals": {
        "count_mode": {"equals_string": "EXACT"},
        "studies": {"range": "ExactContribution"},
        "outside_scope": OUTSIDE_SCOPE,
    },
}
RESPONSES = {
    "Totals": {"studies": {"range": "ListedStudyEntry"}, "count_mode": OBFUSCATED},
    "Breakdown": {"studies": {"range": "ObfuscatedStudyEntry"}, "count_mode": OBFUSCATED},
    "ExactTotals": {
        "studies": {"range": "ExactStudyEntry"},
        "count_mode": {"equals_string": "EXACT"},
        "outside_scope": OUTSIDE_SCOPE,
    },
}


def figure(scope, split, mode):
    """One kind of figure a profile releases, and the slot it is released in."""
    if split == "PER_CONSENT_GROUP":
        slot = "studies"
    else:
        slot = "outside_scope" if scope == "OUTSIDE_EXACT_SCOPE" else "participant_count"
    return {"scope": scope, "split": split, "count_mode": mode, "slot": slot}


# What each profile releases: the figures the service computes, for the response and for every
# summary, and nothing else. The service plans its queries from this, and fills in the response
# under the policy; the profile class then checks the result. Rules the policy applies to every
# profile are derived, not declared: min_count and noise for every OBFUSCATED figure and neither for
# EXACT ones; and the remainder rule within each OBFUSCATED figure set (values within their summary,
# each facet within the cohort, and per-group figures within the combined figure of the same scope).
RELEASES = {
    "Totals": {
        "figures": [figure("ALL", "COMBINED", "OBFUSCATED")],
        "lists_studies": ["ALL"],
    },
    "Breakdown": {
        "figures": [figure("ALL", "COMBINED", "OBFUSCATED"), figure("ALL", "PER_CONSENT_GROUP", "OBFUSCATED")],
        "lists_studies": [],
    },
    "ExactTotals": {
        "figures": [figure("INSIDE_EXACT_SCOPE", "COMBINED", "EXACT"),
                    figure("INSIDE_EXACT_SCOPE", "PER_CONSENT_GROUP", "EXACT"),
                    figure("OUTSIDE_EXACT_SCOPE", "COMBINED", "OBFUSCATED")],
        "lists_studies": ["OUTSIDE_EXACT_SCOPE"],
    },
    "ExactBreakdown": {
        "figures": [figure("INSIDE_EXACT_SCOPE", "PER_CONSENT_GROUP", "EXACT"),
                    figure("OUTSIDE_EXACT_SCOPE", "PER_CONSENT_GROUP", "OBFUSCATED")],
        "lists_studies": [],
    },
}
RELEASE_ENUMS = {
    "ReleaseScopeEnum": {
        "description": "Which consent groups a released figure covers.",
        "permissible_values": {
            "ALL": {"description": "Every consent group counted, for a tier with no exact scope."},
            "INSIDE_EXACT_SCOPE": {"description": "The groups the caller is entitled to and eligible for exact "
                                                  "counts in. The service verifies scope first."},
            "OUTSIDE_EXACT_SCOPE": {"description": "Every other group. Left out entirely for a relaxed query "
                                                   "(relaxed_queries_outside_scope: EXCLUDED)."},
        },
    },
    "ReleaseSplitEnum": {
        "description": "Whether a figure is one count across its scope or one per consent group.",
        "permissible_values": {
            "COMBINED": {"description": "One figure: the distinct participants across every group in scope, "
                                        "counted once, never a sum of per-group figures."},
            "PER_CONSENT_GROUP": {"description": "One figure per group in scope, each with a count_status; every "
                                                 "group is listed, including those whose count is not reported."},
        },
    },
}
LISTING = ("Studies in each scope named in lists_studies have no per-group figure: those whose own count is at "
           "or above min_count are listed with count_status LISTED, and the rest are counted in "
           "suppressed_study_count.")


def release_annotations(profile):
    """Return the release declaration as annotations on a profile's response class."""
    return {"releases": {"value": RELEASES[profile]["figures"]},
            "lists_studies": {"value": RELEASES[profile]["lists_studies"]}}


DESCRIPTIONS = {
    "ExactTotals": (
        "For stages 2 to 4. Exact counts within the caller's exact scope, per study and in total; outside it, "
        "studies are listed without counts and only one obfuscated figure is given, as Totals gives. The service "
        "must verify scope before releasing any exact count."
    ),
}


def disclosed(classes, facets):
    """Add the disclosure vocabulary to the summary classes; every profile builds on these."""
    classes["OutsideScopeCount"] = {
        "description": ("The figure for consent groups outside the caller's exact scope, beside an exact figure for "
                        "the groups inside it. It is computed and suppressed on its own and never combined with the "
                        "exact figure, so a response with exact counts can still say something about the other "
                        "groups without adding the two together."),
        "slots": ["participant_count", "count_mode", "count_status", "consent_group_count"],
        "slot_usage": {"count_status": {"required": True}},
        "rules": [REPORTED_RULE, *OMITTED_RULES[1:]],
    }
    for name, base, what in (("DisclosedStudySummary", "StudySummary", "A study entry"),
                             ("DisclosedContribution", "StudyContribution", "A study contribution")):
        classes[name] = {
            "is_a": base,
            "description": (f"{what} as released: count_status says whether its count is reported, and "
                            "count_mode how a reported count was produced. An omitted count is not zero."),
            "slots": ["count_mode", "count_status"],
            "slot_usage": {"participant_count": {"required": False}},
            "rules": ENTRY_RULES,
        }
    ranges = {}
    for slot, base in facets.items():
        name = "Disclosed" + base
        classes[name] = {
            "is_a": base,
            "description": (f"A {base} as released. A total states its count_mode; a summary left out was "
                            "suppressed, which is not zero."),
            "slots": ["count_mode", "outside_scope"],
            "slot_usage": {"values": {"range": name}, "studies": {"range": "DisclosedContribution"}},
            "rules": [TOTAL_RULE],
        }
        ranges[slot] = {"range": name}
    classes["DisclosedSummaryFacets"] = {"is_a": "SummaryFacets", "slot_usage": ranges}
    classes["DisclosedSummaryResponse"] = {
        "is_a": "SummaryResponse",
        "description": ("A SummaryResponse shaped under the disclosure policy. Where a released participant_count "
                        "is present on the response or a facet, clients use it; they never sum counts whose "
                        "count_mode is OBFUSCATED. Omitted or suppressed contributions are not zero. Every profile "
                        "extends this class."),
        "slots": ["min_count", "suppressed_study_count", "count_mode", "outside_scope"],
        "slot_usage": {"studies": {"range": "DisclosedStudySummary"},
                       "summary": {"range": "DisclosedSummaryFacets"}},
        "rules": [TOTAL_RULE],
    }


def main():
    """Write deterministic LinkML profiles for policy review."""
    directory = Path(__file__).resolve().parent
    extension = yaml.safe_load((directory / "summary.yaml").read_text())
    schema = {
        "id": "https://w3id.org/tis-lab/study-palette/summary-profiles",
        "name": "study_palette_summary_profiles",
        "description": ("Draft disclosure profiles. summary.yaml describes the data with exact counts; these add "
                        "how each count is released and restrict it to what one tier may see. Each response "
                        "profile declares, in its releases annotation, the figures the service computes for the "
                        "response and every summary: their scope (ReleaseScopeEnum), split (ReleaseSplitEnum), "
                        "count_mode and slot. " + LISTING + " Authorization, noise and complementary suppression "
                        "require service enforcement."),
        "license": "MIT",
        "prefixes": extension["prefixes"],
        "default_prefix": "palette",
        "imports": ["summary"],
        "slots": SLOTS,
        "enums": {**ENUMS, **RELEASE_ENUMS},
        "classes": {},
    }
    classes = schema["classes"]
    facets = {slot: extension["slots"][slot]["range"] for slot in extension["classes"]["SummaryFacets"]["slots"]}
    disclosed(classes, facets)
    classes["ListedStudyEntry"] = {
        "is_a": "DisclosedStudySummary",
        "slot_usage": {
            "participant_count": {"value_presence": "ABSENT"},
            "count_status": {"required": True, "equals_string": "LISTED"},
        },
    }
    for name, base in (("ObfuscatedStudyEntry", "DisclosedStudySummary"),
                       ("ObfuscatedContribution", "DisclosedContribution")):
        classes[name] = {"is_a": base, "slot_usage": {
            "count_mode": OBFUSCATED,
            "count_status": {"required": True},
        }}
    classes["ExactStudyEntry"] = {
        "is_a": "DisclosedStudySummary",
        "description": "Exact within scope; a study outside scope is listed without a count.",
        "slot_usage": {
            "count_mode": {"equals_string": "EXACT"},
            "count_status": {"required": True, "equals_string_in": ["REPORTED", "LISTED"]},
        },
    }
    classes["ExactContribution"] = {
        "is_a": "DisclosedContribution",
        "description": "A contribution from a consent group within scope; groups outside it contribute none.",
        "slot_usage": {
            "count_mode": {"required": True, "equals_string": "EXACT"},
            "count_status": {"required": True, "equals_string": "REPORTED"},
        },
    }
    classes["ObfuscatedOutsideScope"] = {
        "is_a": "OutsideScopeCount",
        "slot_usage": {"count_mode": OBFUSCATED},
    }
    for profile, facet_usage in FACETS.items():
        ranges = {}
        for slot, base in facets.items():
            name = profile + base
            classes[name] = {"is_a": "Disclosed" + base, "slot_usage": {"values": {"range": name}, **facet_usage}}
            ranges[slot] = {"range": name}
        classes[profile + "SummaryFacets"] = {"is_a": "DisclosedSummaryFacets", "slot_usage": ranges}
        response = {"is_a": "DisclosedSummaryResponse"}
        if profile in DESCRIPTIONS:
            response["description"] = DESCRIPTIONS[profile]
        response["slot_usage"] = {
            **RESPONSES[profile],
            "summary": {"range": profile + "SummaryFacets"},
            "records": {"value_presence": "ABSENT"},
        }
        response["annotations"] = release_annotations(profile)
        classes[profile + "SummaryResponse"] = response
    classes["ExactBreakdownSummaryResponse"] = {
        "is_a": "DisclosedSummaryResponse",
        "description": ("For stage 5, on a materialized cohort. Exact counts within the caller's exact scope and "
                        "obfuscated per-study counts outside it, as Breakdown gives. Structural contract only: the "
                        "service must verify scope before releasing any exact count."),
        "slot_usage": {"records": {"value_presence": "ABSENT"}, "outside_scope": OUTSIDE_SCOPE},
        "annotations": release_annotations("ExactBreakdown"),
    }
    header = "# Generated by schema/generate_summary_profiles.py.\n"
    (directory / "summary-profiles.yaml").write_text(header + yaml.safe_dump(schema, sort_keys=False, width=110))


if __name__ == "__main__":
    main()
