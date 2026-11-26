"""RAIDEN app API end to end on the CSBS data: accounts, a student's and a teacher's day, one-day changes,
requests, announcements, free rooms, demo accounts."""
import os
import tempfile
import time
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT

CSBS = ROOT / "sample_data" / "csbs_even"


@pytest.fixture(scope="module")
def admin():
    old = os.environ["TT_HOME"]
    os.environ["TT_HOME"] = tempfile.mkdtemp(prefix="tt-mobile-")       # own database: other modules keep theirs
    from app import config
    config.reload()
    from app.main import create_app
    with TestClient(create_app()) as c:
        c.headers["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"username": "admin", "password": "testpass1"}).json()["access_token"]
        assert c.post("/api/upload", files=[("files", (p.name, p.read_bytes())) for p in sorted(CSBS.glob("*.xlsx"))]).json()["errors"] == []
        run = c.post("/api/generate", json={"time_limit": 60, "settings": {"term": "EVEN"}}).json()
        for _ in range(300):
            j = c.get(f"/api/jobs/{run['id']}").json()
            if j["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(1)
        assert j["status"] == "done", j
        assert c.post(f"/api/runs/{run['id']}/publish", json={}).status_code == 200
        csv = ("role,login,password,name,class,batch,electives,faculty_name\n"
               "student,70572300099,pass1234,Test Student,CSBS S6 Div A,2,Quantum Computation & Quantum Information,\n"
               "teacher,poulami@test.edu,pass1234,Dr. Poulami Das,,,,Dr. Poulami Das\n"
               "dean,dean@test.edu,pass1234,Dean,,,,\n")
        r = c.post("/api/m/accounts/import", files={"file": ("accounts.csv", csv.encode())}).json()
        assert r == {"added": 3, "updated": 0, "errors": []}
        yield c
    os.environ["TT_HOME"] = old
    config.reload()


def login(admin, u):
    c = TestClient(admin.app)
    c.headers["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"username": u, "password": "pass1234"}).json()["access_token"]
    return c


def next_weekday(wd):                 # 0 = Monday
    d = date.today() + timedelta(days=1)
    while d.weekday() != wd:
        d += timedelta(days=1)
    return d


def test_student_sees_own_batch_and_electives(admin):
    st = login(admin, "70572300099")
    me = st.get("/api/m/me").json()
    assert me["published"] and me["division_id"] == "CSBS S6|0" and me["batch"] == 2
    week = st.get(f"/api/m/schedule?start={next_weekday(0)}&days=7").json()["days"]
    items = [i for d in week for i in d["items"]]
    assert items and all(i["status"] == "normal" for i in items)
    assert not any("-B1" in i["group"] for i in items)                                      # batch 2 only
    el = {i["course"] for i in items if i["elective"]}
    assert el == {"Quantum Computation & Quantum Information"}                             # only the elective picked
    assert all(i["floor"] for i in items if i["room"])
    assert st.get("/api/m/free-rooms?date=2030-01-07&hour=9").status_code == 403           # teachers' tool
    assert st.post("/api/m/changes", json={"date": "2030-01-07", "kind": "cancel"}).status_code == 403


def test_one_day_changes_reach_students_and_teachers(admin):
    mon = next_weekday(0)
    cls = admin.get(f"/api/m/schedule?division=CSBS%20S6%7C0&start={mon}&days=1").json()["days"][0]["items"]
    th = next(i for i in cls if i["type"] == "TH" and not i["elective"])
    r = admin.post("/api/m/changes", json={"date": str(mon), "kind": "cancel", "key": th["key"], "note": "on leave"})
    assert r.status_code == 200, r.text
    assert admin.post("/api/m/changes", json={"date": str(mon), "kind": "cancel", "key": th["key"]}).status_code == 400
    st = login(admin, "70572300099")
    day = st.get(f"/api/m/schedule?start={mon}&days=1").json()["days"][0]["items"]
    assert next(i for i in day if i["key"] == th["key"])["status"] == "cancelled"
    assert any(f["type"] == "change" and "Cancelled" in f["title"] for f in st.get("/api/m/feed").json())

    # extra class: refused when the class is busy, accepted in a free hour and a free room
    busy = th["start"] + 1 if any(i["start"] == th["start"] + 1 for i in day) else next(i["start"] for i in day if i["status"] == "normal")
    bad = admin.post("/api/m/changes", json={"date": str(mon), "kind": "extra", "division": "CSBS S6 Div A", "course": "Revision",
                                             "hour": busy, "dur": 1})
    assert bad.status_code == 400 and "already has something" in bad.json()["detail"]
    hours = admin.get(f"/api/m/free-hours?date={mon}&division=CSBS%20S6%7C0&faculty=Dr.%20Poulami%20Das").json()["hours"]
    h = hours[0]
    rooms = admin.get(f"/api/m/free-rooms?date={mon}&hour={h}&min_seats=57").json()
    assert rooms, "a room for 57 students is free"
    ok = admin.post("/api/m/changes", json={"date": str(mon), "kind": "extra", "division": "CSBS S6|0", "course": "Revision",
                                            "faculty": "Dr. Poulami Das", "hour": h, "dur": 1, "room": rooms[0]["code"]})
    assert ok.status_code == 200, ok.text
    assert any(i["status"] == "extra" and i["start"] == h for i in st.get(f"/api/m/schedule?start={mon}&days=1").json()["days"][0]["items"])
    t = login(admin, "poulami@test.edu")
    assert any(i["status"] == "extra" for i in t.get(f"/api/m/schedule?start={mon}&days=1").json()["days"][0]["items"])
    assert rooms[0]["code"] not in [r["code"] for r in admin.get(f"/api/m/free-rooms?date={mon}&hour={h}").json()]
    assert len(admin.get(f"/api/m/changes?start={mon}&days=1").json()) == 2
    assert admin.delete(f"/api/m/changes/{ok.json()['id']}").status_code == 200


def test_requests_announcements_and_dean(admin):
    t = login(admin, "poulami@test.edu")
    r = t.post("/api/m/requests", json={"kind": "leave", "date": str(next_weekday(1)), "text": "Conference on Tuesday"}).json()
    assert r["status"] == "pending" and r["faculty"] == "Dr. Poulami Das"
    dean = login(admin, "dean@test.edu")
    assert any(f["type"] == "pending" for f in dean.get("/api/m/feed").json())
    assert dean.patch(f"/api/m/requests/{r['id']}", json={"status": "approved", "response": "ok"}).json()["status"] == "approved"
    assert t.patch(f"/api/m/requests/{r['id']}", json={"status": "approved"}).status_code == 403
    assert any(f["type"] == "request" for f in t.get("/api/m/feed").json())
    assert dean.post("/api/m/announcements", json={"title": "Holiday", "body": "No classes", "audience": "students"}).status_code == 200
    st = login(admin, "70572300099")
    assert any(f["title"] == "Holiday" for f in st.get("/api/m/feed").json())
    assert not any(f["title"] == "Holiday" for f in t.get("/api/m/feed").json())               # students only
    assert dean.get("/api/faculty-status?day=Mon&hour=10").json()["counts"]
    assert st.post("/api/m/announcements", json={"title": "x y"}).status_code == 403


def test_demo_accounts(monkeypatch):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from app.db.models import Base, User
    from app.services import auth
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    db = sessionmaker(bind=eng)()
    monkeypatch.setenv("TT_DEMO_USERS", "on")
    auth.ensure_demo_users(db)
    users = {u.username: u for u in db.scalars(select(User))}
    assert set(users) == {"dean@nmims.edu", "poulami.das@nmims.edu", "70572300001"}
    assert auth.verify_password("student123", users["70572300001"].password_hash)
    assert users["70572300001"].batch == 1 and users["poulami.das@nmims.edu"].faculty_name == "Dr. Poulami Das"
    auth.ensure_demo_users(db)                                                               # only once
    assert len(list(db.scalars(select(User)))) == 3


def test_static_bundle_for_github_pages(admin):
    r = admin.get("/api/m/export")
    assert r.status_code == 200 and "raiden.json" in r.headers["content-disposition"]
    b = r.json()
    assert b["format"] == 1 and b["sessions"] and b["divisions"] and b["rooms"] and b["faculty"]
    s6 = [s for s in b["sessions"] if s["class"] == "CSBS Sem 6"]
    assert any(s["el_divs"] == ["CSBS S6|0"] for s in s6 if s["elective"])
    assert all(s["busy"] for s in b["sessions"])
    assert "password" not in r.text and "pass1234" not in r.text                               # no accounts in a public file
    st = login(admin, "70572300099")
    assert st.get("/api/m/export").status_code == 403
