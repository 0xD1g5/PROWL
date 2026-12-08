"""SQLAlchemy models mirroring `engine/schema.sql`, which stays the definition of record.

`engine/schema.sql` is the authority (D-19). The engine applies it idempotently on every
``ingest_session`` call; this module describes the same shape to SQLAlchemy so the API
can READ it with types. It is a mirror, not a second authority, and every line below is
written to keep that asymmetry visible.

**This module is a TEST-ONLY schema mirror, and that is an INTENTIONAL, RECORDED state
as of task ``260928-e4r``.** Its sole consumer is
``tests/test_models_mirror_schema.py``. NO backend module reads through it: the API's
reads are raw ``sqlite3`` statements in ``backend/queries.py`` (opened by ``_open`` at
``:116``), and the Phase 03 verifier measured that end to end. A future reader must not
assume the app queries through these classes, and must not "fix" the absence of a
consumer by wiring one in on the strength of the file existing. The file is kept for
what it actually does, which is the reason it was written: it makes
``engine/schema.sql``'s 11 tables and 96 columns a declared shape that
``tests/test_models_mirror_schema.py`` compares in BOTH directions, so a column added
to the DDL without a mirror, or a mirror column with no DDL behind it, fails the build.
That is a real gate on API-01's "models mirror the schema" deliverable. It was
considered for deletion alongside ``get_engine`` when RV-01 found the ORM layer
consumerless, and KEPT deliberately -- the engine machinery had a dead call site and no
test behind it; this has a live gate and no call site, which is a different thing.

**``create_all()`` is FORBIDDEN, and the reason is a silent failure.** A database
built by ``Base.metadata.create_all()`` gets the tables and nothing else. The DDL's tail
stamps ``PRAGMA user_version = 1``; ``create_all`` does not. So such a database reports
``user_version = 0`` while the ``session`` table IS present, which sends
``cli.check_schema_version`` down the WR-02 shape-drift branch written for a pre-stamp
database instead of the clean version comparison. It does not raise. (The DDL seeds no
``self_ap_allowlist`` rows since D-712; the operator's names load from the local
``self_aps.txt`` through ``cli.load_self_aps``.) ``tests/test_models_mirror_schema.py`` refuses the
call structurally, over the AST, across every file under ``backend/`` -- because a
behaviour test cannot see a ``create_all`` that happens to run against an
already-correct database.

**Never locate ``schema.sql`` by a repo-relative path.** Derive it from
``engine.ingest.__file__``'s directory, which is exactly how ``engine/ingest.py`` locates
it, so it resolves from the installed console script in any working directory and can
never name a different file than the engine is about to apply. ``cli.py``'s
``expected_table_columns`` and this package's tests both do it that way; nothing here
needs the path, and nothing here should acquire one.

**What this module does NOT mirror, stated rather than implied.** The DDL declares two
indexes on the sightings table. They are deliberately absent: with ``create_all``
forbidden, index metadata is inert -- it would never be emitted -- and no test in this
repository compares it, so carrying it would add a second place to drift with no gate
watching. ``UNIQUE`` constraints ARE carried, because they document the identity the
engine's upserts depend on and a reader of this file would otherwise mistake
``session_key`` for an ordinary column.

**``DB-01`` (PostgreSQL) is v2, and this module does not advance it.** The measurement
is stated HERE, and no longer attributed to ``backend/db.py``: that module's portability
paragraph went with the engine machinery task ``260928-e4r`` deleted, and a pointer at a
docstring that no longer exists is worse than no pointer. This is the file that declares
schema, so this is where the measurement belongs. A reader must not be misled by the
mere presence of an ORM: the SQL is NOT portable today. ``INTEGER PRIMARY
KEY`` in ``engine/schema.sql`` is a SQLite rowid ALIAS with no PostgreSQL equivalent;
``start_utc`` and ``end_utc`` are ``TEXT``, not ``timestamptz``; and the query layer's
``sum(pos_source = 'track')`` relies on SQLite evaluating a comparison as 0/1, which
PostgreSQL rejects outright. Declaring these columns as ``Integer`` and ``Text`` is
faithfulness to the file the engine applies, not a portability claim. Making the project
database-agnostic is a schema change, not a mapping change.

**Which relationships exist, and the measured reason the rest do not.** Plan 03-06 asked
for the three Phase 04 will traverse: AP to its per-session rows, to clients, and to
probes. Only the FIRST is expressible. Measured against the DDL: the per-session AP table
declares ``REFERENCES ap(bssid)``, so ``Ap.sessions`` is an ordinary foreign-key
relationship. ``client_session.assoc_bssid`` carries NO foreign key -- deliberately, since
a station can be seen associated to a BSSID this drive never captured a beacon from -- and
the probe table's ``mac`` is a client MAC with no reference to anything. An AP-to-clients
or AP-to-probes relationship would therefore be a hand-written ``primaryjoin`` over
unconstrained columns: a join condition with no database constraint behind it, silently
wrong if the assumption ever fails, and invisible to the mirror test, which reads columns
and keys and not relationships. Those two traversals are query-layer work and belong to
Phase 04's query module, where a wrong join is a wrong answer someone can see. The rule
the plan states is the one applied: a relationship that does not exist cannot be
misconfigured. ``Client.sessions`` is declared for symmetry with ``Ap.sessions`` and on
the same foreign key; it is the only addition beyond what was asked for.

Column TYPES here are the SQLAlchemy spellings of the DDL's SQLite types (``INTEGER`` ->
``Integer``, ``TEXT`` -> ``Text``, ``REAL`` -> ``Float``). The mirror test compares NAMES
and primary-key COMPOSITION only, so the types are checked by review; they are written
out explicitly rather than inferred from the annotation so that review has something to
read.
"""

