"""D-37: pin the validated engine's stage code by content hash.

ENG-01 prohibits changing the engine's stage order or positioning logic. That
prohibition used to be checkable by diffing against the `engine-baseline` git
tag (SHA `2b4d1a7`), but both were DESTROYED when history was re-rooted during
the CR-01 security remediation — the tag ref is gone and every pre-purge SHA in
the phase-01 records is dangling. There is no reference commit left to diff
against, so **the hashes recorded below ARE the baseline now.**

Nothing else guards these files. `pyproject.toml:25` lists three of them in
ruff's `extend-exclude`, and the fourth is SQL, which no linter in this project
reads at all. If this test does not catch a change here, nothing does.

Two tests, because one is not enough:

* `test_engine_stage_code_is_frozen` detects ANY byte change to the four files.
* `test_schema_accumulation_contract_is_intact` asserts the D-19 / D-21
  accumulation contract is still textually present in `engine/schema.sql`. A
  hash pin alone can be defeated in one line — paste a new hash and the gate
  reports green over a reverted contract (T-02-10). The second test has no hash
  to paste.
"""

import pathlib
import re

from engine.ingest import sha256

REPO = pathlib.Path(__file__).resolve().parent.parent

SCHEMA = REPO / "engine" / "schema.sql"

FLAGS = re.MULTILINE | re.IGNORECASE
GUARD = re.compile(r"IF\s+NOT\s+EXISTS", re.IGNORECASE)

