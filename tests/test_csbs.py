"""CSBS even term (Sem IV + VI) from the department's service request sheet: converter, rules from the
department (meeting slot, 8-hour faculty day, 2 lecture hours of a subject a day, preferred hours, HoD day off,
elective lectures in labs, room lock) and a full generation that meets every rule."""
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from app.engine import ingest, pipeline, sessions
from app.engine.settings import Inputs, Overrides, Settings

D = Path(__file__).resolve().parents[1] / "sample_data" / "csbs_even"
FILES = Inputs(str(D / "Classrooms_CSBS.xlsx"), str(D / "Labs_CSBS.xlsx"), [str(D / "Load_allocation_CSBS_even.xlsx")],
               str(D / "Faculty_availability_CSBS.xlsx"))
CFG = Settings(term="EVEN", solver_time_limit=240, stop_when_no_improvement_s=30)


@pytest.fixture(scope="module")
def built():
    return sessions.build(FILES, CFG)


@pytest.fixture(scope="module")
def csbs_tt():
    return pipeline.generate(FILES, CFG, Overrides())


def test_sample_reads_cleanly(built):
    b = built
    assert sorted(c.cid for c in b.cohorts.values()) == ["CSBS S4", "CSBS S6"]          # only IV and VI
    assert {(c.cid, c.size, c.nb) for c in b.cohorts.values()} == {("CSBS S4", 61, 2), ("CSBS S6", 57, 2)}
    tba = [s for s in b.sessions if s.tba]                   # Financial & Cost Accounting: teacher not decided yet
    assert {s.course for s in tba} == {"Financial & Cost Accounting"}
    assert sorted((s.kind, s.size) for s in tba) == [("TH", 57)] * 3 + [("TUT", 28), ("TUT", 29)]
    assert not any("coursera" in s.course.lower() or "design experience" in s.course.lower() for s in b.sessions)
    assert [r.code for r in b.rooms] == ["E.CR.404"] and sorted(r.code for r in b.labs) == ["E.CL.705", "E.CL.802"]
    assert b.prog_rooms["CSBS"] == ["E.CR.404", "E.CL.802", "E.CL.705"]
    assert b.desig.get("Dr. Shubha Puthran") == "HoD"
    warns = [r for r in b.report if r[0] != "info"]
    assert len(warns) == 1 and "no maximum load" in warns[0][2]                        # max loads not given yet
    # electives: 2 options each, the semester's 57 students shared 29 + 28
    sizes = sorted(s.size for s in b.sessions if s.elective and s.kind == "TH")
    assert set(sizes) == {28, 29}
    # 61 students in 2 lab batches = 31 + 30
    assert sorted({s.size for s in b.sessions if s.sem == 4 and s.kind == "LAB"}) == [30, 31]


def test_meeting_and_preferences_from_the_availability_sheet(built):
    b = built
    thu = b.cfg.days.index("Thu")
    assert b.meeting == {(thu, 12 - b.cfg.start_hour)}
    un = b.faculty_unavailable()
    assert all((thu, 4) in un[f] for f in {s.faculty for s in b.sessions if not s.tba})
    pref = b.faculty_prefer()
    assert set(pref) == {"Dr. Shubha Puthran", "Dr. Poulami Das"}
    assert all(t in (0, 1) for f in pref for _, t in pref[f])
    wed = b.cfg.days.index("Wed")                                                     # HoD: no classes on Wednesday
    assert {(wed, t) for t in range(b.cfg.slots)} <= un["Dr. Shubha Puthran"]


