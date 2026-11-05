"""v1.4: complete sample data, the 2-hour extra-load limit, availability sheet, class strengths,
partial re-solve, publish + email, backups, curriculum edits."""
import time

import pytest
from fastapi.testclient import TestClient

from app.engine import sessions
from app.engine.settings import Overrides, Settings
from conftest import ORIGINAL, SAMPLE


# ----------------------------------------------------------------------------- engine
def test_sample_data_is_complete(inputs):
    for term in ("ODD", "EVEN"):
        b = sessions.build(inputs, Settings(term=term))
        assert sum(s.dur for s in b.sessions if s.tba) == 0, term
        assert b.overloaded() == [], term
        assert all(mx is not None for f, d, mx, ex, h in b.load_report())
        assert not [r for r in b.report if r[0] in ("warn", "error")], [r for r in b.report if r[0] != "info"]


def test_extra_load_limit_in_original_data(original):
    b = sessions.build(original, Settings(term="ODD"))
    over = b.overloaded()
    assert over and all(h > mx + 2 for f, mx, h, allowed in over)
    assert any(r[0] == "error" and "extra" in r[2] for r in b.report)
    # a looser limit lets the same data through
    assert len(sessions.build(original, Settings(term="ODD", max_extra_load=20)).overloaded()) == 0


def test_class_strength_and_availability_sheets(inputs):
    b = sessions.build(inputs, Settings())
    sizes = {c.size for c in b.cohorts.values()}
    assert len(sizes) > 3                                             # real strengths, not one default
    un = b.faculty_unavailable()
    assert len(un["Prof. Sample Alpha"]) == len(b.cfg.days)           # 17:00-18:00 every day
    sat = b.cfg.days.index("Sat")
    assert any(len([1 for d, t in v if d == sat]) == b.cfg.slots for v in un.values())   # a whole Saturday
    # a fix made in the app replaces the sheet's entries for that person
    b2 = sessions.build(inputs, Settings(), Overrides(faculty={"Prof. Sample Alpha": {"unavailable": [["Mon", 9]]}}))
    assert b2.faculty_unavailable()["Prof. Sample Alpha"] == {(0, 1)}


def test_availability_time_formats():
    from app.engine.ingest import _clock
    import datetime
    assert [_clock(x) for x in (9, "9", "09:00", "2 pm", "2:30 PM", "12 am", datetime.time(14), 0.5, "", None)] == \
        [9, 9, 9, 14, 14, 0, 14, 12, None, None]


# ----------------------------------------------------------------------------- API
@pytest.fixture(scope="module")
def client():
    from app import config
    config.reload()
    from app.main import create_app
    from app.services import auth
    auth._fails.clear()                       # the throttle test leaves the test client's address locked out
    with TestClient(create_app()) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "testpass1"})
        c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        files = [("files", (p.name, p.read_bytes())) for p in sorted(SAMPLE.glob("*.xlsx"))]
        up = c.post("/api/upload", files=files).json()
        assert up["errors"] == [] and up["missing"] == []
        assert {f["kind"] for f in up["active"]} == {"rooms", "labs", "load", "availability"}
        yield c


def wait(c, rid, statuses=("done", "failed", "cancelled")):
    for _ in range(600):
        j = c.get(f"/api/jobs/{rid}").json()
        if j["status"] in statuses:
            return j
        time.sleep(1)
    return j


@pytest.fixture(scope="module")
def done_run(client):
    r = client.post("/api/generate", json={"time_limit": 120}).json()
    j = wait(client, r["id"])
    assert j["status"] == "done", j
    assert all(x["result"] == "PASS" for x in j["rules"]), [x for x in j["rules"] if x["result"] != "PASS"]
    assert any(x["rule"] == "F2" for x in j["rules"])
    return j


def test_generation_blocked_when_someone_is_over_the_limit(client):
    up = client.post("/api/upload/load", files={"file": ("orig.xlsx", (ORIGINAL / "Load allocation 2023-24.xlsx")
                                                         .read_bytes())}).json()
    assert up["saved"]["kind"] == "load"
    v = client.get("/api/validation-report").json()
    assert not v["can_generate"] and v["faculty_over_max"]
    assert all(o["assigned"] > o["max_load"] + 2 for o in v["faculty_over_max"])
    r = client.post("/api/generate", json={"time_limit": 30})
    assert r.status_code == 400 and "max load" in r.json()["detail"]
    up = client.post("/api/upload/load", files={"file": ("Load_allocation_sample.xlsx",
                                                         (SAMPLE / "Load_allocation_sample.xlsx").read_bytes())})
    assert up.status_code == 200
    assert client.get("/api/validation-report").json()["can_generate"]


