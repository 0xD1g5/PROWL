"""BE-WR-05: the CLI and the API report the same DB-wide tiers on a mixed database.

After an airodump ingest into a database that also holds a Kismet session, the
engine's DB-wide ``sightings`` counts every row, native ones included, while its
track / interp / none tiers do not. ``cmd_ingest`` added the DB-wide native tier;
``POST /ingest`` never did, so its tiers stopped adding up to ``sightings``. That is
the two-surface drift 03-07's single-partition rule forbids: ``cli.split_scopes`` is
the one partition, so the native addition now lives there and both surfaces route
through it.

An airodump-only database carries no native key on either surface (24-04: the keys
appear only when native > 0), which the ref-drive key-equality tests pin unedited.

The mixed database is a sqlite backup of the session-scoped ``drive_c`` database (the
real drive-c Kismet ingest), taken twice so the CLI and the API each ingest the
same synthetic airodump folder into their own copy. No MAC literal appears here.
"""


import pytest

import cli

INGEST = {"session_key": "s", "locally_admin_aps": 0}
INTERP = {"sightings": 10, "track": 3}
NATIVE_KEYS = {"native", "pct_native"}


# --- the one owner: cli.split_scopes ---------------------------------------------


def test_split_scopes_adds_a_nonzero_native_tier():
    _, db_totals = cli.split_scopes(dict(INGEST), dict(INTERP), (7, 1.5))
    assert db_totals["native"] == 7
    assert db_totals["pct_native"] == 1.5


@pytest.mark.parametrize(
    ("interp", "native_totals"),
    [(INTERP, (0, 0.0)), (INTERP, None), (None, (7, 1.5))],
    ids=["zero", "none", "no-interpolation"],
)
def test_split_scopes_adds_no_native_key_otherwise(interp, native_totals):
    _, db_totals = cli.split_scopes(
        dict(INGEST), None if interp is None else dict(interp), native_totals
    )
    assert not NATIVE_KEYS & set(db_totals), sorted(db_totals)


def test_split_scopes_two_positional_call_adds_nothing():
    _, db_totals = cli.split_scopes(dict(INGEST), dict(INTERP))
    assert not NATIVE_KEYS & set(db_totals)


# --- the API's schema: present when given, absent (never null) otherwise ----------


# --- the real agreement, on a mixed database --------------------------------------
