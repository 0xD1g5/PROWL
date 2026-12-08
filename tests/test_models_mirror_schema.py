"""The declarative models mirror `engine/schema.sql`, which stays the definition of record.

`engine/schema.sql` is the authority (D-19): the engine applies it idempotently on
every ``ingest_session`` call, its body creates the self-AP allowlist empty (no seeded
rows since D-712), and its tail stamps ``PRAGMA user_version = 1``. The models
in ``backend/models.py`` are a SHAPE MIRROR of that authority, never a second authority,
and the four tests here are what keep the distinction true rather than merely intended.

They were described here as a "typed READ layer"; that was measured wrong and is
corrected by task ``260928-e4r``. NOTHING reads through them. The API's reads are raw
``sqlite3`` statements in ``backend/queries.py``, and these tests are the models' only
consumer -- an intentional, recorded state (``03-VERIFICATION.md`` RV-01), not an
oversight. What the mirror buys is this file's two-directional comparison of 11 tables
and 96 columns against the DDL; it does not buy, and must not be read as promising, a
query path.

**Why ``create_all()`` is forbidden, in one concrete consequence.** A database built
by ``Base.metadata.create_all()`` does not carry the stamp the DDL's tail carries:
``user_version`` stays 0 while the per-capture table IS present, so
``cli.check_schema_version`` takes the WR-02 shape-drift path -- the branch written for
a pre-stamp database -- instead of the clean version comparison. (The allowlist was a
second consequence until D-712 removed the DDL's seed rows; the operator's names now load
from the local ``self_aps.txt``.) The failure does not raise; it is silent, and it
survives every behaviour test that happens to run against an already-correct database.
That is why the guard here is STRUCTURAL.

**The expectation is DERIVED, never restated.** No table name and no column name is
written as an expectation anywhere in this file. The reference shape is
``cli.expected_table_columns()``, which applies ``schema.sql`` to a throwaway in-memory
database and reads the result back with ``PRAGMA table_info``; the primary-key shape is
read the same way, from a scratch database this file applies for itself. Both locate the
DDL through ``engine.ingest.__file__``'s directory -- exactly how the engine locates it --
so neither can ever read a different ``schema.sql`` than the engine is about to apply,
and no repo-relative path is hard-coded.

**Recorded limit of the SUBSTRING form of the "no restated name" criterion.** Plan
03-06 specified that five named tables must not occur as a substring of this file.
Measured: that form cannot hold here, and not because of any restatement. The project's
own file census -- the function the ``create_all`` arm below is required to iterate --
is named for the singular of one of those five tables, so its plain, correct use trips
the check. A substring criterion cannot tell a restated expectation from an API whose
name happens to contain one, which is the same both-directions weakness IN-03 already
recorded against substring scans.

The form that measures the ACTUAL intent is an exact-match check over this file's
non-docstring string CONSTANTS -- a restated expectation has to be written as a literal,
and a literal is what that finds. It returns empty, and the measurement is in the
plan's summary alongside this note.

No capture-derived value appears anywhere in this file.
"""

import pathlib
import sqlite3

import codescan
import sqlalchemy.orm

import cli
import engine.ingest
from backend import models

# The DDL's own measured shape, asserted before anything is compared to it. Counts,
# not names: a count cannot be a restatement of the thing it is guarding.
SCHEMA_TABLES = 11
SCHEMA_COLUMNS = 96
COMPOSITE_KEY_TABLES = 4


def _schema_path():
    """``engine/schema.sql``, located the way the engine locates it.

    Derived from ``engine.ingest.__file__``'s directory rather than from a
    repo-relative path, for the reason ``cli.expected_table_columns`` records: it
    works from the installed console script in any cwd, and it can never read a
    different file than the engine is about to apply.
    """
    return pathlib.Path(engine.ingest.__file__).parent / "schema.sql"


