#!/usr/bin/env bash
# Fetch the pinned BDCHM schemas.
#
#   bdchm.yaml             the transformation target of the raw-table pipeline
#   bdchm-harmonized.yaml  the version real harmonized output is mapped to, which
#                          is what the profiles used by corpus.yaml describe
#
# Pinned by commit rather than by tag: git tags are mutable and can be
# retargeted, so a tag alone would let the schema change underneath us. The
# checksum then verifies the bytes, covering the case where the fetch itself
# returns something unexpected.
#
# To bump: change a line's three values together and re-run the pipeline.
set -euo pipefail

REPO="RTIInternational/NHLBI-BDC-DMC-HM"
HERE="$(cd "$(dirname "$0")" && pwd)"

fetch() {
    local dest="$1" version="$2" commit="$3" sha256="$4" tmp actual
    tmp="$(mktemp)"
    curl -fsSL "https://raw.githubusercontent.com/${REPO}/${commit}/src/bdchm/schema/bdchm.yaml" -o "$tmp"
    actual="$(sha256sum "$tmp" | cut -d' ' -f1)"
    if [ "$actual" != "$sha256" ]; then
        rm -f "$tmp"
        echo "Checksum mismatch for BDCHM ${version} (${commit})" >&2
        echo "  expected ${sha256}" >&2
        echo "  actual   ${actual}" >&2
        exit 1
    fi
    mv "$tmp" "${HERE}/${dest}"
    echo "Fetched BDCHM ${version} (${commit:0:12}) -> ${HERE}/${dest}"
}

fetch bdchm.yaml v1.3.0 \
    84222624fb550e47ce7ec3f6c4a3754d80a1cd16 \
    01af15d50ba1ce3929344a30698cf83776fc10f19902b392cc1fcf7469c10029
fetch bdchm-harmonized.yaml v1.6.0 \
    29e1e8e7f05caea811a2f88afa1417a5fcb911d0 \
    158cccfdb703f3e79594d6670591c41ec46edcbf88ef5b408a0fb1a933750a2a
