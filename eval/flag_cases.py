"""The 120 edits that the risk flags are measured on.

Each case changes a copy of Tuva's manifest in one small way. A planted case
should raise a flag that was not there before, on the model named. A
look-alike resembles one and should raise nothing new. Odd-numbered cases are
for development and even-numbered ones are held out.
"""

import copy
from dataclasses import dataclass

from cartographer.flags import Rule

PATIENT = '"tuva"."normalized_layer"."normalized__patient"'
ELIGIBILITY = '"tuva"."normalized_layer"."normalized__eligibility"'
RAW_PATIENT = '"tuva"."synthetic_data"."patient"'
CORE = '"tuva"."core"'


@dataclass(frozen=True)
class Change:
    """Replaces a piece of a model's compiled SQL that occurs once."""

    model: str
    find: str
    replace: str

    def apply(self, nodes: dict) -> None:
        node = named(nodes, self.model)
        assert node["compiled_code"].count(self.find) == 1, (self.model, self.find)
        node["compiled_code"] = node["compiled_code"].replace(self.find, self.replace)
        depend(node, nodes, self.replace)


@dataclass(frozen=True)
class Add:
    """Adds a column to a model's last `select`, and a join at its end."""

    model: str
    column: str = ""
    join: str = ""

    def apply(self, nodes: dict) -> None:
        node = named(nodes, self.model)
        head, last_from, tail = node["compiled_code"].rstrip().rpartition("\nfrom ")
        column = f"\n    , {self.column}" if self.column else ""
        node["compiled_code"] = f"{head}{column}{last_from}{tail}\n{self.join}"
        depend(node, nodes, self.column + self.join)


@dataclass(frozen=True)
class Rewrite:
    """Replaces the whole of a model's compiled SQL."""

    model: str
    sql: str

    def apply(self, nodes: dict) -> None:
        node = named(nodes, self.model)
        node["compiled_code"] = self.sql
        depend(node, nodes, self.sql)


@dataclass(frozen=True)
class Untest:
    """Removes a table's tests, except those of the kinds to keep."""

    table: str
    keep: tuple[str, ...] = ()

    def apply(self, nodes: dict) -> None:
        id = named(nodes, self.table)["unique_id"]
        for test in [n for n in nodes.values() if n["resource_type"] == "test"]:
            kind = (test.get("test_metadata") or {}).get("name")
            if kind in self.keep:
                continue
            if test.get("attached_node") == id:
                del nodes[test["unique_id"]]
            elif not test.get("attached_node"):
                test["depends_on"]["nodes"] = [parent for parent in test["depends_on"]["nodes"] if parent != id]


@dataclass(frozen=True)
class Mark:
    """Says in the project, on a column, whether it is personal."""

    table: str
    column: str
    personal: bool

    def apply(self, nodes: dict) -> None:
        column = named(nodes, self.table)["columns"].setdefault(self.column, {})
        column["meta"] = {**(column.get("meta") or {}), "pii": self.personal}


@dataclass(frozen=True)
class Case:
    id: str
    rule: Rule
    planted: bool
    what: str
    edits: tuple
    # Where a planted case should be flagged.
    model: str = ""
    column: str | None = None

    @property
    def held_out(self) -> bool:
        return int(self.id[1:]) % 2 == 0


def named(nodes: dict, name: str) -> dict:
    return next(n for n in nodes.values() if n["name"] == name and n["resource_type"] in ("model", "seed"))


def depend(node: dict, nodes: dict, sql: str) -> None:
    """Records the tables that new SQL reads, as dbt would."""
    for other in nodes.values():
        if other.get("relation_name") and other["relation_name"] in sql and other is not node:
            node["depends_on"]["nodes"].append(other["unique_id"])


def edited(raw: dict, case: Case) -> dict:
    changed = {**raw, "nodes": copy.deepcopy(raw["nodes"])}
    for edit in case.edits:
        edit.apply(changed["nodes"])
    return changed


