#!/usr/bin/env bash
# Fetch the public dbGaP variable reports for the tables one study's specs read.
#   fetch-dbgap.sh <phs> <version, e.g. v8> <spec dir> <out dir>
set -euo pipefail
phs=$1 version=$2 specs=$3 out=$4
root="https://ftp.ncbi.nlm.nih.gov/dbgap/studies/$phs"
release=$(curl -s "$root/" | grep -o "href=\"$phs\.$version\.p[0-9]*/\"" | head -1 | sed 's/href="//;s/\/"//')
[ -n "$release" ] || { echo "$phs $version: no release found"; exit 1; }
base="$root/$release/pheno_variable_summaries"
mkdir -p "$out"
curl -s "$base/" | grep -o 'href="[^"]*var_report.xml"' | sed 's/href="//;s/"//' > "$out/.list"
fetched=0 missing=0
for table in $(grep -rhoE "pht[0-9]+" "$specs" | sort -u); do
  file=$(grep "\.$table\." "$out/.list" | head -1 || true)
  if [ -z "$file" ]; then missing=$((missing + 1)); continue; fi
  [ -s "$out/$table.xml" ] || curl -s -o "$out/$table.xml" "$base/$file"
  fetched=$((fetched + 1))
done
echo "$release: $fetched tables fetched, $missing not published"