def test_fix_that_overloads_someone_is_refused(client):
    fac = client.get("/api/faculty").json()
    busy = next(f for f in fac if f["max_load"] and f["assigned_hours"] >= f["max_load"])
    course = next(c for c in client.get("/api/courses").json()
                  if busy["name"] not in c["faculty"] and c["lecture_hrs"] + c["lab_hrs"] >= 4 and not c["elective"])
    r = client.put("/api/courses", json={"key": course["key"],
                                         "faculty": [[busy["name"], course["lecture_hrs"], course["lab_hrs"]]]})
    assert r.status_code == 400 and "Not saved" in r.json()["detail"], r.text
    assert course["key"] not in client.get("/api/overrides").json()["courses"]
    # a harmless fix still goes through
    ok = next(f for f in fac if f["max_load"] and f["assigned_hours"] <= f["max_load"] + 2)
    assert client.put(f"/api/faculty/{ok['name']}", json={"max_load": ok["max_load"]}).status_code == 200
    client.delete(f"/api/overrides/faculty/{ok['name']}")


def test_partial_resolve_keeps_everything_else(client, done_run):
    rid = done_run["id"]
    scopes = client.get(f"/api/runs/{rid}/scopes").json()
    assert any(s["programme"] == "CSBS" for s in scopes)
    bad = client.post(f"/api/runs/{rid}/resolve", json={"only": ["CSBX"]})
    assert bad.status_code == 400 and "CSBS" in bad.json()["detail"]
    r = client.post(f"/api/runs/{rid}/resolve", json={"only": ["CSBS"], "time_limit": 60}).json()
    j = wait(client, r["id"])
    assert j["status"] == "done" and j["scope"] == ["CSBS"], j
    assert all(x["result"] == "PASS" for x in j["rules"])
    before = {s["skey"]: (s["day"], s["hour"], s["room"]) for s in client.get("/api/sessions", params={"run_id": rid}).json()}
    after = {s["skey"]: (s["day"], s["hour"], s["room"]) for s in
             client.get("/api/sessions", params={"run_id": r["id"]}).json()}
    others = [k for k in before if not k.startswith("CSBS|")]
    assert others and all(before[k] == after[k] for k in others)


def test_publish_visibility_and_email(client, done_run, monkeypatch):
    from app.services import notify
    sent = []
    monkeypatch.setattr(notify, "_send", lambda cfg, to, subject, text, att=(): sent.append((to, subject, text, att)))
    rid = done_run["id"]
    assert client.post("/api/users", json={"username": "stud1", "password": "secret12", "role": "student",
                                           "email": "stud1@example.com", "division": "CSBS S5 Div A"}).status_code == 200
    assert client.post("/api/users", json={"username": "x", "password": "secret12", "email": "nope"}).status_code == 400
    tok = client.post("/api/auth/login", json={"username": "stud1", "password": "secret12"}).json()["access_token"]
    s_h = {"Authorization": "Bearer " + tok}
    for r in client.get("/api/runs").json():                     # start from nothing published
        if r["published_at"]:
            client.post(f"/api/runs/{r['id']}/unpublish")
    assert client.get("/api/runs", headers=s_h).json() == []
    assert client.get(f"/api/runs/{rid}/entities", headers=s_h).status_code == 403
    # without email set up: published, notifications skipped
    j = client.post(f"/api/runs/{rid}/publish", json={}).json()
    assert j["ok"] and j["skipped"] >= 1 and j["queued"] == 0 and "not set up" in j["message"]
    assert [r["id"] for r in client.get("/api/runs", headers=s_h).json()] == [rid]
    assert client.get(f"/api/runs/{rid}/entities", headers=s_h).status_code == 200
    assert client.post(f"/api/runs/{rid}/publish", json={}, headers=s_h).status_code == 403
    # with email set up
    m = client.put("/api/mail", json={"host": "smtp.example.com", "port": 587, "sender": "tt@example.com",
                                      "password": "pw", "also_notify": ["hod@example.com"]}).json()
    assert m["configured"] and m["password_set"] and "password" not in m
    client.put("/api/settings", json={"term_start": "2026-07-20"})
    j = client.post(f"/api/runs/{rid}/publish", json={"message": "Classes start Monday."}).json()
    assert j["queued"] >= 2
    for _ in range(50):
        if len(sent) >= 2:
            break
        time.sleep(0.2)
    to = {x[0]: x for x in sent}
    assert "stud1@example.com" in to and "hod@example.com" in to
    assert "Your week" in to["stud1@example.com"][2] and "Classes start Monday." in to["stud1@example.com"][2]
    assert to["stud1@example.com"][3] and to["stud1@example.com"][3][0][0] == "timetable.ics"
    time.sleep(0.5)
    out = client.get("/api/notifications").json()
    assert any(n["to"] == "hod@example.com" and n["status"] == "sent" for n in out)


