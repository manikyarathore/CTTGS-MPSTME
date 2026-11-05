"""Speed features: draft first, Saturday last, early stop, and warm start from a previous timetable."""
from app.engine import pipeline, solver
from app.engine.settings import Overrides, Settings


def test_draft_fast_and_early_stop(inputs):
    cfg = Settings(stop_when_no_improvement_s=10, solver_time_limit=240)
    tt, errs, st = pipeline.generate(inputs, cfg, Overrides())
    assert errs == {}
    assert st["draft_seconds"] < 60                      # a valid week long before the limit
    assert st["saturday_hours"] == 0                     # Saturday left out when not needed
    assert st.get("stop_reason") or st["seconds"] < 240  # stopped itself, not by the clock


def test_warm_start_hint_is_complete(inputs, solved):
    tt, _, _ = solved
    b = pipeline.build(inputs, Settings(), Overrides())
    hints = {b.by_skey[tt.b.sessions[s].skey].sid: p for s, p in tt.place.items()}
    sat = tuple(d for d, name in enumerate(b.cfg.days) if name == "Sat")
    st, place, info = solver.solve(b, time_limit=30, hints=hints, exclude_days=sat if not any(
        p[0] in sat for p in hints.values()) else ())
    assert info["hint_complete"] and place is not None
