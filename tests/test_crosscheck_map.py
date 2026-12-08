"""26-07 (XCK-03, XCK-04): the radius basis on map / compare / query rows, and the route
map's outlier connector members.

drive-c figures are read from the database, never re-typed. No MAC literal appears here;
addresses come from ``c.kismet_mac`` or from the database.
"""

import sqlite3
import sys

import pytest

from backend import app as backend_app
from backend import field_state, queries
from engine.interpolate import hav

sys.path.insert(0, "tests")
import conftest as c

T0 = c.KISMET_SYNTH_T0
LAT, LON = c.SYNTHETIC_LAT, c.SYNTHETIC_LON
DPM_E = 1e-4 / hav(LAT, LON, LAT, LON + 1e-4)  # degrees of lon per metre east
DPM_N = 1e-4 / hav(LAT, LON, LAT + 1e-4, LON)  # degrees of lat per metre north


def _open(db):
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def _sid(db):
    con = _open(db)
    try:
        return con.execute("SELECT id FROM session ORDER BY id LIMIT 1").fetchone()[0]
    finally:
        con.close()


def _ap(i, k, north_m=0.0):
    t = T0 + k
    peak = (LAT + north_m * DPM_N, LON + 10.0 * k * DPM_E, 3, t)
    dev = c.kismet_device(
        c.kismet_mac(i), "Wi-Fi AP", first_time=T0, last_time=T0 + 100, peak=peak
    )
    return {"dev": dev, "_peak": (peak[1], peak[0]), "_mac": c.kismet_mac(i), "_t": t}


def _track():
    return [(T0 + k, LAT, LON + 10.0 * k * DPM_E, 10.0) for k in range(120)]


def _ingest(tmp_path, devices):
    # A located native packet at each peak, so the native sighting box (D-591) reaches the
    # planted AP exactly as a real capture's does.
    packets = []
    for d in devices:
        lon, lat = d["_peak"]
        packets.append(c.kismet_packet(d["_mac"], d["_t"], lat=lat, lon=lon))
    folder = c.build_kismet_capture_folder(
        tmp_path / "f", manifest=False, devices=[d["dev"] for d in devices],
        packets=packets, gps_fixes=_track()
    )
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    return db


def _synthetic(tmp_path_factory, name, north_m):
    tmp_path = tmp_path_factory.mktemp(name)
    devices = [_ap(1, 10), _ap(2, 20), _ap(3, 30), _ap(4, 40, north_m=north_m)]
    return {"db": _ingest(tmp_path, devices), "plant": c.kismet_mac(4), "tmp": tmp_path}


@pytest.fixture(scope="module")
def plant20(tmp_path_factory):
    return _synthetic(tmp_path_factory, "map_plant20", 20.0)


@pytest.fixture(scope="module")
def plant9(tmp_path_factory):
    return _synthetic(tmp_path_factory, "map_plant9", 9.0)


def _map(db, tmp_path):
    sid = _sid(db)
    with c.client_over(db, tmp_path) as client:
        resp = client.get(f"/sessions/{sid}/map")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _aps(body):
    return [f for f in body["features"] if f["properties"]["kind"] == "ap"]


# --- drive-c: native dots carry the basis, no outliers -------------------------------------


# --- synthetic Kismet: the planted outlier ----------------------------------------------


def test_planted_20m_ap_is_the_one_outlier(plant20):
    body = _map(plant20["db"], plant20["tmp"] / "client")
    assert body["position_check_state"] == {"state": "value", "reason": None}
    assert body["position_outlier_count"] == 1
    (outlier,) = body["position_outliers"]
    assert set(outlier) == {"from", "to", "residual_m"}
    assert abs(outlier["residual_m"] - 20.0) < 0.05
    planted = next(f for f in _aps(body) if f["properties"]["bssid"] == plant20["plant"])
    assert outlier["from"] == planted["geometry"]["coordinates"]
    con = _open(plant20["db"])
    try:
        tracks = {
            (lon, lat) for lat, lon in con.execute("SELECT lat, lon FROM gps_fix")
        }
    finally:
        con.close()
    assert tuple(outlier["to"]) in tracks
    assert planted["properties"]["err_basis"] == field_state.value("tested")
    assert abs(planted["properties"]["err_m"] - 20.0) < 0.05


def test_planted_9m_ap_is_not_an_outlier(plant9):
    body = _map(plant9["db"], plant9["tmp"] / "client")
    assert body["position_outlier_count"] == 0
    assert body["position_outliers"] == []


@pytest.mark.parametrize("residual, count", [(10.0, 0), (10.01, 1)])
def test_the_outlier_boundary_is_strictly_greater_than_ten(plant9, tmp_path, residual, count):
    db = tmp_path / "b.db"
    src = sqlite3.connect(plant9["db"])
    dst = sqlite3.connect(db)
    src.backup(dst)
    src.close()
    with dst:
        dst.execute(
            "UPDATE position_check SET residual_m = ? WHERE mac = ?",
            (residual, plant9["plant"]),
        )
    dst.close()
    body = _map(db, tmp_path / "client")
    assert body["position_outlier_count"] == count
    assert len(body["position_outliers"]) == count


def test_outlier_entries_carry_no_mac(plant20):
    body = _map(plant20["db"], plant20["tmp"] / "client")
    assert plant20["plant"] not in str(body["position_outliers"])


def _patched(monkeypatch, mutate):
    real = queries.map_features

    def wrapper(db, session_id):
        data = real(db, session_id)
        mutate(data)
        return data

    monkeypatch.setattr(queries, "map_features", wrapper)


@pytest.mark.parametrize("end", ["from", "to"])
def test_an_out_of_box_outlier_end_fails_like_a_feature(plant20, monkeypatch, end):
    def mutate(data):
        data["position_outliers"][0][end] = [LON + 5.0, LAT + 5.0]

    _patched(monkeypatch, mutate)
    sid = _sid(plant20["db"])
    with c.client_over(plant20["db"], plant20["tmp"] / "client") as client:
        resp = client.get(f"/sessions/{sid}/map")
    assert resp.status_code == 500
    assert "position_outliers" in resp.text


def test_an_out_of_domain_outlier_end_fails(plant20, monkeypatch):
    def mutate(data):
        data["position_outliers"][0]["to"] = [LON, 91.0]

    _patched(monkeypatch, mutate)
    sid = _sid(plant20["db"])
    with c.client_over(plant20["db"], plant20["tmp"] / "client") as client:
        resp = client.get(f"/sessions/{sid}/map")
    assert resp.status_code == 500


def test_the_error_names_the_condition_never_the_coordinate():
    err = backend_app.CoordinateOrderError(0, "x", outlier=True)
    assert "position_outliers" in str(err)


# --- Task 2: compare observations, compare map, query rows ------------------------------