def _derived_primary_keys():
    """``{table: frozenset(primary-key column names)}``, read from an APPLIED schema.

    ``PRAGMA table_info`` reports a ``pk`` ordinal per column: 0 for a non-key column
    and 1..n for the n columns of the key, in key order. Every column with a non-zero
    ordinal is a key column, which is what makes a composite key visible here at all.

    The ordinals' ORDER is deliberately discarded: a ``frozenset`` is compared, because
    SQLAlchemy's ``primary_key.columns`` is a mapped-attribute collection whose order
    is a property of the class body rather than of the DDL. Key COMPOSITION is what
    this file claims to cover, and claiming more than is measured is the failure mode
    this phase keeps recording.

    The table name is interpolated into the PRAGMA because a PRAGMA accepts no bound
    parameter (T-02-16). It comes from ``sqlite_master`` of a database this function
    just built from ``schema.sql`` -- never from input, capture data or the operator.
    """
    con = sqlite3.connect(":memory:")
    try:
        con.executescript(_schema_path().read_text(encoding="utf-8"))
        names = [
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            table: frozenset(
                row[1]
                for row in con.execute(f'PRAGMA table_info("{table}")')
                if row[5]
            )
            for table in names
        }
    finally:
        con.close()


def test_models_mirror_every_table_and_column():
    """`backend.models` covers every table and column the DDL creates, and nothing else.

    WHOLE-SHAPE dict equality in BOTH directions, not two subset checks and not a
    containment test. The measured reason is on record in this suite
    (``test_cli_ingest.py:1170-1228``): a subset assertion left a regression invisible
    for ten of nineteen keys, and the partial literal was DELETED rather than extended,
    because a corrected partial list is the same defect one schema change later.

    Each direction has its own runtime harm, and the failure message names both.
    A column in the DDL but missing from the models is a real column no endpoint can
    read -- the data is in the file and the API cannot see it. A column in the models
    but absent from the DDL is worse: it is invisible until a query touches it, and then
    SQLite answers ``OperationalError: no such column`` from inside a request.

    What this does NOT cover. Column TYPES, NULLability and DEFAULTs -- a name-set
    equality is blind to a ``REAL`` modelled as ``Integer`` or a ``NOT NULL`` modelled
    as optional. Nor the PRIMARY KEY composition, which ``-k primary_keys_match`` owns:
    an invented surrogate key ADDS a column, so the name sets would differ, but a key
    declared on the wrong EXISTING column changes no name at all and passes here
    outright. Nor the two indexes the DDL declares, which no test in this repository
    covers and which ``backend/models.py`` deliberately does not mirror.
    """
    expected = cli.expected_table_columns()
    # Anti-vacuity, FIRST and ahead of every comparison below: an equality between two
    # empty mappings passes while measuring nothing, and a `cli` whose schema read
    # silently returned {} would make every claim in this file vacuous rather than red.
    assert len(expected) == SCHEMA_TABLES, (
        f"cli.expected_table_columns() derived {len(expected)} tables from"
        f" engine/schema.sql, not {SCHEMA_TABLES}: the equality below would be"
        " comparing the models against a derivation that is itself wrong"
    )
    assert sum(len(columns) for columns in expected.values()) == SCHEMA_COLUMNS, (
        "the derived reference shape does not carry"
        f" {SCHEMA_COLUMNS} columns in total: the schema changed and this file's"
        " anti-vacuity guard is the first thing that must be reconsidered"
    )

    actual = {
        table.name: frozenset(column.name for column in table.columns)
        for table in models.Base.metadata.tables.values()
    }

    assert actual == expected, (
        "backend.models does not mirror engine/schema.sql."
        f" Tables in the schema but absent from the models: {sorted(set(expected) - set(actual))}"
        f" -- no endpoint can read them at all."
        f" Tables in the models but absent from the schema: {sorted(set(actual) - set(expected))}"
        " -- any query against them raises OperationalError: no such table."
        " Column differences, per table, as (in the schema and missing from the models"
        " -- a real column the API cannot read; in the models and absent from the"
        " schema -- OperationalError: no such column at runtime, inside a request):"
        + str(
            {
                table: (
                    sorted(expected[table] - actual[table]),
                    sorted(actual[table] - expected[table]),
                )
                for table in sorted(set(expected) & set(actual))
                if expected[table] != actual[table]
            }
        )
    )

    assert (
        sum(len(table.columns) for table in models.Base.metadata.tables.values())
        == SCHEMA_COLUMNS
    ), "the model metadata does not carry the schema's total column count"