# Recorded 2026-09-27, AFTER every approved phase-02 engine edit had landed. The
# baseline therefore INCLUDES, and must not be read as predating:
#   D-25  `session_key_for` extracted from ingest.py's main() so the CLI can
#         compute a session key without running a pass  (plan 02-01)
#   D-38  the dead `norm()` helper deleted, leaving the inline filename-variant
#         `replace` as the single visible answer                (plan 02-01)
#   D-41  `__main__` guards in ingest.py and interpolate.py: a bare invocation
#         prints usage and exits 2 instead of raising IndexError (plan 02-01)
#   D-19  schema.sql made idempotent — `IF NOT EXISTS` on all 13 DDL statements
#         and `INSERT OR IGNORE` on the self-AP allowlist seed    (plan 02-03)
#   D-21  the tail `PRAGMA user_version = 1` schema stamp         (plan 02-03)
#
# REVISED 2026-09-27 (later the same day, plan 02-10) -- ONE hash changed:
#   D-41  second half. The first half guarded a missing `<db>` POSITIONAL only, so
#         `interpolate.py`'s `__main__` option parser still did
#         `args[args.index(flag)+1]` with no bounds check and `type(d)(...)` with no
#         validation: `--max-gap` with no value raised `IndexError` -- the exact
#         failure D-41 records as replaced -- and `--max-gap nan` was ACCEPTED,
#         silently disabling the gate it names (WR-03, T-02-14, T-02-31). `opt` now
#         bounds-checks the value slot and refuses a non-numeric, non-finite or
#         non-positive threshold at exit 2, so the module entry point and the `prowl`
#         console script reject the identical gate-disabling value set.
#         This is an APPROVED revision, not a green-wash. The edit is confined to the
#         `if __name__=='__main__':` argv plumbing -- a single `git diff -U0` hunk
#         beginning inside that block -- and D-41 establishes explicitly that a guard
#         there is NOT an ENG-01 prohibition conflict: it is the original script's
#         argv handling, not stage order or positioning logic. `engine/ingest.py`,
#         `engine/oui.py` and `engine/schema.sql` are untouched by plan 02-10 and
#         their hashes below are byte-identical to the 2026-09-27 baseline. The
#         behaviour is pinned independently of this hash by
#         `tests/test_guardrails.py -k "dash_m_interpolate or threshold_validation_agrees"`,
#         so reverting the code and re-pasting the old hash turns those tests red.
#
# REVISED 2026-09-27 (later the same day, quick task 260927-qni) -- ONE hash changed:
#   OT-01 under D-41. `02-SECURITY.md`'s one open finding: the D-40 / T-02-23 / T-01-02-AR-01
#         glob mitigations live in `cli.py` and are reachable only through `cmd_ingest`, so
#         `ingest.py`'s `__main__` -- shipped in this phase and recommended by
#         docs/developer.md#running-the-engine-directly -- reached the six `glob.glob` discovery sinks with NEITHER operand
#         validated. Reproduced before the fix: a populated sibling `decoyA` beside an empty
#         literal `decoy[A]` gave exit 0 with ten `source_file` rows read out of the sibling
#         under the requested identity, and `<dir>/decoyA '*'` gave exit 0 with a row whose
#         `session_key` belonged to another session. BOTH argv operands are now validated
#         before `ingest_session`: `folder` against the `_UNSAFE_FOLDER` class (`*`, `?`, `[`,
#         NUL -- deliberately NOT the name class, because a folder is a PATH), and `name`
#         against the WHOLE `validate_session_name` rule (empty, `*?[]/\`+NUL, `os.sep` /
#         `os.altsep`, `.`, `..`, leading `-`). Both refuse at exit 2 with a cause on stderr.
#   NOT validated, and declared rather than discovered -- residual OT-01-R, disposition
#         `accept`: `python -m engine.ingest` still performs NO identity reconciliation, so a
#         folder whose `.meta` declares a `session_id` belonging to a DIFFERENT session still
#         ingests under that declared identity through this path. Mirroring
#         `reconcile_session_identity` would mean calling `session_key_for`, which opens and
#         parses a `.meta` off disk and then applies capture-data policy -- that is outside
#         D-41's sanction, which covers the original script's ARGV PLUMBING, and importing it
#         would widen the freeze exemption from "argv handling" to "session identity policy".
#   ONE recorded boundary, measured not predicted: an EMPTY `name`. It is refused here
#         (a mandatory positional) and ACCEPTED by `prowl ingest` (an optional flag, where
#         `--name ''` reads as absent and the name is derived from the folder). Module 2,
#         console script 0. A positional-vs-flag difference, not a rule difference, so the
#         empty string is excluded from the parity set and pinned module-side only.
#         Strictly narrower than OT-01 as found (the glob-redirection harm is closed) and it
#         carries no `--replace`, so no delete can follow it. Spec sec 4 / sec 6 are the
#         binding reason.
#         This is an APPROVED revision, not a green-wash. The edit is confined to the
#         `if __name__=='__main__':` argv plumbing -- a single `git diff -U0` hunk,
#         `@@ -262,0 +263,41 @@`, beginning inside that block, with no import added (line 7
#         untouched), `session_key_for` (54-57) untouched and the unguarded `epoch()` (161,
#         T-02-39) untouched. `engine/interpolate.py`, `engine/oui.py` and `engine/schema.sql`
#         are untouched by this task and their hashes below are byte-identical to the
#         2026-09-27 baseline. The behaviour is pinned independently of this hash by
#         `tests/test_guardrails.py -k "module_operand or operand_validation_agrees"`, so
#         reverting the code and re-pasting the old hash turns those tests red.
# Recompute with the reader this test uses, never a second hashing loop:
#   .venv/bin/python -c "from engine.ingest import sha256; print(sha256('engine/ingest.py'))"
FROZEN = {
    # REVISED 2026-09-27 under D-41 for OT-01 (quick task 260927-qni); see the block above.
    "engine/ingest.py": "1e949a75d0ed26bf045fbf82e1581269c89d98ac8e09e926ddb5cc5be2504ffc",
    # REVISED 2026-09-27 under D-41 (plan 02-10); see the block above.
    "engine/interpolate.py": "ea4d5ffb368442905ec997d568b582b667a7108b7b3d6c47b5d8129c21fe72aa",
    "engine/oui.py": "1a934a00cbe6f830cb276e32795a12e4a56d5cd5ac10cd681d4d362febf1bb64",
    # Pinned because its content now CARRIES the accumulation contract, and
    # because SQL is never linted here.
    # RE-PINNED 2026-12-06 (operator-approved) under D-712, D-777, D-778 (plan 30-14): the self-AP seed INSERT removed (rows come from the local self_aps.txt) and the reference drive's name and stamp removed from three comments; the table DDL and PRAGMA user_version are unchanged.
    "engine/schema.sql": "1c5f7304bc6ba866f64ba3a7a30cf65cd992434c471dd4800349fe76676808c3",
    # PINNED 2026-10-16 under KIS-01 (plan 23-12): staged Kismet module (opener D-544,
    # reader, mappers, writer) pinned after the drive-c count gate, the 443-BSSID
    # security overlap and the KIS-11 identical-rows test passed; any edit needs an
    # approved hash bump.
    # RE-PINNED 2026-10-16 (operator-approved) after the phase 23 code-review fixes
    # CR-01 and WR-01..WR-04 (23-REVIEW.md); the count gates passed first.
    # RE-PINNED 2026-10-17 (operator-approved) under D-588 / D-589 / D-592 (plan 24-21): read-only kismet side-schema check before the --replace snapshot (IN-03) and the v1.1 phantom refusal by suffix, basename and size, re-checked inside the write transaction (IN-08); the drive-c count gate passed first.
    # RE-PINNED 2026-10-18 (operator-approved) under D-603 (BE-WR-02, refines D-600; plan 24-24): find_kismet_phantom also requires zero run rows, prowl doctor's signature, so a v1.1 airodump session with a stray .kismet never blocks a Kismet ingest; the drive-c count gate passed first.
    # RE-PINNED 2026-10-19 (operator-approved) under D-612 / D-613 (plan 25-05): per-AP MFP flags, per-device location box and the session's alerts (no alert text) extracted; side schema v3 with an in-transaction v2 migration on the write path; kismet_alert in DELETE_ORDER; the drive-c count gate passed first.
    "engine/kismet.py": "609c27906e326c8496a61e321d877329c5f575988a8f12131e8cf250548e1520",
}