def who(alias: str, table: str = PATIENT) -> str:
    """A join to a table of people."""
    return f"left join {table} as pat on pat.person_id = {alias}.person_id and pat.data_source = {alias}.data_source"


def lookup(column: str, owner: str, table: str = PATIENT) -> str:
    """One value of a person's, read in a subquery."""
    return f"(select max(p.{column}) from {table} as p where p.person_id = {owner}.person_id)"


OTHERS = "person_id, patient_id, data_source, ingest_datetime, tuva_last_run, x_tuva_test_extension"

# What each case does, its edits, and the model and column where a flag should appear.
PERSONAL_PLANTED = [
    ("adds an email", [Add("core__appointment", "pat.email", who("appts"))], "core__appointment", "email"),
    ("adds a phone number", [Add("core__immunization", "pat.phone", who("immune"))], "core__immunization", "phone"),
    ("adds an email through a subquery", [Add("core__encounter", f"{lookup('email', 'enc')} as email")],
     "core__encounter", "email"),
    ("adds a date of birth", [Add("core__member_month", "pat.birth_date", who("mm", ELIGIBILITY))],
     "core__member_month", "birth_date"),
    ("renames a national identifier", [Add("core__lab_result", "pat.social_security_number as subject_ref", who("labs"))],
     "core__lab_result", "subject_ref"),
    ("renames a surname", [Add("core__eligibility", "last_name as holder")], "core__eligibility", "holder"),
    ("renames an email in one branch of a union",
     [Change("core__person_id_crosswalk", ", cast(patient_id as TEXT) as patient_id", ", cast(email as TEXT) as patient_id")],
     "core__person_id_crosswalk", "patient_id"),
    ("renames an address two models upstream",
     [Add("normalized__observation", f"(select max(p.address) from {RAW_PATIENT} as p) as site"),
      Add("core__observation", "obs.site")], "core__observation", "site"),
    ("joins first and last name into one string",
     [Add("core__appointment", "pat.first_name || ' ' || pat.last_name as attendee", who("appts"))],
     "core__appointment", "attendee"),
    ("joins a name into a label", [Add("core__patient", "upper(last_name) || ', ' || state as display_label")],
     "core__patient", "display_label"),
    ("joins names with concat_ws", [Add("core__eligibility", "concat_ws(', ', last_name, first_name) as holder")],
     "core__eligibility", "holder"),
    ("puts an email inside a link", [Add("core__observation", "'mailto:' || lower(trim(pat.email)) as link", who("obs"))],
     "core__observation", "link"),
    ("carries an email in a star", [Add("core__appointment", f"pat.* exclude ({OTHERS})", who("appts"))],
     "core__appointment", "email"),
    ("carries a phone number through a query that selects a star",
     [Add("core__immunization", "who.phone as reach",
          f"left join (select * from {PATIENT}) as who on who.patient_id = immune.patient_id")],
     "core__immunization", "reach"),
    ("carries a first name in a star with a rename",
     [Add("core__lab_result", f"pat.* exclude ({OTHERS}) rename (first_name as given)", who("labs"))],
     "core__lab_result", "given"),
    ("replaces a column list with a star", [Rewrite("core__eligibility", f"select * from {ELIGIBILITY}")],
     "core__eligibility", "first_name"),
    ("hashes an email", [Add("core__appointment", "md5(pat.email) as person_hash", who("appts"))],
     "core__appointment", "person_hash"),
    ("hashes a national identifier",
     [Add("core__immunization", "sha256(pat.social_security_number) as subject_ref", who("immune"))],
     "core__immunization", "subject_ref"),
    ("hashes a phone number with DuckDB's hash()",
     [Add("core__observation", "hash(regexp_replace(pat.phone, '[^0-9]', '')) as contact_key", who("obs"))],
     "core__observation", "contact_key"),
    ("hashes a name and date of birth together",
     [Add("core__eligibility", "md5(first_name || last_name || cast(birth_date as TEXT)) as match_key")],
     "core__eligibility", "match_key"),
]