def test_primary_keys_match_the_schema():
    """Every mapped table's primary-key COMPOSITION equals the DDL's, derived from PRAGMA.

    This is the sibling the name-set equality above names as its gap, and it exists for
    one specific regression: modelling a composite-key table with an invented surrogate
    ``id``. That mistake is the natural thing to do -- most ORM tutorials open with it --
    and it is not cosmetic. A surrogate key on a table the engine writes with an
    ``INSERT OR REPLACE`` on the real key would let the ORM read rows by an identity the
    database does not enforce, and ``--replace`` re-ingest would silently duplicate.

    The expectation is DERIVED, not restated: the ``pk`` ordinals come from
    ``PRAGMA table_info`` on a database built from ``schema.sql`` moments earlier.
    Dict equality in both directions, so a key declared on a table the schema gives no
    key to is as visible as a key the models omit.

    What this does NOT cover. The key's declared ORDER (discarded on purpose, see
    ``_derived_primary_keys``), and every column attribute the sibling test also leaves
    uncovered.
    """
    expected = _derived_primary_keys()
    # Anti-vacuity, ahead of the equality. The second assertion is not decoration: if
    # the `pk` ordinal were misread -- the wrong PRAGMA column index, say -- every set
    # would come back empty and the equality would be satisfiable by models that
    # declared no primary key at all.
    assert len(expected) == SCHEMA_TABLES, (
        f"the scratch schema built {len(expected)} tables, not {SCHEMA_TABLES}:"
        " the derivation below would be measuring the wrong database"
    )
    composite = {table for table, columns in expected.items() if len(columns) > 1}
    assert len(composite) == COMPOSITE_KEY_TABLES, (
        f"the derived shape reports {len(composite)} multi-column primary keys, not"
        f" {COMPOSITE_KEY_TABLES}: the `pk` ordinal is being misread, and the equality"
        " below would pass against models declaring no composite key whatever"
    )
    assert all(expected.values()), (
        "at least one derived primary key is empty, so the equality below could be"
        f" satisfied by an unkeyed model: {sorted(t for t, c in expected.items() if not c)}"
    )

    actual = {
        table.name: frozenset(column.name for column in table.primary_key.columns)
        for table in models.Base.metadata.tables.values()
    }

    assert actual == expected, (
        "backend.models declares a different primary key than engine/schema.sql."
        " Per table, as (in the schema's key and missing from the model's -- the ORM"
        " would treat rows the database keeps distinct as one; in the model's key and"
        " absent from the schema's -- typically an invented surrogate, letting the ORM"
        " read rows by an identity the database does not enforce): "
        + str(
            {
                table: (
                    sorted(expected.get(table, frozenset()) - actual.get(table, frozenset())),
                    sorted(actual.get(table, frozenset()) - expected.get(table, frozenset())),
                )
                for table in sorted(set(expected) | set(actual))
                if expected.get(table) != actual.get(table)
            }
        )
    )


def test_every_mapper_configures():
    """Every declared relationship resolves. Not covered by either equality above.

    SQLAlchemy defers relationship resolution until the first mapper configuration, which
    in ordinary use is the first query. So a relationship naming a class that does not
    exist, or one whose join condition SQLAlchemy cannot determine, imports CLEANLY and
    passes both shape tests above -- they read columns and primary keys, and a
    relationship is neither. It would surface for the first time inside a Phase 04
    request handler, as an ``InvalidRequestError`` on a route that had never been
    exercised.

    ``configure_mappers()`` forces that resolution here instead. The assertion is the
    call itself: it raises on a misconfiguration and returns ``None`` otherwise, so the
    anti-vacuity guard below is what keeps it from passing over an empty registry.

    What this does NOT cover: whether a join condition is CORRECT, only whether it is
    resolvable. That distinction is why this module declares only foreign-key-backed
    relationships and leaves unconstrained joins to the query layer, where a wrong answer
    is visible -- ``backend/models.py``'s module docstring records the measurement.
    """
    # Anti-vacuity: configure_mappers() over an empty registry succeeds trivially, so a
    # models module that had mapped nothing at all would satisfy the call below.
    mappers = models.Base.registry.mappers
    assert len(mappers) == SCHEMA_TABLES, (
        f"the declarative registry holds {len(mappers)} mappers, not {SCHEMA_TABLES}:"
        " the configuration call below would be resolving an incomplete registry"
    )
    sqlalchemy.orm.configure_mappers()


