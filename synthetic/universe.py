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

    python synthetic/universe.py SPEC_DIR --out universe/aric.yaml --records records/aric.yaml

A spec can also state a whole record, every slot fixed, about no participant:
the record of the study itself. A profile counts participants, so it has
nothing on those; `--records` writes them out for `emit` to write as they are.

SPEC_DIR is one study's directory of specs, the one dm-bip maps the study
with: trans_specs/ARIC/ARIC-v8 in bdc-harmonized-variables, for example. Files
there that are not specs, such as _ids.yaml, are skipped.

    synthetic/fetch-dbgap.sh phs000280 v8 SPEC_DIR dbgap/phs000280
    python synthetic/universe.py SPEC_DIR --summaries dbgap/phs000280 --out universe/aric.yaml

dbGaP publishes summary statistics for every variable of every study: how many
values, their mean, spread and range, and a count of each code. With
`--summaries DIR`, a directory of those `var_report.xml` files, each concept
also gets what its source variables look like: how common it is, a range to
draw its numbers from, and the share of each mapped value. This is public, so
a study can be made realistic with no access to its data.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - public dbGaP reports, read only
from collections import Counter
from pathlib import Path

import yaml

# The slot that says what a record is about, in the classes that have one.
CONCEPT_SLOTS = ("observation_type", "condition_concept", "procedure_concept", "drug_concept")
SEP = "__"
# Classes with no concept that are still described, as one entry under the class's name.
UNKEYED = ("Demography",)
CURIE = re.compile(r"""["']([A-Za-z][\w.]*:[\w.\-]+)["']""")
# A slot read from one variable, as it is or scaled: {phv} * 0.001, {phv} / 100.
SCALED = re.compile(r"^\{(?:pht\d+\.)?(phv\d+)\}(?:\s*([*/])\s*([\d.]+))?$")
# The same behind a guard against a missing or coded value: None if ... else float({phv}) * 0.4536.
READ = r"float\(\{(?:pht\d+\.)?(phv\d+)\}\)(?:\s*([*/])\s*([\d.]+))?"
GUARDED = (re.compile(rf"^None if .* else {READ}$"), re.compile(rf"^{READ} if .* else None$"))
# What a spec's `unit_conversion` multiplies a value by, as (source unit, target unit).
CONVERSIONS = {("[lb_av]", "kg"): 0.45359237, ("[in_us]", "cm"): 2.54, ("mg/dL", "mg/L"): 10.0}
# What a spec appends to a subject's id to name a visit: str({phv}) + ":ARIC EXAM 1").
VISIT_KEY = re.compile(r"""\+\s*["'](:[^"']+)["']\s*\)""")
VARIABLE = re.compile(r"phv\d+")
# The rows a derivation keeps: {phv} == 0 or {phv} == 1, or str({phv}) in ['0', '1'].
FILTER_TERM = r"""\{(?:pht\d+\.)?(phv\d+)\}\s*==\s*["']?([\w.]+)["']?"""
FILTER_EQUALS = re.compile(FILTER_TERM)
FILTER_EQUALS_ALL = re.compile(rf"{FILTER_TERM}(?:\s+or\s+{FILTER_TERM})*")
FILTER_IN = re.compile(r"str\(\{(?:pht\d+\.)?(phv\d+)\}\)\s+in\s+\[(.*)\]")
FILTER_CODE = re.compile(r"""["']([^"']*)["']""")
POOLED_ID = re.compile(r"^(phv\d+)\.v\d+\.p\d+$")


def number(text):
    """Read a statistic, tolerating the marks dbGaP puts on a censored one."""
    try:
        return float(str(text).strip().lstrip("<>=")) if text is not None else None
    except ValueError:
        return None


def read_summaries(directory):
    """
    Read dbGaP variable reports into {phv: statistics}.

    Only the entry for all consent groups together is kept. Each variable gets
    its count of values, the number of subjects in its table, the mean, sd,
    minimum and maximum when it is a number, and a count of each code when it
    is coded.
    """
    found = {}
    for path in sorted(Path(directory).glob("*.xml")):
        for variable in ET.parse(path).getroot().iter("variable"):  # noqa: S314
            match = POOLED_ID.match(variable.get("id", ""))
            stat = variable.find("total/stats/stat")
            if not match or stat is None:
                continue
            sexes = variable.find("total/subject_profile/sex")
            entry = {
                "n": int(stat.get("n", 0)),
                "subjects": sum(int(s.text or 0) for s in sexes) if sexes is not None else 0,
                "codes": {e.get("code"): int(e.get("count", 0)) for e in variable.iter("enum") if e.get("code")},
            }
            if number(stat.get("mean")) is not None:
                # A bound may be censored for privacy (">89"); the number in it still bounds the draw.
                read = {k: number(stat.get(k)) for k in ("mean", "sd", "min", "max")}
                # dbGaP top-codes values (ages at 89) but takes the mean from the real ones. A bound
                # the mean lies beyond is such a code and not where the values end, so it is left out.
                if read["max"] is not None and read["mean"] > read["max"]:
                    read["max"] = None
                if read["min"] is not None and read["mean"] < read["min"]:
                    read["min"] = None
                entry.update({k: v for k, v in read.items() if v is not None})
            found[match.group(1)] = entry
    return found