from sqlalchemy import Float, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """The declarative base for every mapped table.

    SQLAlchemy 2.x style: a ``DeclarativeBase`` subclass with ``Mapped`` /
    ``mapped_column`` annotations, not the superseded ``declarative_base()`` factory and
    not the legacy ``Query`` API. ``Base.metadata`` is read by the mirror test and must
    never be handed to ``create_all``.
    """


class Session(Base):
    """One capture session: a wardrive-startup run, or a legacy airodump run with no meta.

    ``session_key`` is the real identity (``UNIQUE NOT NULL``); ``id`` is the DDL's own
    surrogate, not an invention of this module -- the schema declares ``INTEGER PRIMARY
    KEY``, and every child table's foreign key points at it.
    """

    __tablename__ = "session"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    collector: Mapped[str | None] = mapped_column(Text)
    host: Mapped[str | None] = mapped_column(Text)
    kernel: Mapped[str | None] = mapped_column(Text)
    interface: Mapped[str | None] = mapped_column(Text)
    driver: Mapped[str | None] = mapped_column(Text)
    band: Mapped[str | None] = mapped_column(Text)
    dwell_ms: Mapped[int | None] = mapped_column(Integer)
    # TEXT, not a timestamp type: see the module docstring's DB-01 note. The DDL stores
    # these as text and the engine writes them as text; declaring them otherwise would
    # make this module disagree with the file the engine applies.
    start_utc: Mapped[str | None] = mapped_column(Text)
    end_utc: Mapped[str | None] = mapped_column(Text)
    airodump_restarts: Mapped[int | None] = mapped_column(Integer)
    watchdog_events: Mapped[int | None] = mapped_column(Integer)
    has_track: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tz_offset_min: Mapped[int | None] = mapped_column(Integer)
    ingested_utc: Mapped[str] = mapped_column(Text, nullable=False)


class Run(Base):
    """One airodump increment (``-01``, ``-02``, ...) inside a session.

    ``is_stub`` marks a ``.cap`` under 100 bytes, which the engine skips (spec section 11).
    """

    __tablename__ = "run"
    __table_args__ = (UniqueConstraint("session_id", "run_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), nullable=False
    )
    run_key: Mapped[str] = mapped_column(Text, nullable=False)
    cap_bytes: Mapped[int | None] = mapped_column(Integer)
    is_stub: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SourceFile(Base):
    """Every file seen, with its integrity status against the session manifest.

    ``integrity`` is one of ``verified`` / ``mismatch`` / ``not_listed`` / ``no_manifest``,
    and the verified-over-listed ratio is the badge the session view renders. ``run_id``
    is nullable because a session-level file (the manifest, the track) belongs to no
    increment.
    """

    __tablename__ = "source_file"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), nullable=False
    )
    run_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("run.id"))
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(Text)
    integrity: Mapped[str | None] = mapped_column(Text)


