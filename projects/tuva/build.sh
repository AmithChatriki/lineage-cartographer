#!/usr/bin/env bash
# Rebuilds manifest.json.gz and warehouse_columns.csv from Tuva's public source.
# Needs git, dbt-core 1.12.8 and dbt-duckdb 1.12.0 on the path. Takes about a minute.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
work=${1:-$here/../../build/tuva}
tuva_commit=369a52d10294cd3cbb3b9041baf089fb6121f0fe
dbt_utils_tag=1.4.2

if [ -e "$work" ]; then
    echo "$work already exists. Remove it, or pass another folder." >&2
    exit 1
fi
mkdir -p "$work"
work=$(cd "$work" && pwd)

git init -q "$work/tuva"
git -C "$work/tuva" fetch -q --depth 1 https://github.com/tuva-health/tuva "$tuva_commit"
git -C "$work/tuva" checkout -q FETCH_HEAD
git -c advice.detachedHead=false clone -q --depth 1 -b "$dbt_utils_tag" \
    https://github.com/dbt-labs/dbt-utils "$work/dbt-utils"

# Tuva's test project also installs eight sibling packages. Lineage here covers
# Tuva Core alone, so only Core and its one dependency are kept.
printf 'packages:\n  - local: %s\n' "$work/dbt-utils" > "$work/tuva/packages.yml"
printf 'packages:\n  - local: ../\n' > "$work/tuva/integration_tests/packages.yml"
cp "$here/skip_seed_rows.sql" "$work/tuva/integration_tests/macros/"

export DBT_SEND_ANONYMOUS_USAGE_STATS=false
export TUVA_DUCKDB_PATH=$work/tuva.duckdb
cd "$work/tuva/integration_tests"
# Tuva stamps every row with the run time. A fixed one keeps the compiled SQL
# the same from build to build.
export DBT_PROFILES_DIR=$PWD/profiles/duckdb
vars='{tuva_last_run: "2026-12-23 00:00:00"}'
dbt deps
dbt seed --threads 1 --vars "$vars"
# Two of Tuva's macros read the columns of tables that already exist, so the
# models are built before they are compiled.
dbt run --threads 4 --vars "$vars"
dbt compile --threads 4 --vars "$vars" --quiet

python "$here/../export.py" target/manifest.json "$TUVA_DUCKDB_PATH" "$here"