def source_numbers(derivation, summaries):
    """Return (n, mean, sd, min, max) for a slot read from one numeric variable, scaled as the spec scales it."""
    if not isinstance(derivation, dict):
        return None
    factor, variable = 1.0, derivation.get("populated_from")
    if derivation.get("value_mappings"):
        return None
    if derivation.get("expr") is not None:
        text = str(derivation["expr"]).strip()
        match = SCALED.match(text) or next((m for m in (g.match(text) for g in GUARDED) if m), None)
        # A guard that looks at another variable makes the slot more than one variable scaled.
        if not match or set(VARIABLE.findall(text)) != {match.group(1)}:
            return None
        variable = match.group(1)
        if match.group(2):
            factor = float(match.group(3)) if match.group(2) == "*" else 1 / float(match.group(3))
    converted = derivation.get("unit_conversion")
    if converted:
        # The summaries are in the source unit. A conversion not known here leaves the
        # slot undescribed, which is better than describing it in the wrong unit.
        units = (str(converted.get("source_unit")), str(converted.get("target_unit")))
        if units not in CONVERSIONS:
            return None
        factor *= CONVERSIONS[units]
    stats = summaries.get(str(variable))
    if not stats or "mean" not in stats or not stats["n"]:
        return None
    return (
        stats["n"],
        stats["mean"] * factor,
        stats.get("sd", 0.0) * factor,
        stats["min"] * factor if "min" in stats else None,
        stats["max"] * factor if "max" in stats else None,
    )


def filtered_rows(derivation, summaries):
    """Count the rows a derivation keeps, when its filter picks codes of one variable: a cohort, say."""
    text = str((derivation or {}).get("filter_rows") or "").strip()
    terms = FILTER_EQUALS.findall(text) if FILTER_EQUALS_ALL.fullmatch(text) else []
    listed = FILTER_IN.fullmatch(text)
    if listed:
        terms = [(listed.group(1), code) for code in FILTER_CODE.findall(listed.group(2))]
    if not terms or len({variable for variable, _ in terms}) != 1:
        return None
    codes = (summaries.get(terms[0][0]) or {}).get("codes")
    if not codes:
        return None
    return sum(codes.get(code, 0) for code in {code for _, code in terms})


def source_shares(derivation, summaries):
    """Count the values a mapped slot ends up with, from the count of each code it is mapped from."""
    if not isinstance(derivation, dict) or not derivation.get("value_mappings"):
        return None
    stats = summaries.get(str(derivation.get("populated_from")))
    if not stats or not stats["codes"]:
        return None
    counts = Counter()
    for code, value in derivation["value_mappings"].items():
        if value is not None:
            counts[value] += stats["codes"].get(str(code), 0)
    return counts if sum(counts.values()) else None


def expression(slots, name):
    """Return the expression a slot is computed with, or an empty string."""
    derivation = (slots or {}).get(name)
    return str(derivation.get("expr") or "") if isinstance(derivation, dict) else ""


def observe(slots, summaries, seen, prefix="", visit_slot="associated_visit", outer=None):
    """
    Gather, for one class derivation, what the summaries say about each slot it reads from a variable.

    A nested object belongs to the visit and the participant of the record
    that holds it, whose slots are given as `outer`.
    """
    if not prefix:
        # Which visit the records belong to, and how many rows the table they come from has.
        visit = VISIT_KEY.search(expression(outer or slots, visit_slot))
        if visit:
            seen["visit"] = visit.group(1)
        subject = VARIABLE.search(expression(outer or slots, "associated_participant"))
        if subject and summaries.get(subject.group(0)):
            seen["rows"] = summaries[subject.group(0)]["n"]
    for name, derivation in (slots or {}).items():
        if name in CONCEPT_SLOTS or name.startswith("associated_") or name == "id":
            continue
        numbers = source_numbers(derivation, summaries)
        if numbers:
            seen.setdefault("numbers", {}).setdefault(prefix + name, []).append(numbers)
        shares = source_shares(derivation, summaries)
        if shares:
            seen.setdefault("shares", {}).setdefault(prefix + name, Counter()).update(shares)
        for _, inner in nested(derivation):
            if not any(slot in (inner.get("slot_derivations") or {}) for slot in CONCEPT_SLOTS):
                observe(inner.get("slot_derivations"), summaries, seen, f"{prefix}{name}{SEP}")