def test_backup_and_restore(client, done_run):
    b = client.post("/api/backups", json={"reason": "test"}).json()
    assert b["name"].endswith("-test.zip") and b["runs"] >= 1 and b["files"] >= 4
    assert client.post("/api/users", json={"username": "temp", "password": "secret12"}).status_code == 200
    r = client.post(f"/api/backups/{b['name']}/restore").json()
    assert r["restored"] == b["name"] and r["safety_backup"].endswith("before-restore.zip")
    names = [u["username"] for u in client.get("/api/users").json()]
    assert "temp" not in names
    # the restored run still opens and exports
    assert client.get(f"/api/runs/{done_run['id']}/entities").status_code == 200
    assert client.get("/api/export", params={"run_id": done_run["id"], "kind": "class"}).status_code == 200
    # download + upload-restore (moving to another computer)
    tok = client.post("/api/download-token").json()["token"]
    z = client.get(f"/api/backups/{b['name']}/download", params={"token": tok}, headers={"Authorization": ""})
    assert z.status_code == 200 and z.content[:2] == b"PK"
    r = client.post("/api/backups/restore-upload", files={"file": ("b.zip", z.content)})
    assert r.status_code == 200, r.text
    assert client.post("/api/backups/restore-upload", files={"file": ("x.zip", b"not a zip")}).status_code == 400
    assert client.post("/api/backups/../etc/restore").status_code in (404, 405)
    lst = client.get("/api/backups").json()["backups"]
    assert len(lst) >= 3


def test_curriculum_edit(client):
    st = client.get("/api/settings").json()
    cur = st["curricula"]
    cur["CSBS"]["5"].append(["Sample Course", 3])
    assert client.put("/api/settings", json={"curricula": cur}).status_code == 200
    keys = {c["key"] for c in client.get("/api/courses").json()}
    assert "CSBS|5|Sample Course" in keys
    cur["CSBS"]["5"].pop()
    bad = client.put("/api/settings", json={"curricula": {"CSBS": {"5": [["x"]]}}})
    assert bad.status_code == 400
    assert client.put("/api/settings", json={"curricula": cur}).status_code == 200


def test_room_ownership(inputs):
    """CSBS and MCA own rooms (sample sheet): nobody else uses them, they use only theirs or shared ones"""
    from app.engine import pipeline, sessions as SS
    b = SS.build(inputs, Settings())
    assert set(b.prog_rooms) == {"CSBS", "MCA"}
    tt, errs, stats = pipeline.generate(inputs, Settings(solver_time_limit=150, stop_when_no_improvement_s=20), Overrides(), b=b)
    assert not errs.get("room of another programme") and stats["violations"] == 0, {k: v[:2] for k, v in errs.items()}
    owners = b.room_owners()
    for s in b.sessions:
        o = owners.get(tt.room_of[s.sid])
        assert not o or s.prog in o
    # a fix replaces the sheet's list; an unknown room is reported, not used
    b2 = SS.build(inputs, Settings(), Overrides(programme_rooms={"CSBS": ["E.CR.402", "NO.SUCH.ROOM"]}))
    assert b2.prog_rooms["CSBS"] == ["E.CR.402"]
    assert any("NO.SUCH.ROOM" in m for _, _, m in b2.report)
