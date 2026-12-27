from cartographer.edges import Status

ORDERS, PEOPLE, LOOSE = 'from "db"."raw"."orders"', '"db"."raw"."people"', '"db"."raw"."loose"'


def test_a_case_separates_what_comes_out_from_what_decides(trace):
    m = trace(f"select case status when 'paid' then amount else 0 end as paid {ORDERS}")
    assert m["paid"] == {"value orders.amount", "condition orders.status"}


def test_a_condition_stays_a_condition_through_later_queries(trace):
    m = trace(f"""
        with ranked as (
            select amount, row_number() over (partition by person_id order by placed_at) as rn {ORDERS}
        )
        select case when rn = 1 then amount end as first_amount, rn from ranked
    """)
    conditions = {"condition orders.person_id", "condition orders.placed_at"}
    assert m["first_amount"] == {"value orders.amount"} | conditions
    assert m["rn"] == conditions


def test_a_named_window_steers_like_one_written_in_place(trace):
    m = trace(f"""
        select sum(amount) over w as running {ORDERS}
        window w as (partition by person_id order by placed_at)
    """)
    assert m["running"] == {"value orders.amount", "condition orders.person_id", "condition orders.placed_at"}


def test_an_aggregate_filter_and_order_steer(trace):
    m = trace(f"""
        select string_agg(status, ',' order by placed_at) filter (where amount > 0) as history {ORDERS}
    """)
    assert m["history"] == {"value orders.status", "condition orders.placed_at", "condition orders.amount"}


def test_a_percentile_returns_the_column_it_orders(trace):
    m = trace(f"select percentile_cont(0.5) within group (order by amount) as median {ORDERS}")
    assert m["median"] == {"value orders.amount"}


def test_joins_filters_and_groups_belong_to_the_model(trace):
    m = trace(f"""
        select p.name, count(*) as orders
        {ORDERS} as o join {PEOPLE} as p on o.person_id = p.id
        where o.status = 'paid' group by 1 having sum(o.amount) > 10
    """)
    assert m["orders"] == set()
    assert m.rows == {
        "row orders.person_id", "row people.id", "row orders.status", "row people.name", "row orders.amount",
    }


def test_group_by_all_groups_by_what_is_not_aggregated(trace):
    m = trace(f"select status, sum(amount) as total {ORDERS} group by all")
    assert m.rows == {"row orders.status"}


def test_grouping_sets_group_by_every_column_in_them(trace):
    m = trace(f"select status, person_id, count(*) as n {ORDERS} group by grouping sets ((status), (person_id))")
    assert m.rows == {"row orders.status", "row orders.person_id"}


def test_using_joins_both_sides(trace):
    m = trace(f"select id, amount, name {ORDERS} join {PEOPLE} using (id)")
    assert m["id"] == {"value orders.id", "value people.id"}
    assert m.rows == {"row orders.id", "row people.id"}


def test_a_star_can_leave_out_replace_and_rename(trace):
    m = trace(f"select * exclude (status, placed_at) replace (amount / 100 as amount) rename (id as order_id) {ORDERS}")
    assert m.columns == ["order_id", "person_id", "amount"]
    assert m["order_id"] == {"value orders.id"}


def test_a_star_over_one_side_of_a_join(trace):
    m = trace(f"select p.*, o.amount {ORDERS} as o join {PEOPLE} as p on o.person_id = p.id")
    assert m.columns == ["id", "name", "email", "amount"]
    assert m["id"] == {"value people.id"}


def test_a_union_matches_by_position_unless_told_by_name(trace):
    branches = f"select id as a, name as b from {PEOPLE} union all {{}} select status as b, id as a {ORDERS}"
    assert trace(branches.format(""))["a"] == {"value people.id", "value orders.status"}
    assert trace(branches.replace("union all {}", "union all by name"))["a"] == {"value people.id", "value orders.id"}


def test_an_alias_can_be_used_later_in_the_same_select(trace):
    m = trace(f"select amount * 2 as doubled, doubled + 1 as more {ORDERS}")
    assert m["more"] == {"value orders.amount"}


def test_a_column_wins_over_an_alias_of_the_same_name(trace):
    m = trace(f"select id as amount, amount + 1 as more {ORDERS}")
    assert m["more"] == {"value orders.amount"}


def test_a_correlated_subquery_reads_the_outer_row(trace):
    m = trace(f"""
        select name, (select max(amount) {ORDERS} as o where o.person_id = p.id) as biggest
        from {PEOPLE} as p where exists (select 1 {ORDERS} as x where x.id = p.id)
    """)
    assert m["biggest"] == {"value orders.amount"}
    assert m.rows == {"row orders.person_id", "row people.id", "row orders.id"}


def test_a_recursive_query_keeps_the_origin_of_its_first_branch(trace):
    m = trace(f"""
        with recursive chain as (
            select id, person_id as parent {ORDERS}
            union all
            select o.id, c.parent {ORDERS} as o join chain as c on o.person_id = c.id
        )
        select * from chain
    """)
    assert m["parent"] == {"value orders.person_id"}


