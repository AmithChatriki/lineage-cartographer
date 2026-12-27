import pytest
from conftest import manifest, model, table, test

from cartographer.flags import Rule, find_flags, marts
from cartographer.manifest import read
from cartographer.project import trace_project

PEOPLE = table("people", ["id", "email", "first_name", "birth_date", "address_type"])
ORDERS = table("orders", ["id", "person_id", "amount", "placed_at"])
UNIQUE_PEOPLE = test("seed.shop.people", "unique", "id")
BOTH = {"nodes": ["seed.shop.people", "seed.shop.orders"]}


def flags(rule: Rule, *nodes: dict) -> list:
    raw = manifest(*nodes)
    project = read(raw)
    return [flag for flag in find_flags(project, trace_project(project)) if flag.rule is rule]


def personal(select: str, people: dict = PEOPLE, **extra) -> dict[str, str]:
    mart = model("mart", f'select {select} from "db"."raw"."people"', depends_on=BOTH, **extra)
    return {flag.column: flag.message for flag in flags(Rule.PERSONAL, people, ORDERS, mart)}


# Personal data


@pytest.mark.parametrize("select", [
    "email", "lower(trim(email)) as contact", "first_name || ' ' || id as label", "*",
    "case when id > 1 then email end as contact", "max(email) as contact", "scramble(email) as contact",
])
def test_personal_data_is_followed_whatever_it_is_called(select):
    assert personal(select)


def test_a_hash_is_said_to_be_a_hash():
    assert personal("md5(email) as person_key") == {
        "person_key": "person_key holds a hash of an email address, from people.email",
    }


@pytest.mark.parametrize("select", [
    "count(distinct email) as people", "address_type", "email is not null as reachable",
    "date_diff('year', birth_date, current_date) as age", "case when email like '%.com' then 1 else 0 end as is_com",
])
def test_what_no_longer_shows_the_value_is_not_flagged(select):
    assert personal(select) == {}


def test_personal_data_that_stops_before_a_mart_is_not_flagged():
    staging = model("stg", 'select id, email from "db"."raw"."people"', depends_on=BOTH)
    mart = model("mart", 'select id from "db"."main"."stg"', depends_on={"nodes": ["model.shop.stg"]})
    assert flags(Rule.PERSONAL, PEOPLE, ORDERS, staging, mart) == []


def test_the_projects_own_marks_win_over_names():
    def marked(**columns: bool) -> dict:
        extra = {name: {"meta": {"pii": value}} for name, value in columns.items()}
        return {**PEOPLE, "columns": {**PEOPLE["columns"], **extra}}

    assert personal("address_type", marked(address_type=True))
    assert personal("email", marked(email=False)) == {}


# Tests


def test_a_mart_needs_a_uniqueness_test_and_other_models_need_any():
    staging = model("stg", 'select id from "db"."raw"."people"', depends_on=BOTH)
    mart = model("mart", 'select id from "db"."main"."stg"', depends_on={"nodes": ["model.shop.stg"]})
    not_null = [test(f"model.shop.{name}", "not_null", "id") for name in ("stg", "mart")]

    found = flags(Rule.UNTESTED, PEOPLE, ORDERS, staging, mart, *not_null)
    assert [flag.model for flag in found] == ["model.shop.mart"]
    combination = test("model.shop.mart", "unique_combination_of_columns", "id", "day")
    assert flags(Rule.UNTESTED, PEOPLE, ORDERS, staging, mart, *not_null, combination) == []
    assert len(flags(Rule.UNTESTED, PEOPLE, ORDERS, staging, mart)) == 2


def test_marts_come_from_the_paths_given_then_the_folder_then_what_nobody_reads():
    a = model("a", "select 1 as one", original_file_path="models/marts/a.sql")
    b = model("b", "select 1 as one", original_file_path="models/final/b.sql")
    project = read(manifest(a, b))
    assert marts(project, ("models/final/*",)) == {"model.shop.b"}
    assert marts(project) == {"model.shop.a"}
    assert marts(read(manifest({**a, "original_file_path": "models/a.sql"}, b))) == {"model.shop.a", "model.shop.b"}