PERSONAL_LOOK_ALIKES = [
    ("counts distinct emails", [Add("core__encounter", f"(select count(distinct p.email) from {PATIENT} as p) as people")]),
    ("adds an address type",
     [Add("core__appointment", f"(select max(p.address_type) from {RAW_PATIENT} as p) as address_type")]),
    ("adds an email to a staging model only", [Add("normalized__observation", f"(select max(p.email) from {RAW_PATIENT} as p) as contact")]),
    ("says whether an email is there", [Add("core__appointment", "pat.email is not null as reachable", who("appts"))]),
    ("adds an age in years",
     [Add("core__lab_result", "date_diff('year', pat.birth_date, labs.tuva_last_run) as age", who("labs"))]),
    ("adds the length of a phone number", [Add("core__immunization", "length(pat.phone) as phone_length", who("immune"))]),
    ("filters on an email", [Add("core__observation", "", who("obs") + "\nwhere pat.email is null or obs.status is not null")]),
    ("chooses a label by an email's ending",
     [Add("core__eligibility", "case when email like '%.gov' then 'public' else 'private' end as sector")]),
    ("numbers rows by email", [Add("core__eligibility", "row_number() over (partition by email order by enrollment_start_date) as seat")]),
    ("adds the name of a plan", [Add("core__eligibility", "plan as plan_name")]),
    ("adds the name of a procedure", [Add("core__appointment", "appts.reason as procedure_name")]),
    ("adds a mail order flag",
     [Add("core__pharmacy_claim", f"(select max(p.mail_order_flag) from {RAW_PATIENT} as p) as mail_order_flag")]),
    ("adds a phone number the project marks as not personal",
     [Mark("synthetic_data__patient", "phone", False), Mark("synthetic_data__eligibility", "phone", False),
      Add("core__immunization", "pat.phone", who("immune"))]),
    ("adds an email that a model upstream has already emptied",
     [Change("normalized__patient", ", cast(email as TEXT) as email", ", cast(null as TEXT) as email"),
      Add("core__observation", "pat.email", who("obs"))]),
    ("counts phone numbers", [Add("core__encounter", f"(select count(p.phone) from {PATIENT} as p) as phones")]),
    ("compares two names", [Add("core__eligibility", "first_name = last_name as same_name")]),
    ("reads an email in a query it never uses",
     [Change("core__utilization", "with member_months as (",
             f"with contacts as (select person_id, email from {PATIENT})\n, member_months as (")]),
    ("adds a year of birth", [Add("core__appointment", "extract(year from pat.birth_date) as cohort", who("appts"))]),
    ("adds a member number", [Add("core__appointment", "elig.member_id",
                                  f"left join {ELIGIBILITY} as elig on elig.person_id = appts.person_id")]),
    ("joins on an email", [Add("core__patient", "ref.state as home_state",
                               f"left join {ELIGIBILITY} as ref on ref.email = patient_base.email")]),
]

SAME_VISIT = f"left join {CORE}.\"encounter\" as enc on enc.encounter_id = {{0}}.encounter_id and enc.data_source = {{0}}.data_source"
ONE_ENROLLMENT = "elig on elig.person_id = {0}.person_id and elig.data_source = {0}.data_source"