def test_a_field_of_a_struct_comes_from_the_column_that_holds_it(trace):
    m = trace(f"select status.code as code, o.status.code as again {ORDERS} as o")
    assert m["code"] == m["again"] == {"value orders.status"}


def test_an_unnested_list_comes_from_its_column(trace):
    m = trace(f"select u.word {ORDERS} as o, unnest(o.status) as u(word)")
    assert m["word"] == {"value orders.status"}


def test_names_match_whatever_their_case(trace):
    m = trace('select O.AMOUNT as Total from "db"."raw"."orders" as o')
    assert m["Total"] == {"value orders.amount"}


def test_each_edge_carries_the_line_that_reads_the_table(trace):
    m = trace(f"with o as (\n  select *\n  {ORDERS}\n)\nselect\n  amount\nfrom o")
    assert [edge.line for edge in m.model.columns["amount"].edges] == [2]


def test_a_repeated_output_name_is_numbered_as_duckdb_does(trace):
    m = trace(f"select *, amount * 2 as amount from (select id, amount {ORDERS}) as o")
    assert m.columns == ["id", "amount", "amount_1"]
    m = trace(f"select * {ORDERS} as o join {PEOPLE} as p on o.person_id = p.id")
    assert m["id_1"] == {"value people.id"}


def test_a_series_of_numbers_has_no_upstream(trace):
    m = trace("select i.generate_series as n, r.k from generate_series(1, 10) as i, range(3) as r(k)")
    assert m["n"] == m["k"] == set()
    assert m.model.columns["n"].status is m.model.columns["k"].status is Status.RESOLVED


# What cannot be told is said, never dropped.


def test_a_star_over_undeclared_columns_leaves_the_model_incomplete(trace):
    m = trace(f"select *, 1 as one from {LOOSE}")
    assert m.columns == ["one"]
    assert m.model.incomplete == "a table whose columns are not declared"


def test_an_undeclared_table_is_the_likely_owner_of_a_name_no_table_lists(trace):
    m = trace(f"select city from {LOOSE} as l join {PEOPLE} as p on l.id = p.id")
    assert m["city"] == {"value loose.city"}
    assert m.model.columns["city"].status is Status.PARTIAL


def test_a_star_leads_on_to_the_only_table_an_unlisted_column_can_come_from(trace):
    m = trace(f"with a as (select *, 1 as one from {LOOSE}) select a.city from a")
    assert m["city"] == {"value loose.city"}
    assert m.model.columns["city"].status is Status.RESOLVED
    both = trace(f"with a as (select * from {LOOSE}, {LOOSE} as other) select a.city from a")
    assert both.model.columns["city"].status is Status.UNRESOLVED


def test_an_unlisted_column_can_be_asked_for_but_is_never_called_complete(trace):
    found = trace(f"select * from {LOOSE}").model.column("City")
    assert [edge.column for edge in found.edges] == ["City"]
    assert found.status is Status.PARTIAL
    assert trace(f"select id from {PEOPLE}").model.column("city").status is Status.UNRESOLVED


def test_an_alias_is_only_the_likely_meaning_when_a_table_may_have_the_name(trace):
    m = trace(f"select a.x + 1 as score, score * 2 as twice from {LOOSE} as a")
    assert m["twice"] == {"value loose.x"}
    assert m.model.columns["twice"].status is Status.PARTIAL


def test_a_declared_column_list_is_not_taken_to_be_complete(trace):
    m = trace(f"select *, nickname from {PEOPLE}")
    assert m["nickname"] == {"value people.nickname"}
    assert m.model.incomplete == "a table that may have more columns than it declares"


def test_a_name_that_two_undeclared_tables_could_have_is_unresolved(trace):
    m = trace(f"select city from {LOOSE} as a join {LOOSE} as b on a.id = b.parent")
    assert m.model.columns["city"].status is Status.UNRESOLVED


def test_part_of_an_expression_can_be_unresolved(trace):
    m = trace(f"select coalesce(name, u.city) as place from {PEOPLE} join elsewhere.towns as u on true")
    assert m["place"] == {"value people.name"}
    assert m.model.columns["place"].status is Status.PARTIAL


def test_columns_made_by_a_pivot_are_unresolved(trace):
    m = trace('select paid from (pivot "db"."raw"."orders" on status using sum(amount) group by person_id)')
    assert m.model.columns["paid"].status is Status.UNRESOLVED


def test_columns_chosen_by_a_pattern_are_not_passed_over(trace):
    m = trace(f"select columns('amount|status') {ORDERS}")
    assert m.model.incomplete == "columns that depend on the data"


def test_a_union_with_unknown_positions_is_not_trusted(trace):
    m = trace(f"select id, name from {PEOPLE} union all select * from {LOOSE}")
    assert m.model.columns["name"].status is Status.PARTIAL