def test_create_all_is_absent_from_the_backend_package():
    """No file under ``backend/`` calls a schema-creating method, asserted over the AST.

    Structural, not behavioural, and that is the point (T-03-32). A ``create_all`` that
    happens to run against an already-correct database does nothing observable, so no
    behaviour test can see it; it only bites on the fresh database an operator creates
    months later, and then it bites silently -- see this module's docstring for the two
    consequences.

    AST, not a substring scan, for the reason IN-03 records against the retired grep
    form: a substring scan is wrong in BOTH directions. It turns red on a comment that
    merely NAMES the forbidden construct -- as this very docstring does -- and it stays
    green on the construct reached under a different spelling.

    **Two arms, because one was measured to be blind.** Arm 1 forbids a call whose
    dotted name ENDS with the schema-creating method. Arm 2 forbids a call whose final
    dotted segment is ``create``, which is the single-table form: it emits the same DDL
    for one table and arm 1 cannot see it, since its name does not end with the method
    arm 1 looks for. Both were confirmed against a deliberately introduced call.

    What this does NOT cover, stated rather than implied. ``codescan._dotted`` reports a
    callee that is neither a plain name nor a dotted attribute chain as ABSENT rather
    than guessing, so a name assembled at runtime -- ``getattr(meta, "create" + "_all")()``
    -- is invisible to both arms, as is DDL text passed to ``connection.execute``. Those
    are deliberate-evasion shapes, not the accident this guard exists to catch; the
    accident is someone reaching for the ORM's ordinary bootstrap idiom.
    """
    package = codescan.REPO / "backend"
    files = [path for path in codescan.source_files() if path.is_relative_to(package)]
    # Anti-vacuity, ahead of both emptiness claims: `codescan.source_files()` returns a
    # SMALLER tree while this phase is still creating `backend/`, and it is documented
    # to treat a not-yet-existing path as legitimate. An empty file list would make
    # both arms below pass while reading nothing at all.
    assert files, (
        "codescan.source_files() reported no file under backend/: both emptiness"
        " claims below would be vacuous"
    )
    calls = [call for path in files for call in codescan.scoped_calls(path)]
    assert calls, (
        f"codescan.scoped_calls found no call in any of the {len(files)} files under"
        " backend/: both arms below would be measuring an empty census"
    )

    whole_schema = sorted(
        f"{call.name} at {path.name}:{call.lineno} in {call.scope}"
        for path in files
        for call in codescan.scoped_calls(path)
        if call.name and call.name.endswith("create_all")
    )
    assert whole_schema == [], (
        f"a file under backend/ creates the whole schema: {whole_schema}."
        " engine/schema.sql is the definition of record (D-19); a database built this"
        " way carries user_version 0 with the tables present, which sends"
        " cli.check_schema_version down the WR-02 drift path"
    )

    one_table = sorted(
        f"{call.name} at {path.name}:{call.lineno} in {call.scope}"
        for path in files
        for call in codescan.scoped_calls(path)
        if call.name and call.name.rsplit(".", 1)[-1] == "create"
    )
    assert one_table == [], (
        f"a file under backend/ creates a single table directly: {one_table}."
        " This is the form the arm above is blind to -- its name does not end with the"
        " whole-schema method -- and it carries the same consequence for that table"
    )