class GpsFix(Base):
    """One epoch of the trusted, independent ``gpspipe`` track.

    This table is the project's core value: every sighting is positioned from here and
    never from airodump's own coordinates. The primary key is COMPOSITE --
    ``(session_id, t_utc)`` -- because a GPS epoch is identified by its session and its
    time, and there is no surrogate. Adding one would let the ORM treat two rows the
    database keeps distinct as separate identities of the same object.
    """

    __tablename__ = "gps_fix"

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), primary_key=True
    )
    t_utc: Mapped[float] = mapped_column(Float, primary_key=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    alt: Mapped[float | None] = mapped_column(Float)
    mode: Mapped[int | None] = mapped_column(Integer)
    eph: Mapped[float | None] = mapped_column(Float)
    speed_ms: Mapped[float | None] = mapped_column(Float)
    track_deg: Mapped[float | None] = mapped_column(Float)
    used_sats: Mapped[int | None] = mapped_column(Integer)


class Ap(Base):
    """A unique access point across all sessions, keyed by its BSSID.

    ``bssid`` is a TEXT primary key in the DDL, not a surrogate: the BSSID IS the
    identity, which is what makes cross-session deduplication work at all.
    ``locally_admin`` marks a randomized or virtual BSSID, for which no OUI lookup is
    possible and none is attempted (spec section 11).
    """

    __tablename__ = "ap"

    bssid: Mapped[str] = mapped_column(Text, primary_key=True)
    locally_admin: Mapped[int] = mapped_column(Integer, nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    first_seen_utc: Mapped[float | None] = mapped_column(Float)
    last_seen_utc: Mapped[float | None] = mapped_column(Float)

    sessions: Mapped[list["ApSession"]] = relationship(back_populates="ap")


class ApSession(Base):
    """The per-session view of one AP: security and channel can change between sessions.

    Composite key ``(session_id, bssid)``. ``channel`` is NULL when airodump reported
    ``-1`` (data frames only), per the spec's guardrail -- modelled nullable for that
    reason and not as a convenience. ``est_lat`` / ``est_lon`` / ``est_method`` are the
    estimate derived from trusted sightings, and ``est_method`` is what the map renders
    as the estimate's tier.
    """

    __tablename__ = "ap_session"

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), primary_key=True
    )
    bssid: Mapped[str] = mapped_column(
        Text, ForeignKey("ap.bssid"), primary_key=True
    )
    essid: Mapped[str | None] = mapped_column(Text)
    hidden: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[int | None] = mapped_column(Integer)
    band: Mapped[str | None] = mapped_column(Text)
    privacy_raw: Mapped[str | None] = mapped_column(Text)
    cipher_raw: Mapped[str | None] = mapped_column(Text)
    auth_raw: Mapped[str | None] = mapped_column(Text)
    security_class: Mapped[str | None] = mapped_column(Text)
    wps: Mapped[str | None] = mapped_column(Text)
    best_power: Mapped[int | None] = mapped_column(Integer)
    beacons: Mapped[int | None] = mapped_column(Integer)
    data_packets: Mapped[int | None] = mapped_column(Integer)
    is_self: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_seen_utc: Mapped[float | None] = mapped_column(Float)
    last_seen_utc: Mapped[float | None] = mapped_column(Float)
    est_lat: Mapped[float | None] = mapped_column(Float)
    est_lon: Mapped[float | None] = mapped_column(Float)
    est_method: Mapped[str | None] = mapped_column(Text)

    ap: Mapped["Ap"] = relationship(back_populates="sessions")