def test_csbs_timetable_meets_every_rule(csbs_tt):
    tt, errs, stats = csbs_tt
    assert not any(errs.values()), {k: v[:3] for k, v in errs.items() if v}
    b, cfg = tt.b, tt.cfg
    fac, subj = defaultdict(lambda: defaultdict(set)), defaultdict(Counter)
    for s in b.sessions:
        d, h = tt.place[s.sid]
        assert tt.room_of[s.sid] in ("E.CR.404", "E.CL.802", "E.CL.705")
        for k in range(s.dur):
            fac[s.faculty][d].add(h + k)
        if s.kind == "TH":
            subj[(s.course, s.group_label)][d] += 1
        if s.kind == "LAB" and s.size == 31:
            assert tt.room_of[s.sid] == "E.CL.705"                                    # 31 > 30 seats of CL802
    thu, wed = cfg.days.index("Thu"), cfg.days.index("Wed")
    assert all(4 not in fac[f][thu] for f in fac)                                     # Thu 12-1 meeting
    assert all(max(v) - min(v) + 1 <= 8 for f in fac for v in fac[f].values() if v)   # 8-hour faculty day
    assert max(n for c in subj.values() for n in c.values()) <= 2                     # 2 lecture hrs / subject / day
    assert not fac["Dr. Shubha Puthran"][wed]
    sat = cfg.days.index("Sat")
    assert not any(tt.place[s.sid][0] == sat for s in b.sessions)
    late = {(tt.place[s.sid][0], tt.place[s.sid][1] + k) for s in b.sessions if s.sem == 6
            for k in range(s.dur) if cfg.start_hour + tt.place[s.sid][1] + k >= 14}
    assert len(late) <= 7, "Sem VI stays within 8-2 except the hours that cannot fit"
    lab_blocks = {tt.place[s.sid] for s in b.sessions if s.sem == 6 and s.kind == "LAB"}
    assert sum(1 for d, h in lab_blocks if h == 0) >= 4, "Sem VI labs go at 8-10 wherever possible"
    from app.engine.solver import past_day_end
    s6 = next(s for s in b.sessions if s.sem == 6 and s.kind == "TH")
    assert past_day_end(s6, 14 - cfg.start_hour, cfg) == 1 and past_day_end(s6, 13 - cfg.start_hour, cfg) == 0
    inside = sum(1 for s in b.sessions if s.faculty in ("Dr. Shubha Puthran", "Dr. Poulami Das")
                 for k in range(s.dur) if tt.place[s.sid][1] + k < 2)
    assert inside >= 12, "most of the 8-10 slots should go to the two faculty who asked for them"


def test_converter_reads_the_service_request_layout(tmp_path):
    import openpyxl
    src = tmp_path / "req.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CSBS"
    ws.append([])
    ws.append([None, "Sr. No.", "Program/ Semester/ Division", "Semester", "Division", "No of students",
               "Name of Course", "Theory", "PRA", None, "Tutorial", "Credits", "Lab/tut Batches",
               "Department to which Services Requested", "C/VF", "Name of Faculty \nTheory", "Contact Number if VF",
               "Name of Faculty\nBatch 1 (Lab/Tut)", "Contact Number if VF", "Name of Faculty \nBatch 2 (Lab/Tut)"])
    ws.append([None, 1, "B. Tech CSBS", "IV", 1, 60, "Data Science", 3, 2, 4, 0, 4, None, "CSBS", None,
               "Dr.A Rao", None, "Dr.A Rao", None, "Prof.B Sen"])
    ws.append([None, 2, "B. Tech CSBS", "IV", 1, None, "Coursera Course", 2, 0, None, 0, 2])
    ws.append([None, 3, "B. Tech CSBS", "IV", 1, None, "Department Elective- II (Choose any one)"])
    ws.append([None, None, None, None, None, None, "Graph Theory", 2, 2, 2, 0, 3, None, "CSBS", None,
               "Prof.B Sen", None, "Prof.B Sen"])
    ws.append([None, None, None, None, None, None, "Game Theory", 2, 2, 2, 0, 3, None, "CSBS", None,
               "Dr. A Rao", None, "Dr. A Rao"])
    wb.save(src)
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import convert_service_request as conv
    out = tmp_path / "load.xlsx"
    conv.main([str(src), str(out), "--sheet", "CSBS", "--sems", "IV"])
    struct = {}
    sheets, _, strength = ingest.read_load_workbook(out, [], structure=struct)
    rows = {r.course: r for r in sheets[0].rows}
    assert set(rows) == {"Data Science", "DE-II Graph Theory (30)", "DE-II Game Theory (30)"}
    ds = rows["Data Science"]
    assert (ds.th, ds.pr, ds.batches) == (3, 2, 2)
    assert sorted(ds.faculty) == [("Dr. A Rao", 3, 2), ("Prof. B Sen", 0, 2)]      # one spelling per teacher
    assert strength[("CSBS", 4)] == 60
    assert struct["CSBS"]["4"] == [["Data Science", 4], ["Department Elective-II", 3]]


def test_break_window_is_common_to_all_batches():
    cfg = Settings(term="EVEN", solver_time_limit=240, stop_when_no_improvement_s=30, lunch_hours=[10, 11, 12, 13, 14])
    tt, errs, _ = pipeline.generate(FILES, cfg, Overrides())
    assert not any(errs.values()), {k: v[:3] for k, v in errs.items() if v}
    busy = defaultdict(set)
    for s in tt.b.sessions:
        d, h = tt.place[s.sid]
        for k in range(s.dur):
            busy[(s.sem, d)].add(h + k)
    for (sem, d), hrs in busy.items():           # both batches free at the same hour, between 10:00 and 15:00
        assert any(t not in hrs for t in range(2, 7)), (sem, d, sorted(hrs))
