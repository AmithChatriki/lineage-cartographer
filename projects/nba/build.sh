#!/usr/bin/env bash
# Rebuilds manifest.json.gz and warehouse_columns.csv from nba-monte-carlo's public source.
# Needs git, dbt-core 1.12.8, dbt-duckdb 1.12.0, pandas and numpy on the path.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
work=${1:-$here/../../build/nba}
nba_commit=181dc0b83657217508c292eea8cc990af108d9fe
dbt_utils_tag=1.1.1

if [ -e "$work" ]; then
    echo "$work already exists. Remove it, or pass another folder." >&2
    exit 1
fi
mkdir -p "$work"
work=$(cd "$work" && pwd)

git init -q "$work/nba"
git -C "$work/nba" fetch -q --depth 1 https://github.com/matsonj/nba-monte-carlo "$nba_commit"
git -C "$work/nba" checkout -q FETCH_HEAD
git -c advice.detachedHead=false clone -q --depth 1 -b "$dbt_utils_tag" \
    https://github.com/dbt-labs/dbt-utils "$work/dbt-utils"
printf 'packages:\n  - local: %s\n' "$work/dbt-utils" > "$work/nba/transform/packages.yml"
rm "$work/nba/transform/package-lock.yml"

# The project downloads this season's games from two public APIs. Only their
# columns matter here, so each file gets one made-up game instead.
nba_games=$work/nba/dlt/data/nba/nba_data/games
nfl_games=$work/nba/dlt/data/nfl/nfl_data/games
mkdir -p "$nba_games" "$nfl_games" "$work/nba/data/data_catalog"
cat > "$nba_games/games.csv" <<'CSV'
date,home_team_abbreviation,away_team_abbreviation,home_points,away_points
2026-10-21,OKC,HOU,125,124
CSV
cat > "$nfl_games/games.csv" <<'CSV'
event_id,date,week,season_type,completed,neutral_site,home_team,away_team,winner,winner_pts,loser,loser_pts
1,2026-09-10,1,2,true,0,Philadelphia Eagles,Dallas Cowboys,Philadelphia Eagles,24,Dallas Cowboys,20
CSV

export DBT_SEND_ANONYMOUS_USAGE_STATS=false
cd "$work/nba/transform"
export DBT_PROFILES_DIR=$PWD
# Ten simulated seasons instead of ten thousand: the columns are the same.
vars='{scenarios: 10}'
dbt deps
dbt run --vars "$vars"
dbt compile --vars "$vars" --quiet

python "$here/../export.py" ../docs/manifest.json ../data/data_catalog/mdsbox.duckdb "$here"
