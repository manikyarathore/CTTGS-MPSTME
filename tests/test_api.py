"""End to end through HTTP: login, upload, check, generate, view, move, export, roles."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import SAMPLE


@pytest.fixture(scope="module")
def client():
    from app import config
    config.reload()
    from app.main import create_app
    with TestClient(create_app()) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "testpass1"})
        assert r.status_code == 200
        c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        yield c


def wait(client, rid):
    for _ in range(400):
        j = client.get(f"/api/jobs/{rid}").json()
        if j["status"] in ("done", "failed", "cancelled"):
            return j
        time.sleep(1)
    return j


def test_requires_login():
    from app.main import create_app
    with TestClient(create_app()) as c:
        assert c.get("/api/files").status_code == 401


def test_full_pipeline(client):
    files = [("files", (p.name, p.read_bytes())) for p in sorted(SAMPLE.glob("*.xlsx"))]
    r = client.post("/api/upload", files=files).json()
    assert r["errors"] == [] and r["missing"] == []
    v = client.get("/api/validation-report").json()
    assert v["ok"] and v["summary"]["sessions"] > 900
    assert client.put("/api/divisions/CSBS S5", json={"size": 62}).status_code == 200
    run = client.post("/api/generate", json={"time_limit": 90}).json()
    j = wait(client, run["id"])
    assert j["status"] == "done", j
    assert all(x["result"] == "PASS" for x in j["rules"])
    ent = client.get(f"/api/runs/{run['id']}/entities").json()
    div = next(d for d in ent["class"] if d["name"] == "CSBS S5 Div A")
    assert div["size"] == 62
    view = client.get("/api/timetable/class", params={"key": div["id"]}).json()
    th = [i for i in view["items"] if i["type"] == "TH" and not i["elective"]]
    a, b = th[0], th[1]
    # move b onto a's slot -> clash reported, saved, then move back -> clean
    day = view["days"][a["day"]]
    r = client.patch(f"/api/placement/{run['id']}/{b['sid']}", json={"day": day, "hour": 8 + a["start"]}).json()
    assert not r["ok"] and "student clash" in r["conflicts"]
    r = client.patch(f"/api/placement/{run['id']}/{b['sid']}",
                     json={"day": view["days"][b["day"]], "hour": 8 + b["start"], "locked": False}).json()
    assert client.get("/api/conflicts").json()["violations"] == [] or r["ok"]
    z = client.get("/api/export", params={"kind": "all"})
    assert z.status_code == 200 and z.content[:2] == b"PK"
    x = client.get("/api/export", params={"kind": "faculty"})
    assert x.status_code == 200 and len(x.content) > 10000


def test_roles(client):
    client.post("/api/users", json={"username": "fac1", "password": "facpass1", "role": "faculty"})
    from app.main import create_app
    with TestClient(create_app()) as c2:
        tok = c2.post("/api/auth/login", json={"username": "fac1", "password": "facpass1"}).json()["access_token"]
        h = {"Authorization": "Bearer " + tok}
        assert c2.post("/api/generate", headers=h, json={}).status_code == 403
        assert c2.get("/api/runs", headers=h).status_code == 200


def test_validation_and_edits(client):
    # bad settings refused
    r = client.put("/api/settings", json={"days": "Mon"})
    assert r.status_code == 400 and "days" in r.json()["detail"]
    # override typo refused with suggestion, force accepted
    r = client.put("/api/faculty/Sanjay Desmukh", json={"unavailable": [["Mon", 8]]})
    assert r.status_code == 400 and "Sanjay Deshmukh" in r.json()["detail"]
    assert client.put("/api/faculty/Sanjay Desmukh?force=true", json={}).status_code == 200
    client.delete("/api/overrides/faculty/Sanjay Desmukh")
    run = client.get("/api/runs").json()[0]
    rid = run["id"]
    sess = client.get("/api/sessions", params={"run_id": rid}).json()
    th = next(s for s in sess if s["kind"] == "TH")
    lab = next(s for s in sess if s["kind"] == "LAB")
    # impossible moves refused
    assert client.patch(f"/api/placement/{rid}/{th['sid']}", json={"hour": 25}).status_code == 400
    assert client.patch(f"/api/placement/{rid}/{th['sid']}", json={"day": "Sun"}).status_code == 400
    assert client.patch(f"/api/placement/{rid}/{th['sid']}", json={"room": "XYZ"}).status_code == 400
    assert client.patch(f"/api/placement/{rid}/{lab['sid']}", json={"hour": 9}).status_code == 400
    assert client.patch(f"/api/placement/{rid}/{lab['sid']}", json={"room": "E.CR.105"}).status_code == 400
    # a valid move, then undo restores it
    before = (th["day"], th["hour"], th["room"])
    r = client.patch(f"/api/placement/{rid}/{th['sid']}", json={"day": "Sat", "hour": 8})
    assert r.status_code == 200
    h = client.get(f"/api/runs/{rid}/history").json()
    assert h and h[0]["sid"] == th["sid"] and h[0]["user"] == "admin"
    assert client.post(f"/api/runs/{rid}/undo").status_code == 200
    s2 = next(s for s in client.get("/api/sessions", params={"run_id": rid}).json() if s["sid"] == th["sid"])
    assert (s2["day"], s2["hour"], s2["room"]) == before and not s2["locked"]


def test_links_and_calendar(client):
    tok = client.headers["Authorization"][7:]
    assert client.get("/api/export", params={"kind": "report", "token": tok},
                      headers={"Authorization": ""}).status_code == 401
    dt = client.post("/api/download-token").json()["token"]
    r = client.get("/api/export", params={"kind": "report", "token": dt}, headers={"Authorization": ""})
    assert r.status_code == 200
    assert client.get("/api/files", params={"token": dt}, headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/ical", params={"kind": "faculty", "key": "Sanjay Deshmukh"}).status_code == 400
    client.put("/api/settings", json={"term_start": "2026-07-20"})
    r = client.get("/api/ical", params={"kind": "faculty", "key": "Sanjay Deshmukh"})
    assert r.status_code == 200 and r.text.count("BEGIN:VEVENT") > 5 and "RRULE:FREQ=WEEKLY" in r.text


def test_resolve_locked_by_key_after_data_change(client):
    rid = client.get("/api/runs").json()[0]["id"]
    sess = client.get("/api/sessions", params={"run_id": rid}).json()
    th = next(s for s in sess if s["kind"] == "TH" and s["prog"] == "CSBS" and s["sem"] == 5 and not s["elective"])
    client.patch(f"/api/placement/{rid}/{th['sid']}", json={"day": "Sat", "hour": 9})
    client.put("/api/divisions/B Tech S1", json={"n_div": 3})          # shifts session numbers
    new = client.post(f"/api/runs/{rid}/resolve", json={"time_limit": 90}).json()
    j = wait(client, new["id"])
    assert j["status"] == "done", j
    s2 = next(s for s in client.get("/api/sessions", params={"run_id": new["id"]}).json() if s["skey"] == th["skey"])
    assert (s2["day"], s2["hour"], s2["locked"]) == ("Sat", 9, True)
    assert j["stats"]["moved_from_previous"] < 400
    client.delete("/api/overrides/divisions/B Tech S1")


def test_cancel_keeps_best(client):
    run = client.post("/api/generate", json={"time_limit": 600}).json()
    for _ in range(120):
        st = client.get(f"/api/jobs/{run['id']}").json()["stage"]
        if st.startswith("solution"):
            break
        time.sleep(1)
    assert client.post(f"/api/runs/{run['id']}/cancel").status_code == 200
    j = wait(client, run["id"])
    assert j["status"] == "done" and j["stats"].get("stopped_early")
    # deleting a run removes its folder
    from app import config
    assert (config.cfg.home / "runs" / str(run["id"])).exists()
    client.delete(f"/api/runs/{run['id']}")
    assert not (config.cfg.home / "runs" / str(run["id"])).exists()


def test_failed_run_has_diagnosis(client):
    client.put("/api/settings", json={"faculty_max_hours_per_day": 2, "diagnose_seconds": 5})
    run = client.post("/api/generate", json={"time_limit": 20}).json()
    j = wait(client, run["id"])
    client.post("/api/settings/reset")
    assert j["status"] == "failed"
    assert any("usable hours" in p for p in j["problems"])


def test_login_throttle():
    from app.main import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app()) as c:
        codes = [c.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code
                 for _ in range(10)]
        assert 429 in codes


def test_lock_whole_class_then_resolve_the_rest(client):
    rid = next(r["id"] for r in client.get("/api/runs").json() if r["status"] == "done")
    sess = client.get("/api/sessions", params={"run_id": rid}).json()
    mine = [s for s in sess if s["prog"] == "CSBS" and s["sem"] == 5]
    r = client.post(f"/api/runs/{rid}/lock", json={"sids": [s["sid"] for s in mine], "locked": True}).json()
    assert r["changed"] >= 0
    sess = client.get("/api/sessions", params={"run_id": rid}).json()
    assert all(s["locked"] for s in sess if s["prog"] == "CSBS" and s["sem"] == 5)
    r = client.post(f"/api/runs/{rid}/lock", json={"sids": [s["sid"] for s in mine], "locked": False}).json()
    assert r["changed"] == len(mine)