def significant(value):
    """Round to four significant figures, as a whole number when it is one."""
    value = float(f"{value:.4g}")
    return int(value) if value.is_integer() else value


def priors(blocks, participants, visit_names=None):
    """
    Combine what each of a concept's derivations saw into one description of the concept.

    A concept is usually recorded at several visits, each from its own
    variable. Their statistics are pooled by how many values each has. The
    share of participants is taken from the visit with the most values, and
    the rest are counted as further records for the same people. `visit_names`
    names the visit each derivation's records belong to, as the specs name it,
    and the concept's records are shared out between them.
    """
    described, sizes, visits = {}, [], Counter()
    numbers, shares = {}, {}
    for block in blocks:
        block_numbers = block.get("numbers", {})
        counts = [n for name, rows in block_numbers.items() if not name.startswith("age_at") for n, *_ in rows]
        counts += [sum(c.values()) for c in block.get("shares", {}).values()]
        size = max(counts) if counts else block.get("rows")
        if size:
            sizes.append(size)
            name = (visit_names or {}).get(block.get("visit"))
            if name:
                visits[name] += size
        for name, rows in block_numbers.items():
            numbers.setdefault(name, []).extend(rows)
        for name, counted in block.get("shares", {}).items():
            shares.setdefault(name, Counter()).update(counted)
    if sizes and participants:
        described["participant_fraction"] = significant(min(1.0, max(sizes) / participants))
        described["records_per_participant"] = significant(sum(sizes) / max(sizes))
    if visits:
        total = sum(visits.values())
        described["visits"] = {name: significant(count / total) for name, count in visits.most_common()}
    for name, rows in numbers.items():
        total = sum(n for n, *_ in rows)
        mean = sum(n * m for n, m, *_ in rows) / total
        spread = sum(n * (sd**2 + m**2) for n, m, sd, *_ in rows) / total - mean**2
        described[name] = {"mean": significant(mean), "sd": significant(max(spread, 0) ** 0.5)}
        # A bound any of the variables does not give is not known for the concept.
        lows, highs = [low for *_, low, _ in rows], [high for *_, high in rows]
        if None not in lows:
            described[name]["min"] = significant(min(lows))
        if None not in highs:
            described[name]["max"] = significant(max(highs))
    for name, counted in shares.items():
        total = sum(counted.values())
        described[name] = {"shares": {value: significant(count / total) for value, count in counted.most_common()}}
    return described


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


def walk(class_name, derivation, universe, uncounted, summaries=None, observed=None, outer=None, together=None):
    """
    Record the concepts one class derivation maps, and descend into the classes nested in it.

    For a nested derivation, `outer` is the slots of the record that holds it
    and `together` the concepts nested alongside it.
    """
    slots = (derivation or {}).get("slot_derivations") or {}
    # A visit is told apart by its name, as the specs give it.
    is_visit = class_name == "Visit" and "name" in slots
    concept_slot = "name" if is_visit else next((slot for slot in CONCEPT_SLOTS if slot in slots), None)
    if concept_slot or class_name in UNKEYED:
        # A class with no concept is described once, under its own name.
        concepts = concepts_of(slots[concept_slot]) if concept_slot else [class_name]
        if not concepts:
            uncounted.add(class_name)
        fixed = fixed_values(slots)
        fixed.pop(concept_slot, None)
        seen_here = {}
        if summaries and len(concepts) == 1:
            observe(slots, summaries, seen_here, visit_slot="id" if is_visit else "associated_visit", outer=outer)
            kept = filtered_rows(derivation, summaries) if outer is None else None
            if kept is not None and "rows" in seen_here:
                seen_here["rows"] = min(seen_here["rows"], kept)
        for concept in concepts:
            known = universe.setdefault(class_name, {}).setdefault(concept, {})
            if together and len(together) > 1:
                known.setdefault("together", together)
            for name, values in fixed.items():
                seen = known.setdefault(name, [])
                seen.extend(value for value in values if value not in seen)
            if seen_here:
                observed.setdefault(class_name, {}).setdefault(concept, []).append(seen_here)
    for name, slot in slots.items():
        held = [
            inner for _, inner in nested(slot) if any(s in (inner.get("slot_derivations") or {}) for s in CONCEPT_SLOTS)
        ]
        beside = []
        for inner in held:
            inner_slots = inner["slot_derivations"]
            beside += concepts_of(inner_slots[next(s for s in CONCEPT_SLOTS if s in inner_slots)])
        for inner in held:
            walk(f"{class_name}.{name}", inner, universe, uncounted, summaries, observed, slots, sorted(set(beside)))


