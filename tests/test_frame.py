"""The lines that are looked up to go with a cited one."""

import pytest

from cartographer.frame import frame, with_short_gaps

SQL = """with latest as (
    select team, winner
    from results
    where done
),
rated as (
    select
        g.id,
        case
            when l.winner = 'x' then 1
            else 2
        end as side
    from games as g
    left join latest as l on l.team = g.team
    left join parks as p on p.id = g.park_id
)
select id, side
from rated"""


@pytest.mark.parametrize("cited, added", [
    ((4,), {1, 3}),
    # The step, its table, the join that `l` names, and the name the expression ends up with.
    ((10,), {6, 12, 13, 14}),
    ((8,), {6, 13}),
    ((17,), {18}),
    ((), set()),
])
def test_a_line_gets_its_step_its_tables_and_its_column(cited, added):
    assert frame(SQL, "duckdb", cited) - set(cited) == added


def test_a_short_gap_is_filled_and_a_long_one_is_not():
    assert with_short_gaps("a\n\nb\nc\nd\ne", {1, 6}) == {1, 3, 4, 5, 6}
    assert with_short_gaps("a\nb\nc\nd\ne\nf", {1, 6}) == {1, 6}
