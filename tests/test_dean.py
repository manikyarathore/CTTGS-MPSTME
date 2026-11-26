"""Dean role: sees every teacher's free / busy / unavailable status on the published timetable; changes nothing."""
from test_v14 import client, done_run, wait  # noqa: F401  (reuse the module fixtures)


def _login(c, user, pw):
    r = c.post("/api/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_dean_sees_faculty_status(client, done_run):
    rid = done_run["id"]
    assert client.post("/api/users", json={"username": "dean1", "password": "deanpass1", "role": "dean"}).status_code == 200
    assert client.post("/api/users", json={"username": "dean_test_fac", "password": "facpass11", "role": "faculty"}).status_code == 200
    dean, fac = _login(client, "dean1", "deanpass1"), _login(client, "dean_test_fac", "facpass11")
    # nothing published yet -> the dean sees nothing
    assert client.get("/api/faculty-status", headers=dean).status_code == 404
    assert client.post(f"/api/runs/{rid}/publish", json={"notify": False}).status_code == 200
    j = client.get("/api/faculty-status", params={"day": "Mon", "hour": 10}, headers=dean).json()
    assert j["run_id"] == rid and j["day"] == "Mon" and j["hour"] == 10
    assert len(j["faculty"]) > 10 and sum(j["counts"].values()) == len(j["faculty"])
    busy = [f for f in j["faculty"] if f["status"] == "busy"]
    assert busy and all(f["now"]["course"] and f["now"]["from"] <= 10 < f["now"]["until"] for f in busy)
    assert all(f["now"] is None for f in j["faculty"] if f["status"] != "busy")
    # each grid matches the faculty member's own timetable
    one = busy[0]
    v = client.get("/api/timetable/faculty", params={"key": one["name"], "run_id": rid}).json()
    taught = sum(i["dur"] for i in v["items"])
    assert one["week_hours"] == taught
    # unavailable hours from the availability sheet show up (Prof. Sample Alpha: 17:00 every day)
    a = next(f for f in client.get("/api/faculty-status", params={"day": "Tue", "hour": 17}, headers=dean).json()["faculty"]
             if f["name"] == "Prof. Sample Alpha")
    assert a["status"] == "unavailable"
    # bad input
    assert client.get("/api/faculty-status", params={"day": "Sun"}, headers=dean).status_code == 400
    assert client.get("/api/faculty-status", params={"hour": 3}, headers=dean).status_code == 400
    # the dean cannot change anything, and faculty cannot see the status page
    assert client.post("/api/generate", json={}, headers=dean).status_code == 403
    assert client.get("/api/users", headers=dean).status_code == 403
    assert client.get("/api/faculty-status", headers=fac).status_code == 403
    # the dean can still read the published timetables
    assert client.get("/api/timetable/faculty", params={"key": one["name"]}, headers=dean).status_code == 200


def test_hod_filter(client, done_run):
    dean = _login(client, "dean1", "deanpass1")
    st = client.get("/api/faculty-status", headers=dean).json()["faculty"]
    hods = [f["name"] for f in st if f["hod"]]
    assert hods and all("hod" in f["designation"].lower() for f in st if f["hod"])     # from the load sheet
    other = next(f["name"] for f in st if not f["hod"])
    # the admin marks someone else as HOD, and un-marks the sheet's one
    assert client.put(f"/api/faculty/{other}/hod", json={"hod": True}).json()["hod"] is True
    assert client.put(f"/api/faculty/{hods[0]}/hod", json={"hod": False}).json()["hod"] is False
    st = {f["name"]: f["hod"] for f in client.get("/api/faculty-status", headers=dean).json()["faculty"]}
    assert st[other] and not st[hods[0]]
    fac = {f["name"]: f for f in client.get("/api/faculty").json()}
    assert fac[other]["hod"] and fac[other]["hod_set_by_admin"]
    # back to the sheet
    client.put(f"/api/faculty/{hods[0]}/hod", json={"hod": None})
    assert {f["name"]: f["hod"] for f in client.get("/api/faculty-status", headers=dean).json()["faculty"]}[hods[0]]
    # only the admin can mark HODs; typos are refused
    assert client.put(f"/api/faculty/{other}/hod", json={"hod": False}, headers=dean).status_code == 403
    assert client.put("/api/faculty/Nobody Atall/hod", json={"hod": True}).status_code == 400


def test_hod_free_on_wednesday(inputs, solved):
    from app.engine import sessions
    from app.engine.settings import Overrides, Settings
    tt, errs, stats = solved                                   # generated with the default settings (HOD day = Wed)
    b = tt.b
    wed = b.cfg.days.index("Wed")
    hods = [f for f in {s.faculty for s in b.sessions} if "hod" in b.desig.get(f, "").lower()]
    assert hods, "the sample load sheet has an HoD"
    for s in b.sessions:
        if s.faculty in hods and s.sid in tt.place:
            assert tt.place[s.sid][0] != wed, f"{s.faculty} teaches {s.course} on Wednesday"
    assert not any(errs.values()), {k: v for k, v in errs.items() if v}
    # someone the admin marks as HOD is blocked on Wednesday too; un-marking the sheet's HOD frees them
    other = next(s.faculty for s in b.sessions if not s.tba and s.faculty not in hods)
    b2 = sessions.build(inputs, Settings(), Overrides(hod={other: True, hods[0]: False}))
    un = b2.faculty_unavailable()
    full_wed = {(wed, t) for t in range(b2.cfg.slots)}
    assert full_wed <= un[other] and not full_wed <= un.get(hods[0], set())
    # the rule can be switched off
    b3 = sessions.build(inputs, Settings(hod_free_day=""), Overrides())
    assert not full_wed <= b3.faculty_unavailable().get(hods[0], set())
    assert Settings(hod_free_day="Sun").validate()