def whole(derivation):
    """Return the record a class derivation states outright, or None when any of it comes from the data."""
    if not isinstance(derivation, dict) or derivation.get("populated_from"):
        return None
    record = {}
    for name, slot in (derivation.get("slot_derivations") or {}).items():
        inner = [whole(body) for _, body in nested(slot)]
        value = constant(slot) if not inner else inner[0] if len(inner) == 1 else inner
        if value is None or None in inner:
            return None
        record[name] = value
    return record or None


def read_specs(spec_dir, summaries=None):
    """
    Read every spec in a directory.

    Returns the concepts each class can carry with the values fixed for each,
    the classes that had a concept slot no concept could be read from, the
    records the specs state outright, by class, and, when dbGaP summaries are
    given, what they say about each concept.
    """
    universe, uncounted, records, observed = {}, set(), {}, {}
    for path in sorted(Path(spec_dir).glob("*.y*ml")):
        blocks = yaml.safe_load(path.read_text())
        for block in blocks if isinstance(blocks, list) else []:
            for class_name, derivation in (block.get("class_derivations") or {}).items():
                walk(class_name, derivation, universe, uncounted, summaries, observed)
                record = whole(derivation)
                if record and record not in records.setdefault(class_name, []):
                    records[class_name].append(record)
    participants = max((entry["subjects"] for entry in (summaries or {}).values()), default=0)
    visit_names = {
        block["visit"]: name
        for name, blocks in observed.get("Visit", {}).items()
        for block in blocks
        if "visit" in block
    }
    described = {
        class_name: {
            concept: priors(blocks, participants, None if class_name == "Visit" else visit_names)
            for concept, blocks in concepts.items()
        }
        for class_name, concepts in observed.items()
    }
    # A visit read from several tables is still one visit: its id is the subject and the name.
    for visit in described.get("Visit", {}).values():
        visit.pop("records_per_participant", None)
    # No spec maps the age a participant enrolled at, so it is taken from the earliest
    # visit most of them attended; where no visit has most of them, from the earliest.
    aged = {name: visit for name, visit in described.get("Visit", {}).items() if "age_at_visit_start" in visit}
    aged = {name: v for name, v in aged.items() if v.get("participant_fraction", 0) >= 0.5} or aged
    if aged:
        first = min(aged, key=lambda name: aged[name]["age_at_visit_start"].get("mean", float("inf")))
        universe["Participant"] = {"Participant": {}}
        described["Participant"] = {
            "Participant": {"index_timepoint": first, "age_at_index": dict(aged[first]["age_at_visit_start"])}
        }
    records = {name: rows for name, rows in records.items() if rows}
    return universe, uncounted, records, described


def tidy(universe, described=None):
    """
    Sort for a stable file, and write a slot with one fixed value as that value.

    What the summaries say about a slot replaces the bare list of values it can hold.
    """
    described = described or {}
    return {
        class_name: {
            concept: {
                **{
                    name: values[0] if len(values) == 1 and name != "together" else values
                    for name, values in sorted(fixed.items())
                },
                **described.get(class_name, {}).get(concept, {}),
            }
            for concept, fixed in sorted(concepts.items())
        }
        for class_name, concepts in sorted(universe.items())
    }


def main(argv=None):
    """Write one study's universe file."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("spec_dir", type=Path, help="directory of one study's transformation specs")
    parser.add_argument("--out", type=Path, required=True, help="universe file to write (YAML)")
    parser.add_argument("--records", type=Path, help="file to write the records the specs state outright (YAML)")
    parser.add_argument("--summaries", type=Path, help="directory of the study's dbGaP var_report.xml files")
    args = parser.parse_args(argv)

    summaries = read_summaries(args.summaries) if args.summaries else None
    universe, uncounted, records, described = read_specs(args.spec_dir, summaries)
    if not universe:
        print(f"no concepts found in {args.spec_dir}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    header = f"# Generated by synthetic/universe.py from {args.spec_dir.name}. Do not edit.\n"
    args.out.write_text(header + yaml.safe_dump(tidy(universe, described), sort_keys=False, width=100))
    if args.records:
        args.records.parent.mkdir(parents=True, exist_ok=True)
        args.records.write_text(header + yaml.safe_dump(records, sort_keys=False, width=100, allow_unicode=True))
    for class_name, concepts in sorted(universe.items()):
        known = sum(bool(described.get(class_name, {}).get(concept)) for concept in concepts)
        note = f"  {known:4} described by dbGaP summaries" if summaries else ""
        print(f"  {class_name:44} {len(concepts):4} concepts{note}")
    for class_name, rows in sorted(records.items()):
        print(f"  {class_name:44} {len(rows):4} records stated outright")
    for class_name in sorted(uncounted):
        print(f"  note — {class_name}: a spec computes its concept in a way that could not be read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
