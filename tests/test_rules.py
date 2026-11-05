"""The solved timetable passes every rule, and the independent checker catches each kind of break."""
import copy

from app.engine import verify


def test_solution_is_clean(solved):
    tt, errs, stats = solved
    assert errs == {}
    assert stats["violations"] == 0 and stats["room_failures"] == 0
    assert all(h >= 0 and h + tt.b.sessions[s].dur <= tt.cfg.slots for s, (d, h) in tt.place.items())


def _check(tt, place=None, room_of=None):
    return verify.check(tt.b, place or tt.place, room_of or tt.room_of)[0]


def test_detects_lab_not_on_block(solved):
    tt, _, _ = solved
    lab = next(s for s in tt.b.sessions if s.kind == "LAB")
    place = dict(tt.place)
    place[lab.sid] = (place[lab.sid][0], 1)        # 9am start: not an allowed lab block
    assert "R3 lab not a 2-hour block" in _check(tt, place)


def test_detects_faculty_clash_and_three_theory(solved):
    tt, _, _ = solved
    by_f = {}
    for s in tt.b.sessions:
        if s.kind == "TH" and not s.tba:
            by_f.setdefault(s.faculty, []).append(s)
    f, ss = next((f, ss) for f, ss in by_f.items() if len(ss) >= 3)
    place = dict(tt.place)
    place[ss[1].sid] = place[ss[0].sid]
    assert "faculty clash" in _check(tt, place)
    place = dict(tt.place)
    for k, s in enumerate(ss[:3]):
        place[s.sid] = (0, 3 + k)                   # Mon 11, 12, 13
    assert "R1 3 theory lectures in a row" in _check(tt, place)


def test_detects_student_clash_and_room_issues(solved):
    tt, _, _ = solved
    a, b = [s for s in tt.b.sessions if s.kind == "TH" and s.home_div == ("CSBS S5", 0)][:2]
    place = dict(tt.place)
    place[b.sid] = place[a.sid]
    errs = _check(tt, place)
    assert "student clash" in errs and "room double-booked" in errs
    room_of = dict(tt.room_of)
    lab = next(s for s in tt.b.sessions if s.kind == "LAB" and s.pool == "computer")
    room_of[lab.sid] = "E.CR.105"                   # a classroom
    assert "wrong room type" in _check(tt, room_of=room_of)


def test_detects_blocked_lab_slot(solved):
    tt, _, _ = solved
    lab = next(r for r in tt.b.labs if len(r.avail) < len(tt.cfg.days) * tt.cfg.slots)
    d, t = next((d, t) for d in range(5) for t in (0, 2, 4, 6, 8) if (d, t) not in lab.avail)
    s = next(s for s in tt.b.sessions if s.kind == "LAB" and s.pool == lab.pool)
    place, room_of = dict(tt.place), dict(tt.room_of)
    place[s.sid], room_of[s.sid] = (d, t), lab.code
    assert "room used outside its free hours" in _check(tt, place, room_of)


def test_locked_session_respected(inputs, solved):
    from app.engine import pipeline
    from app.engine.settings import Overrides, Settings
    tt, _, _ = solved
    s = next(s for s in tt.b.sessions if s.kind == "TH" and s.home_div == ("CSBS S5", 0))
    tt2, errs, _ = pipeline.generate(inputs, Settings(solver_time_limit=120), Overrides(),
                                     locked={s.sid: (5, 0)})        # Saturday 8am
    assert tt2.place[s.sid] == (5, 0) and errs == {}


def test_faculty_unavailable_override(inputs):
    import pytest
    from app.engine import pipeline
    from app.engine.settings import Overrides, Settings
    ov = Overrides(faculty={"Sanjay Deshmukh": {"unavailable": [["Mon", h] for h in range(8, 18)]}})
    tt, errs, _ = pipeline.generate(inputs, Settings(solver_time_limit=90), ov)
    assert errs == {}
    assert all(tt.place[s.sid][0] != 0 for s in tt.b.sessions if s.faculty == "Sanjay Deshmukh")
    # Mon-Thu off: 18 hrs cannot fit 2 days x 7 hrs -> refused, with the reason in numbers
    ov2 = Overrides(faculty={"Sanjay Deshmukh": {"unavailable": [[d, h] for d in ("Mon", "Tue", "Wed", "Thu")
                                                                 for h in range(8, 18)]}})
    with pytest.raises(pipeline.PipelineError) as e:
        pipeline.generate(inputs, Settings(solver_time_limit=30, diagnose_seconds=5), ov2)
    assert any("Sanjay Deshmukh must teach 18 hrs/week but has only 14 usable hours" in p for p in e.value.problems)