# Joins that can multiply rows


def joins(sql: str, *tests: dict) -> list:
    text = sql.replace("{people}", '"db"."raw"."people"').replace("{orders}", '"db"."raw"."orders"')
    return flags(Rule.FAN_OUT, PEOPLE, ORDERS, model("m", text, depends_on=BOTH), *tests)


ONE_PER_PERSON = {
    "a test": "{people}",
    "a group by": "(select id, max(email) as email from {people} group by id)",
    "a distinct": "(select distinct id from {people})",
    "a distinct with a constant": "(select distinct id, 1 as known from {people})",
    "a first-row filter": "(select * from {people} qualify row_number() over (partition by id order by email) = 1)",
    "a numbered row": "(select * from (select *, row_number() over (partition by id order by email) as n "
                      "from {people}) where n = 1)",
}


@pytest.mark.parametrize("why", ONE_PER_PERSON)
def test_a_side_with_one_row_per_match_is_not_flagged(why):
    tests = [UNIQUE_PEOPLE] if why == "a test" else []
    assert joins(f"select o.* from {{orders}} as o left join {ONE_PER_PERSON[why]} as p on o.person_id = p.id", *tests) == []


def test_a_side_that_nothing_shows_to_be_unique_is_flagged_at_its_line():
    found = joins("select o.*\nfrom {orders} as o\nleft join {people} as p on o.person_id = p.id")
    assert [(flag.line, flag.message) for flag in found] == [
        (3, "may multiply rows: nothing shows that people has one row for each id"),
    ]


@pytest.mark.parametrize("sql", [
    # Part of the key is missing from the join.
    "select p.* from {people} as p join (select person_id, placed_at from {orders} group by 1, 2) as o on o.person_id = p.id",
    # A range matches as many rows as fall in it.
    "select p.* from {people} as p join {orders} as o on o.placed_at > p.birth_date",
    # A tie gives two rows the same rank.
    "select p.* from {people} as p join (select *, rank() over (partition by person_id order by placed_at) as n "
    "from {orders}) as o on o.person_id = p.id and o.n = 1",
    # The sum counts a repeated row twice.
    "select p.id, sum(o.amount) from {people} as p join {orders} as o on o.person_id = p.id group by 1",
])
def test_joins_that_can_multiply_rows_are_flagged(sql):
    assert len(joins(sql, UNIQUE_PEOPLE)) == 1


@pytest.mark.parametrize("sql", [
    "select distinct p.id from {people} as p join {orders} as o on o.person_id = p.id",
    "select p.id, max(o.placed_at) from {people} as p join {orders} as o on o.person_id = p.id group by 1",
    "select p.id from {people} as p semi join {orders} as o on o.person_id = p.id",
    "select p.id from {people} as p cross join (select max(amount) as top from {orders}) as o",
])
def test_repeats_that_cannot_reach_the_result_are_not_flagged(sql):
    assert joins(sql, UNIQUE_PEOPLE) == []


def test_a_key_passes_through_a_query_until_a_join_breaks_it():
    ctes = "with p as (select id as person, email from {people}), po as (select p.person from p join {orders} as o on o.person_id = p.person) "
    assert joins(ctes + "select o.id from {orders} as o join p on o.person_id = p.person", UNIQUE_PEOPLE)[0].line == 1
    assert len(joins(ctes + "select o.id from {orders} as o join p on o.person_id = p.person", UNIQUE_PEOPLE)) == 1
    assert len(joins(ctes + "select o.id from {orders} as o join po on o.person_id = po.person", UNIQUE_PEOPLE)) == 2


def test_a_uniqueness_test_with_a_filter_proves_nothing():
    partial = test("seed.shop.people", "unique", "id", config={"where": "id > 10"})
    assert joins("select o.* from {orders} as o join {people} as p on o.person_id = p.id", partial)
