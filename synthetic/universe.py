"""
List what each study can carry, from its transformation specifications.

A study profile leaves out every concept too few participants have, so that
nothing in it speaks about a handful of people. To keep those concepts in the
synthetic corpus, `linkml-data-synth emit` takes the list of concepts from
here instead: the study's transformation specs say which concepts it maps,
and they are public. A concept emitted from this list may be held by a few
real participants or by none, so its presence says nothing about them.

For each concept the specs also say what some slots can hold (a fixed unit or
method, the statuses a code is mapped to), and those are carried along so the
records drawn for a rare concept look like the study's own.

    python synthetic/universe.py SPEC_DIR --out synthetic/universe/aric.yaml

SPEC_DIR is one study's directory of specs, the one dm-bip maps the study
with: trans_specs/ARIC/ARIC-v8 in bdc-harmonized-variables, for example. Files
there that are not specs, such as _ids.yaml, are skipped.
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

# The slot that says what a record is about, in the classes that have one.
CONCEPT_SLOTS = ("observation_type", "condition_concept", "procedure_concept", "drug_concept")
SEP = "__"
CURIE = re.compile(r"""["']([A-Za-z][\w.]*:[\w.\-]+)["']""")


def constant(derivation):
    """Return the value a slot is fixed to, or None when it is computed from the data."""
    if isinstance(derivation, dict) and derivation.get("value") is not None:
        return derivation["value"]
    return None


def possible(derivation):
    """
    List the values a slot can end up with, as far as the spec says.

    A fixed value, or the outcomes of a value mapping: a mapped slot can only
    hold what its codes are mapped to, whichever participant it is.
    """
    value = constant(derivation)
    if value is not None:
        return [value]
    mappings = derivation.get("value_mappings") if isinstance(derivation, dict) else None
    return list(dict.fromkeys(v for v in (mappings or {}).values() if v is not None))


def concepts_of(derivation):
    """
    List the concepts a concept slot can take.

    Usually one fixed value. When the slot is computed, the concepts are the
    ones a value mapping can produce, or the CURIEs quoted in its expression,
    which is what a case() chooses between.
    """
    value = constant(derivation)
    if value is not None:
        return [str(value)]
    if not isinstance(derivation, dict):
        return []
    mapped = {str(v) for v in (derivation.get("value_mappings") or {}).values() if v is not None}
    quoted = set(CURIE.findall(str(derivation.get("expr") or "")))
    return sorted(mapped | quoted)


def nested(derivation):
    """Yield the (class name, class derivation) pairs nested under a slot."""
    inner = derivation.get("class_derivations") if isinstance(derivation, dict) else None
    blocks = inner if isinstance(inner, list) else [inner] if isinstance(inner, dict) else []
    for block in blocks:
        yield from block.items()


def fixed_values(slots, prefix=""):
    """Collect the values each slot of a derivation can hold, nested ones as parent__child."""
    found = {}
    for name, derivation in (slots or {}).items():
        if name in CONCEPT_SLOTS:
            continue
        values = possible(derivation)
        if values:
            found[prefix + name] = values
        for _, inner in nested(derivation):
            if not any(slot in (inner.get("slot_derivations") or {}) for slot in CONCEPT_SLOTS):
                found.update(fixed_values(inner.get("slot_derivations"), f"{prefix}{name}{SEP}"))
    return found


def walk(class_name, derivation, universe, uncounted):
    """Record the concepts one class derivation maps, and descend into the classes nested in it."""
    slots = (derivation or {}).get("slot_derivations") or {}
    concept_slot = next((slot for slot in CONCEPT_SLOTS if slot in slots), None)
    if concept_slot:
        concepts = concepts_of(slots[concept_slot])
        if not concepts:
            uncounted.add(class_name)
        fixed = fixed_values(slots)
        for concept in concepts:
            known = universe.setdefault(class_name, {}).setdefault(concept, {})
            for name, values in fixed.items():
                seen = known.setdefault(name, [])
                seen.extend(value for value in values if value not in seen)
    for name, slot in slots.items():
        for _, inner in nested(slot):
            if any(s in (inner.get("slot_derivations") or {}) for s in CONCEPT_SLOTS):
                walk(f"{class_name}.{name}", inner, universe, uncounted)


def read_specs(spec_dir):
    """
    Read every spec in a directory.

    Returns the concepts each class can carry with the values fixed for each,
    and the classes that had a concept slot no concept could be read from.
    """
    universe, uncounted = {}, set()
    for path in sorted(Path(spec_dir).glob("*.y*ml")):
        blocks = yaml.safe_load(path.read_text())
        for block in blocks if isinstance(blocks, list) else []:
            for class_name, derivation in (block.get("class_derivations") or {}).items():
                walk(class_name, derivation, universe, uncounted)
    return universe, uncounted


def tidy(universe):
    """Sort for a stable file, and write a slot with one fixed value as that value."""
    return {
        class_name: {
            concept: {name: values[0] if len(values) == 1 else values for name, values in sorted(fixed.items())}
            for concept, fixed in sorted(concepts.items())
        }
        for class_name, concepts in sorted(universe.items())
    }


def main(argv=None):
    """Write one study's universe file."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("spec_dir", type=Path, help="directory of one study's transformation specs")
    parser.add_argument("--out", type=Path, required=True, help="universe file to write (YAML)")
    args = parser.parse_args(argv)

    universe, uncounted = read_specs(args.spec_dir)
    if not universe:
        print(f"no concepts found in {args.spec_dir}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    header = f"# Generated by synthetic/universe.py from {args.spec_dir.name}. Do not edit.\n"
    args.out.write_text(header + yaml.safe_dump(tidy(universe), sort_keys=False, width=100))
    for class_name, concepts in sorted(universe.items()):
        print(f"  {class_name:44} {len(concepts):4} concepts")
    for class_name in sorted(uncounted):
        print(f"  note — {class_name}: a spec computes its concept in a way that could not be read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