def test_engine_stage_code_is_frozen():
    """Every pinned engine file is byte-identical to the recorded baseline.

    `engine.ingest.sha256` is reused deliberately rather than a second digest
    loop written here: it reads in binary mode, chunked at 1 MiB, and it is the
    same reader `tests/conftest.py` hashes fixture bytes with. Sharing one
    reader is why a
    CRLF difference between platforms can never make the recording and the
    assertion disagree (T-02-21).
    """
    for rel, expected in FROZEN.items():
        actual = sha256(REPO / rel)
        assert actual == expected, (
            f"\n{rel} has changed.\n"
            f"  recorded: {expected}\n"
            f"  actual:   {actual}\n\n"
            "If you did NOT intend to change this file, revert it -- it is validated\n"
            "engine code under the ENG-01 byte-freeze, it is excluded from ruff, and a\n"
            "change here can silently alter positioning while every published count\n"
            "still looks right.\n\n"
            "If the change WAS reviewed and approved, update the hash in THIS commit\n"
            "and cite the approving decision ID in the commit message, so the next\n"
            "reader can tell an approved revision from an accident.\n\n"
            "NEVER update a hash merely to turn this test green."
        )


def _schema_code_lines():
    """`schema.sql` with its `--` comment lines removed.

    Every table in the file carries a `--` comment above it, several of which
    quote the DDL they describe. Counting DDL without filtering comments first
    would let the file's own prose satisfy the count -- a self-invalidating
    gate. Blank lines go too, so the counts below are over statements only.
    """
    lines = SCHEMA.read_text(encoding="utf-8").splitlines()
    return [
        line for line in lines if line.strip() and not line.lstrip().startswith("--")
    ]


def test_schema_accumulation_contract_is_intact():
    """The D-19 / D-21 accumulation contract is still textually in schema.sql.

    This is T-02-10's mitigation. The hash pin above can be defeated by pasting
    a new value, which would leave a reverted contract reporting green -- so the
    contract is asserted here directly, by content, with no hash to update. To
    silence this test you have to restore the behaviour it names.

    Reverting any of these breaks a second ingest into an existing database:
    without `IF NOT EXISTS` the schema re-apply raises `table session already
    exists`, and without the `user_version` stamp `cli.py::check_schema_version`
    cannot tell a future schema revision from a fresh file.

    The schema seeds no rows into `self_ap_allowlist` (D-712): the table is
    created empty and its rows come from the local, gitignored `self_aps.txt`.
    A reintroduced `INSERT` into that table fails here, so no self-AP name can
    ship inside the engine again.
    """
    code = "\n".join(_schema_code_lines())

    assert "PRAGMA user_version = 1" in code, (
        "engine/schema.sql no longer stamps `PRAGMA user_version = 1` (D-21).\n"
        "cli.py::check_schema_version reads this stamp to refuse a database\n"
        "written by a schema revision it does not know; without it, a newer\n"
        "database is silently appended to at the old shape (T-02-08)."
    )

    seed_re = re.compile(r"\bINSERT\b[^;]*\bself_ap_allowlist\b", re.IGNORECASE)
    planted = "-".join(map(str.title, ("not", "a", "seed")))
    assert seed_re.search(f"INSERT OR IGNORE INTO self_ap_allowlist VALUES ('{planted}');"), (
        "planted control: the seed pattern no longer matches a seeding INSERT"
    )
    seeds = seed_re.findall(code)
    assert not seeds, (
        f"engine/schema.sql inserts into self_ap_allowlist ({len(seeds)} statement(s)).\n"
        "The schema seeds no self-AP names (D-712): the rows come from the local,\n"
        "gitignored self_aps.txt through cli.load_self_aps, never from the engine."
    )
    assert re.search(
        r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+self_ap_allowlist\b", code, re.IGNORECASE
    ), "engine/schema.sql no longer creates self_ap_allowlist IF NOT EXISTS (D-19, D-712)."

    tables = re.findall(r"^\s*CREATE\s+TABLE\b.*$", code, FLAGS)
    guarded_tables = [t for t in tables if GUARD.search(t)]
    assert len(tables) == 11 and len(guarded_tables) == 11, (
        f"expected 11 CREATE TABLE statements, all IF NOT EXISTS; found "
        f"{len(tables)} statements of which {len(guarded_tables)} are guarded.\n"
        "If a table was legitimately added or removed, update this count in the\n"
        "same commit -- but every CREATE TABLE must stay IF NOT EXISTS (D-19),\n"
        "or a second ingest into an existing database fails with\n"
        "`table ... already exists`.\n"
        f"unguarded: {[t.strip() for t in tables if t not in guarded_tables]}"
    )

    indexes = re.findall(r"^\s*CREATE\s+INDEX\b.*$", code, FLAGS)
    guarded_indexes = [i for i in indexes if GUARD.search(i)]
    assert len(indexes) == 2 and len(guarded_indexes) == 2, (
        f"expected 2 CREATE INDEX statements, both IF NOT EXISTS; found "
        f"{len(indexes)} statements of which {len(guarded_indexes)} are guarded.\n"
        "See the CREATE TABLE message above -- same rule, same reason (D-19).\n"
        f"unguarded: {[i.strip() for i in indexes if i not in guarded_indexes]}"
    )
