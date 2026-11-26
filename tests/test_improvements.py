"""Bug fixes and new features: stable keys, validation, diagnosis, faculty days, re-solve stability."""
import sqlite3
import tempfile
from pathlib import Path

import pytest

from app.engine import diagnose, pipeline, sessions
from app.engine.settings import Overrides, Settings


def test_settings_validation():
    assert Settings().validate() == []
    assert "days must be a list" in Settings(days="Mon").validate()
    errs = Settings(lab_starts=[17], lunch_hours=[30], end_hour=7).validate()
    assert any("lab_starts" in e for e in errs) and any("start_hour" in e for e in errs)
    with pytest.raises(pipeline.PipelineError):
        pipeline.build(None, Settings(days=["Mon", "Funday"]), Overrides())


def test_stable_session_keys(inputs):
    a = sessions.build(inputs)
    b = sessions.build(inputs, Settings(), Overrides(divisions={"B Tech S1": {"n_div": 3}}))
    ka = {s.skey for s in a.sessions if s.prog != "B Tech" or s.sem != 1}
    kb = {s.skey for s in b.sessions}
    assert len({s.skey for s in a.sessions}) == len(a.sessions)
    assert ka <= kb                    # every session of an untouched class keeps its identity


def test_override_typos_reported(inputs):
    b = sessions.build(inputs, Settings(), Overrides(faculty={"Sanjay Desmukh": {"unavailable": [["Mon", 8]]}}))
    assert any("did you mean 'Sanjay Deshmukh'" in m for _, _, m in b.report)


def test_capacity_diagnosis_numbers(inputs):
    b = sessions.build(inputs, Settings(end_hour=10))       # 2 hours a day: faculty and classes both run out
    msgs = diagnose.capacity_checks(b)
    assert any("usable hours" in m for m in msgs) and any("hrs/week but at most" in m for m in msgs)


def test_infeasible_run_explains(inputs):
    cfg = Settings(faculty_max_hours_per_day=2, diagnose_seconds=5, solver_time_limit=20)
    with pytest.raises(pipeline.PipelineError) as e:
        pipeline.generate(inputs, cfg, Overrides())
    assert any("usable hours" in p for p in e.value.problems)


def test_faculty_days_and_daily_cap(solved):
    tt, errs, stats = solved
    assert errs == {}
    assert stats["faculty_max_hours_in_a_day"] <= tt.cfg.faculty_max_hours_per_day


def test_lunch_hour(inputs):
    # lab batches are counted exactly (odd classes have one batch a student bigger); the sample college's many
    # 30-seat labs then only fit a lunch-hour week if a lab may take one student above its seats
    tt, errs, _ = pipeline.generate(inputs, Settings(lunch_hours=[12, 13], solver_time_limit=90, lab_extra_seats=1),
                                    Overrides())
    assert errs == {}


def test_resolve_stays_close(inputs, solved):
    tt, _, _ = solved
    prev = dict(tt.place)
    s = next(s for s in tt.b.sessions if s.kind == "TH" and s.home_div == ("CSBS S5", 0))
    new_pos = next((d, h) for d in range(5) for h in range(10) if (d, h) != prev[s.sid])
    tt2, errs, stats = pipeline.generate(inputs, Settings(solver_time_limit=90), Overrides(),
                                         locked={s.sid: (5, 2)}, prev=prev, prev_rooms=dict(tt.room_of))
    assert errs == {} and tt2.place[s.sid] == (5, 2)
    assert stats["moved_from_previous"] < 0.25 * len(prev)


def test_migration_adds_columns():
    from app.db import session as dbs
    d = tempfile.mkdtemp()
    db = Path(d) / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE placements (id INTEGER PRIMARY KEY, run_id INTEGER, sid INTEGER, day INTEGER, "
                "start INTEGER, room VARCHAR(120), locked BOOLEAN)")
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(80), password_hash VARCHAR(200), "
                "role VARCHAR(20), created_at DATETIME)")
    con.commit()
    con.close()
    eng = dbs.init(f"sqlite:///{db}")
    from sqlalchemy import inspect
    cols = {c["name"] for c in inspect(eng).get_columns("placements")}
    ucols = {c["name"] for c in inspect(eng).get_columns("users")}
    assert "skey" in cols and "must_change_password" in ucols