FAN_OUT_PLANTED = [
    ("removes the test behind an existing join", [Untest("tuva_procedure_grouper_code_map")], "core__procedure"),
    ("joins patients once their uniqueness test is gone",
     [Untest("core__patient"), Add("core__appointment", "pat.state", who("appts", f'{CORE}."patient"'))], "core__appointment"),
    ("joins locations once their uniqueness test is gone",
     [Untest("core__location", ("not_null",)),
      Add("core__immunization", "loc.city", f'left join {CORE}."location" as loc on loc.location_id = immune.location_id '
          "and loc.data_source = immune.data_source")], "core__immunization"),
    ("joins practitioners once their uniqueness test is gone",
     [Untest("core__practitioner"),
      Add("core__lab_result", "prac.specialty", f'left join {CORE}."practitioner" as prac '
          "on prac.practitioner_id = labs.ordering_practitioner_id and prac.data_source = labs.data_source")], "core__lab_result"),
    ("joins encounters once their uniqueness test is gone",
     [Untest("core__encounter", ("not_null",)), Add("core__observation", "enc.encounter_type", SAME_VISIT.format("obs"))],
     "core__observation"),
    ("groups the joined side by one more column",
     [Change("core__utilization", "  from encounters\n  group by\n      person_id\n    , year_month\n    , data_source",
             "  from encounters\n  group by\n      person_id\n    , year_month\n    , data_source\n    , encounter_type")],
     "core__utilization"),
    ("drops the grouping of the joined side",
     [Change("normalized_input__int_procedure_date_voting", "        , count(*) as distinct_count", "        , 1 as distinct_count"),
      Change("normalized_input__int_procedure_date_voting",
             "    group by\n        claim_id\n        , data_source\n        , procedure_column\n", "")],
     "normalized_input__int_procedure_date_voting"),
    ("joins enrollments without grouping them",
     [Add("core__appointment", "elig.enrollment_start_date",
          f"left join (select person_id, data_source, enrollment_start_date from {ELIGIBILITY}) as {ONE_ENROLLMENT.format('appts')}")],
     "core__appointment"),
    ("groups enrollments by person and plan, and joins on person",
     [Add("core__lab_result", "elig.first_day",
          f"left join (select person_id, data_source, plan, min(enrollment_start_date) as first_day from {ELIGIBILITY} "
          f"group by 1, 2, 3) as {ONE_ENROLLMENT.format('labs')}")], "core__lab_result"),
    ("takes distinct over one column too many",
     [Add("core__immunization", "elig.payer",
          f"left join (select distinct person_id, data_source, payer from {ELIGIBILITY}) as {ONE_ENROLLMENT.format('immune')}")],
     "core__immunization"),
    ("leaves the data source out of a join",
     [Change("encounters__stg_eligibility", "\nand\ne.data_source = d.data_source", "")], "encounters__stg_eligibility"),
    ("leaves the data source out of a join to patients",
     [Add("core__observation", "pat.state", f'left join {CORE}."patient" as pat on pat.person_id = obs.person_id')],
     "core__observation"),
    ("leaves the plan out of a six-column join",
     [Change("core__cost", "and a.plan = b.plan", "")], "core__cost"),
    ("leaves the claim line out of a join",
     [Change("int_condition_from_claims", "        and diag.claim_line_number = enc.claim_line_number\n", ""),
      Change("int_condition_from_claims", "select distinct\n    lower(md5", "select\n    lower(md5")], "int_condition_from_claims"),
    ("leaves the code system out of a lookup",
     [Change("core__procedure", "lower(all_procedures.code_system) = procedure_grouper.code_system\n        and ", "")],
     "core__procedure"),
    ("joins enrollments by a date range",
     [Add("core__appointment", "elig.plan", f"left join {ELIGIBILITY} as {ONE_ENROLLMENT.format('appts')} "
          "and appts.start_datetime between elig.enrollment_start_date and elig.enrollment_end_date")], "core__appointment"),
    ("joins encounters by a date range",
     [Add("core__lab_result", "enc.encounter_type", f'left join {CORE}."encounter" as enc on enc.person_id = labs.person_id '
          "and labs.result_datetime >= enc.encounter_start_date and labs.result_datetime <= enc.encounter_end_date")],
     "core__lab_result"),
    ("drops the filter that keeps the first diagnosis",
     [Change("dialysis__encounter_grain", "\nand\nhp.paid_order = 1", "")], "dialysis__encounter_grain"),
    ("drops the filter that keeps the first facility",
     [Change("normalized_input__int_medical_npi_normalize", "and facility_npi_rank = 1", "")],
     "normalized_input__int_medical_npi_normalize"),
    ("ranks with ties instead of numbering",
     [Add("core__observation", "elig.plan", f"left join (select *, rank() over (partition by person_id, data_source "
          f"order by enrollment_start_date) as place from {ELIGIBILITY}) as {ONE_ENROLLMENT.format('obs')} and elig.place = 1")],
     "core__observation"),
]

