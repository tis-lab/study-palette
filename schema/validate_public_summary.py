"""
Validate published public summaries without performing disclosure calculations.

The extra count check covers a generator gap: a conditional required rule can
leave an optional integer nullable in the generated JSON Schema.
"""

import argparse
import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from linkml.generators.jsonschemagen import JsonSchemaGenerator

SCHEMA = Path(__file__).with_name("summary-profiles.yaml")


def public_summary_validator():
    """Build the structural validator for the public response profile."""
    schema = json.loads(JsonSchemaGenerator(
        str(SCHEMA), top_class="PublicSummaryResponse", not_closed=False,
    ).serialize())
    return Draft202012Validator(schema)


def check_public_count(node):
    """Reject null reported counts on a root, facet, or recursive value."""
    if node.get("count_status") == "REPORTED":
        count = node.get("participant_count")
        if type(count) is not int or count < 0:
            raise ValueError("REPORTED requires a nonnegative integer participant_count, not null.")
    for value in (node.get("values") or []):
        check_public_count(value)


def validate_public_summary(document, validator=None):
    """Validate one response; return it unchanged or raise ValueError."""
    check = validator if validator is not None else public_summary_validator()
    errors = list(check.iter_errors(document))
    if errors:
        raise ValueError("; ".join(error.message for error in errors))
    check_public_count(document)
    for nodes in document["summary"].values():
        if nodes is not None:
            for node in nodes:
                check_public_count(node)
    return document


def main():
    """Validate YAML or JSON examples using the draft public contract."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    validator = public_summary_validator()
    for path in args.files:
        try:
            validate_public_summary(yaml.safe_load(path.read_text()), validator)
        except (ValueError, yaml.YAMLError) as error:
            parser.exit(1, f"FAIL {path}: {error}\n")
        print(f"PASS {path}")


if __name__ == "__main__":
    main()
