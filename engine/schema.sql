-- wardrive analysis app: Phase 0 schema (SQLite; portable to Postgres via SQLAlchemy later)
PRAGMA foreign_keys = ON;

-- One capture session (one wardrive-startup run, or one legacy airodump run with no .meta)
CREATE TABLE IF NOT EXISTS session (
    id                INTEGER PRIMARY KEY,
    session_key       TEXT UNIQUE NOT NULL,      -- ref-drive-YYYYMMDD-HHMMSS (name plus start stamp)
    name              TEXT NOT NULL,             -- ref-drive
    collector         TEXT,                      -- "wardrive-startup v2.1" or "legacy airodump"
    host TEXT, kernel TEXT, interface TEXT, driver TEXT,
    band TEXT, dwell_ms INTEGER,
    start_utc TEXT, end_utc TEXT,
    airodump_restarts INTEGER, watchdog_events INTEGER,
    has_track         INTEGER NOT NULL DEFAULT 0, -- 1 if a .gpsjson track was ingested
    tz_offset_min     INTEGER,                   -- local-time offset used for CSV timestamps
    ingested_utc      TEXT NOT NULL
);

-- One airodump increment (-01, -02...) inside a session
CREATE TABLE IF NOT EXISTS run (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    run_key     TEXT NOT NULL,                   -- ref-drive-01
    cap_bytes   INTEGER,
    is_stub     INTEGER NOT NULL DEFAULT 0,      -- .cap under 100 bytes: skipped
    UNIQUE(session_id, run_key)
);

-- Every file seen, with integrity status against the session .sha256
CREATE TABLE IF NOT EXISTS source_file (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES session(id),
    run_id      INTEGER REFERENCES run(id),
    filename    TEXT NOT NULL,
    kind        TEXT NOT NULL,                   -- cap|csv|logcsv|netxml|gps|gpsjson|meta|sha256
    bytes       INTEGER,
    sha256      TEXT,
    integrity   TEXT                             -- verified|mismatch|not_listed|no_manifest
);

-- Trusted positions: the independent gpspipe track, one row per GPS epoch
CREATE TABLE IF NOT EXISTS gps_fix (
    session_id  INTEGER NOT NULL REFERENCES session(id),
    t_utc       REAL NOT NULL,                   -- epoch seconds, from GPS time
    lat REAL NOT NULL, lon REAL NOT NULL, alt REAL,
    mode INTEGER, eph REAL, speed_ms REAL, track_deg REAL, used_sats INTEGER,
    PRIMARY KEY (session_id, t_utc)
);

-- Unique access points across all sessions
CREATE TABLE IF NOT EXISTS ap (
    bssid             TEXT PRIMARY KEY,
    locally_admin     INTEGER NOT NULL,          -- randomized/virtual BSSID: no OUI lookup possible
    manufacturer      TEXT,
    first_seen_utc REAL, last_seen_utc REAL
);

-- Per-session view of each AP (security and channel can change between sessions)
CREATE TABLE IF NOT EXISTS ap_session (
    session_id    INTEGER NOT NULL REFERENCES session(id),
    bssid         TEXT NOT NULL REFERENCES ap(bssid),
    essid         TEXT,
    hidden        INTEGER NOT NULL,
    channel       INTEGER,                       -- NULL when airodump reported -1 (data frames only)
    band          TEXT,                          -- 2.4|5|unknown
    privacy_raw   TEXT, cipher_raw TEXT, auth_raw TEXT,
    security_class TEXT,                         -- open|wep|wpa|wpa2|wpa3_transition|wpa3|enterprise|unknown
    wps           TEXT,
    best_power    INTEGER,
    beacons INTEGER, data_packets INTEGER,
    is_self       INTEGER NOT NULL DEFAULT 0,    -- ESSID on the self-AP allowlist
    first_seen_utc REAL, last_seen_utc REAL,
    est_lat REAL, est_lon REAL, est_method TEXT, -- position estimate from trusted sightings
    PRIMARY KEY (session_id, bssid)
);

-- Unique client stations across all sessions
CREATE TABLE IF NOT EXISTS client (
    mac            TEXT PRIMARY KEY,
    randomized     INTEGER NOT NULL,
    manufacturer   TEXT,
    first_seen_utc REAL, last_seen_utc REAL
);

CREATE TABLE IF NOT EXISTS client_session (
    session_id   INTEGER NOT NULL REFERENCES session(id),
    mac          TEXT NOT NULL REFERENCES client(mac),
    assoc_bssid  TEXT,                           -- NULL when not associated
    best_power   INTEGER, packets INTEGER,
    first_seen_utc REAL, last_seen_utc REAL,
    PRIMARY KEY (session_id, mac)
);

CREATE TABLE IF NOT EXISTS probe (
    session_id INTEGER NOT NULL REFERENCES session(id),
    mac        TEXT NOT NULL,
    essid      TEXT NOT NULL,
    PRIMARY KEY (session_id, mac, essid)
);

-- Every timestamped sighting from log.csv, positioned from the trusted track
CREATE TABLE IF NOT EXISTS sighting (
    id           INTEGER PRIMARY KEY,
    session_id   INTEGER NOT NULL REFERENCES session(id),
    run_id       INTEGER NOT NULL REFERENCES run(id),
    t_utc        REAL NOT NULL,
    kind         TEXT NOT NULL,                  -- ap|client
    mac          TEXT NOT NULL,
    essid        TEXT, power INTEGER, security TEXT,
    lat REAL, lon REAL,
    pos_source   TEXT NOT NULL,                  -- track|none (interpolated: future option)
    pos_dt_s     REAL,                           -- seconds to the nearest track fix
    pos_err_m    REAL,                           -- estimated error radius (interp only)
    airodump_gps_lag_s REAL                      -- diagnostic only: how stale airodump's own fix was
);
CREATE INDEX IF NOT EXISTS sighting_mac ON sighting(mac);
CREATE INDEX IF NOT EXISTS sighting_session_t ON sighting(session_id, t_utc);

-- No seeded rows: rows come from the local self_aps.txt, D-712.
CREATE TABLE IF NOT EXISTS self_ap_allowlist (essid TEXT PRIMARY KEY);

-- Schema contract version, read by cli.py::check_schema_version BEFORE any ingest (D-21).
-- Bump this number whenever a table, column or constraint above changes. It matters because
-- the `IF NOT EXISTS` above (D-19) means `executescript` SKIPS a table that already exists:
-- a later phase adding a column would leave an existing database silently half-populated at
-- the old shape. Bumping this stamp is how such a change announces itself to the CLI's guard.
-- The stamp fires on every ingest_session call (harmless: it re-stamps the same value), so it
-- can never DETECT a downgrade itself -- only the CLI's pre-read, taken before the engine runs.
PRAGMA user_version = 1;