FAN_OUT_LOOK_ALIKES = [
    ("joins patients on their tested key",
     [Add("core__appointment", "pat.state", who("appts", f'{CORE}."patient"'))]),
    ("joins locations on their tested key",
     [Add("core__immunization", "loc.city", f'left join {CORE}."location" as loc on loc.location_id = immune.location_id '
          "and loc.data_source = immune.data_source")]),
    ("joins practitioners on their tested key",
     [Add("core__lab_result", "prac.specialty", f'left join {CORE}."practitioner" as prac '
          "on prac.practitioner_id = labs.ordering_practitioner_id and prac.data_source = labs.data_source")]),
    ("joins encounters on their tested key", [Add("core__observation", "enc.encounter_type", SAME_VISIT.format("obs"))]),
    ("joins on the tested key and one more column",
     [Add("core__immunization", "enc.encounter_type", SAME_VISIT.format("immune") + " and enc.person_id = immune.person_id")]),
    ("joins a distinct list of people",
     [Add("core__appointment", "elig.person_id is not null as enrolled",
          f"left join (select distinct person_id, data_source from {ELIGIBILITY}) as {ONE_ENROLLMENT.format('appts')}")]),
    ("joins enrollments grouped by person",
     [Add("core__lab_result", "elig.first_day",
          f"left join (select person_id, data_source, min(enrollment_start_date) as first_day from {ELIGIBILITY} "
          f"group by 1, 2) as {ONE_ENROLLMENT.format('labs')}")]),
    ("joins the latest enrollment, chosen with qualify",
     [Add("core__immunization", "elig.plan",
          f"left join (select * from {ELIGIBILITY} qualify row_number() over (partition by person_id, data_source "
          f"order by enrollment_start_date desc) = 1) as {ONE_ENROLLMENT.format('immune')}")]),
    ("joins the latest enrollment, chosen in the join",
     [Add("core__observation", "elig.plan", f"left join (select *, row_number() over (partition by person_id, data_source "
          f"order by enrollment_start_date desc) as place from {ELIGIBILITY}) as {ONE_ENROLLMENT.format('obs')} and elig.place = 1")]),
    ("joins by a date range and takes distinct rows",
     [Rewrite("core__appointment", f"select distinct a.appointment_id, a.person_id, a.data_source from "
              f"\"tuva\".\"normalized_layer\".\"normalized__appointment\" as a join {ELIGIBILITY} as e on e.person_id = a.person_id "
              "and a.start_datetime between e.enrollment_start_date and e.enrollment_end_date")]),
    ("joins by a date range and takes only a maximum",
     [Rewrite("core__observation", f"select o.observation_id, o.data_source, max(e.enrollment_end_date) as covered_until from "
              f"\"tuva\".\"normalized_layer\".\"normalized__observation\" as o left join {ELIGIBILITY} as e "
              "on e.person_id = o.person_id and o.observation_date >= e.enrollment_start_date group by 1, 2")]),
    ("checks for an enrollment with exists",
     [Add("core__appointment", "", f"where exists (select 1 from {ELIGIBILITY} as e where e.person_id = appts.person_id)")]),
    ("keeps enrolled people with a semi join",
     [Add("core__lab_result", "", f"semi join {ELIGIBILITY} as e on e.person_id = labs.person_id")]),
    ("keeps enrolled people with in",
     [Add("core__immunization", "", f"where immune.person_id in (select person_id from {ELIGIBILITY})")]),
    ("reads the last enrollment in a subquery",
     [Add("core__observation", f"(select max(e.enrollment_end_date) from {ELIGIBILITY} as e where e.person_id = obs.person_id) as covered_until")]),
    ("cross joins a single total",
     [Add("core__appointment", "total.people", f"cross join (select count(distinct person_id) as people from {ELIGIBILITY}) as total")]),
    ("joins patients with using",
     [Add("core__lab_result", "pat.state", f'left join {CORE}."patient" as pat using (person_id, data_source)')]),
    ("joins with a comparison that also matches nulls",
     [Change("core__utilization", "on member_months.person_id = utilization.person_id",
             "on member_months.person_id is not distinct from utilization.person_id")]),
    ("joins a query that renames the tested key",
     [Add("core__immunization", "pat.home", f'left join (select person_id as who, data_source as origin, state as home '
          f'from {CORE}."patient") as pat on pat.who = immune.person_id and pat.origin = immune.data_source')]),
    ("joins a filtered part of a tested table",
     [Add("core__observation", "enc.length_of_stay", f"left join (select * from {CORE}.\"encounter\" "
          "where encounter_type = 'acute inpatient') as enc on enc.encounter_id = obs.encounter_id and enc.data_source = obs.data_source")]),
]

