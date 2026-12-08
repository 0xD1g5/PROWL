"""FE-CR-01 / FE-WR-03: a no-route Kismet session is placed natively; no view treats it as having positioned nothing. Counts only; never a MAC, ESSID or coordinate."""

import pathlib
import sqlite3

from conftest import (
    build_session_folder_without_track,
    build_synthetic_folder,
    seed_kismet_v2_row,
)

import engine
from backend import queries

# --- FE-CR-01: the By-state card -------------------------------------------------------


# --- FE-WR-03 / D-605: the summary's trackless count is airodump-only ------------------


def test_trackless_count_skips_the_kismet_session(tmp_path):
    """One tracked airodump, one trackless airodump, one seeded Kismet run: exactly 1."""
    dest = pathlib.Path(tmp_path)
    db = dest / "three.db"
    engine.ingest_session(str(db), str(build_synthetic_folder(dest / "synth")), "synth")
    notrack = build_session_folder_without_track(dest / "notrack")
    engine.ingest_session(str(db), str(notrack), "notrack")
    seed_kismet_v2_row(str(db), "seeded-1.kismet", 4096, "seeded-kismet", "0" * 64)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        tracks = [t for (t,) in con.execute("SELECT has_track FROM session ORDER BY id")]
    finally:
        con.close()
    assert tracks == [1, 0, 0], tracks
    assert sorted(queries.session_families(str(db)).values()) == [
        "airodump",
        "airodump",
        "kismet",
    ]
    out = queries.summary(str(db))
    assert (out["sessions"], out["sessions_without_track"]) == (3, 1)