class Client(Base):
    """A unique client station across all sessions, keyed by its MAC.

    ``randomized`` marks a MAC for which no vendor lookup is performed, which is the
    spec's guardrail rather than an optimisation: a randomized MAC's OUI belongs to
    nobody and reporting a vendor for it would be a fabricated attribution.
    """

    __tablename__ = "client"

    mac: Mapped[str] = mapped_column(Text, primary_key=True)
    randomized: Mapped[int] = mapped_column(Integer, nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    first_seen_utc: Mapped[float | None] = mapped_column(Float)
    last_seen_utc: Mapped[float | None] = mapped_column(Float)

    sessions: Mapped[list["ClientSession"]] = relationship(back_populates="client")


class ClientSession(Base):
    """The per-session view of one client station. Composite key ``(session_id, mac)``.

    ``assoc_bssid`` is NULL when the station was not associated, and it carries NO
    foreign key in the DDL -- a client can be seen associated to a BSSID this drive never
    captured a beacon from. That absence is faithful, not an oversight, and it is why no
    relationship is declared from here to the AP table.
    """

    __tablename__ = "client_session"

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), primary_key=True
    )
    mac: Mapped[str] = mapped_column(
        Text, ForeignKey("client.mac"), primary_key=True
    )
    assoc_bssid: Mapped[str | None] = mapped_column(Text)
    best_power: Mapped[int | None] = mapped_column(Integer)
    packets: Mapped[int | None] = mapped_column(Integer)
    first_seen_utc: Mapped[float | None] = mapped_column(Float)
    last_seen_utc: Mapped[float | None] = mapped_column(Float)

    client: Mapped["Client"] = relationship(back_populates="sessions")


class Probe(Base):
    """One ESSID a client station probed for, in one session.

    Composite key across all three columns: the same station probing two networks is two
    rows, and the ESSID is part of the identity rather than an attribute of it.

    ``mac`` here is a CLIENT station's MAC, not a BSSID, and the DDL gives it no foreign
    key at all -- so there is no declarable relationship to this table from either side.
    See the module docstring's note on which relationships exist and why.

    Probe ESSIDs are the most sensitive field in the record: they are what a device was
    LOOKING for, which is a history of places its owner has been. The spec's guardrail is
    that they are redacted by default at the presentation layer. Nothing is redacted here
    -- this is the storage mirror, and a model that quietly dropped a column would break
    the very equality that keeps it honest -- but any endpoint selecting from this table
    owes that redaction.
    """

    __tablename__ = "probe"

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), primary_key=True
    )
    mac: Mapped[str] = mapped_column(Text, primary_key=True)
    essid: Mapped[str] = mapped_column(Text, primary_key=True)


class Sighting(Base):
    """One timestamped observation from ``log.csv``, positioned from the trusted track.

    ``pos_source`` is ``track`` or ``none``; ``pos_err_m`` is the estimated error radius
    and is populated for interpolated positions only. ``airodump_gps_lag_s`` is
    DIAGNOSTIC: it records how stale airodump's own fix was, and it must never be used to
    position anything. The whole point of this table is that ``lat`` / ``lon`` come from
    the independent track.
    """

    __tablename__ = "sighting"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("session.id"), nullable=False
    )
    run_id: Mapped[int] = mapped_column(Integer, ForeignKey("run.id"), nullable=False)
    t_utc: Mapped[float] = mapped_column(Float, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    mac: Mapped[str] = mapped_column(Text, nullable=False)
    essid: Mapped[str | None] = mapped_column(Text)
    power: Mapped[int | None] = mapped_column(Integer)
    security: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    pos_source: Mapped[str] = mapped_column(Text, nullable=False)
    pos_dt_s: Mapped[float | None] = mapped_column(Float)
    pos_err_m: Mapped[float | None] = mapped_column(Float)
    airodump_gps_lag_s: Mapped[float | None] = mapped_column(Float)


class SelfApAllowlist(Base):
    """The operator's own ESSIDs, loaded from the local ``self_aps.txt`` (D-712).

    One TEXT column, which is also the primary key. ``engine/schema.sql`` creates the
    table empty and seeds no names; ``cli.load_self_aps`` adds the operator's rows with
    ``INSERT OR IGNORE`` before each ingest, so an existing database keeps every row.
    """

    __tablename__ = "self_ap_allowlist"

    essid: Mapped[str] = mapped_column(Text, primary_key=True)