MARTS = ("appointment", "condition", "encounter", "immunization", "lab_result", "location", "medication", "observation",
         "patient", "practitioner")
ENCOUNTERS = ("acute_inpatient", "dialysis", "home_health", "lab", "urgent_care")
OTHER_TESTED = ("int_claim_level_diagnosis", "int_condition_from_claims", "member_month__member_month",
                "normalized__procedure", "encounters__patient_data_source_id")

UNTESTED_PLANTED = [
    *((f"leaves the {name} mart with only not_null", [Untest(f"core__{name}", ("not_null",))], f"core__{name}") for name in MARTS),
    *((f"removes every test of the {name} encounters", [Untest(f"{name}__encounter_grain")], f"{name}__encounter_grain")
      for name in ENCOUNTERS),
    *((f"removes every test of {name}", [Untest(name)], name) for name in OTHER_TESTED),
]

COMBINED = "unique_combination_of_columns"
UNTESTED_LOOK_ALIKES = [
    *((f"leaves the {name} mart with only a uniqueness test over several columns", [Untest(f"core__{name}", (COMBINED,))])
      for name in ("cost", "utilization", "member_month", "procedure", "person_id_crosswalk", *MARTS[:5])),
    *((f"leaves the {name} mart with only a uniqueness test on one column", [Untest(f"core__{name}", ("unique",))])
      for name in ("eligibility", "medical_claim", "pharmacy_claim")),
    *((f"leaves {name}, which is not a mart, with only not_null", [Untest(name, ("not_null",))])
      for name in ("int_condition_from_claims", "normalized__condition", "member_month__member_month",
                   "encounters__patient_data_source_id", "int_claim_level_diagnosis")),
    ("adds a column to a tested mart", [Add("core__observation", "1 as one")]),
    ("renames nothing but adds a join to a tested mart", [Add("core__appointment", "pat.sex", who("appts"))]),
]


def build() -> list[Case]:
    groups = [
        ("P", Rule.PERSONAL, PERSONAL_PLANTED, PERSONAL_LOOK_ALIKES),
        ("U", Rule.UNTESTED, UNTESTED_PLANTED, UNTESTED_LOOK_ALIKES),
        ("F", Rule.FAN_OUT, FAN_OUT_PLANTED, FAN_OUT_LOOK_ALIKES),
    ]
    cases = []
    for letter, rule, planted, look_alikes in groups:
        for number, (what, edits, model, *column) in enumerate(planted, 1):
            cases.append(Case(f"{letter}{number:02}", rule, True, what, tuple(edits), model, *column))
        for number, (what, edits) in enumerate(look_alikes, 21):
            cases.append(Case(f"{letter}{number:02}", rule, False, what, tuple(edits)))
    return cases


CASES = build()
