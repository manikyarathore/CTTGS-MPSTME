"""The whole engine in one call: read -> build sessions -> solve -> rooms -> verify (-> diagnose)."""
from . import diagnose, rooms as R, sessions, solver, verify
from .settings import Inputs, Overrides, Settings
from .views import Timetable


class PipelineError(Exception):
    def __init__(self, msg, problems=None, report=None, cancelled=False):
        super().__init__(msg)
        self.problems = problems or []
        self.report = report or []
        self.cancelled = cancelled


def build(inputs: Inputs, cfg: Settings, ov: Overrides):
    errs = cfg.validate()
    if errs:
        raise PipelineError("invalid settings", errs)
    try:
        return sessions.build(inputs, cfg, ov)
    except ValueError as e:
        raise PipelineError(str(e)) from e


def _solve_phases(b, cfg, limit, locked, prev, hints, say, control):
    """phase 1: a valid week as fast as possible (Mon-Fri first); phase 2: polish it. Returns (status, place, info)."""
    import time
    t0 = time.time()
    SAT = cfg.days.index("Sat") if "Sat" in cfg.days else None
    sat_options = [(SAT,), ()] if (SAT is not None and cfg.saturday_last) else [()]
    start = dict(hints or {})
    start.update(prev or {})
    draft, info1, excl = None, {}, ()
    if cfg.draft_first:
        for excl in sat_options:
            left = max(5, limit - (time.time() - t0))
            say("looking for a valid week" + (" without Saturday" if excl else ""))
            st, draft, info1 = solver.solve(b, time_limit=left, locked=locked, progress=say, control=control,
                                            optimise=False, hints=start, exclude_days=excl,
                                            first_solution_timeout=cfg.first_solution_timeout if excl else None,
                                            time_offset=time.time() - t0)
            if draft is not None or info1.get("cancelled") or info1.get("problems"):
                break
        if draft is None:
            return st, None, info1
        if control and control.cancelled:
            return st, draft, {**info1, "phase": "draft", "objective": None}
        say(f"valid week found in {time.time() - t0:.0f}s, now polishing it")
    left = max(5, limit - (time.time() - t0))
    st, place, info = solver.solve(
        b, time_limit=left, locked=locked, progress=say, control=control, prev=prev,
        hints={**(draft or {}), **start}, exclude_days=excl if draft is not None else (),
        stall_seconds=cfg.stop_when_no_improvement_s or None, gap=(cfg.stop_at_gap_pct or 0) / 100 or None,
        time_offset=time.time() - t0)
    if place is None and draft is not None:          # polish found nothing better in time: keep the draft
        place, info = draft, {**info, "status": "FEASIBLE"}
    info["draft_seconds"] = info1.get("seconds") if draft is not None else None
    info["seconds"] = round(time.time() - t0, 1)
    info["saturday_excluded"] = bool(excl)
    if "elig" not in info or not info["elig"]:
        info["elig"] = info1.get("elig")
    return st, place, info


def generate(inputs, cfg, ov, locked=None, fixed_rooms=None, progress=None, time_limit=None, b=None,
             prev=None, prev_rooms=None, control=None, diagnose_on_fail=True, hints=None):
    """locked {sid:(day,start)} hard; prev {sid:(day,start)} + prev_rooms {sid:room} = previous run to stay close to;
    hints {sid:(day,start)} = warm start only. Returns (Timetable, errs, stats)."""
    say = progress or (lambda m: None)
    if b is None:
        say("reading files and building sessions")
        b = build(inputs, cfg, ov)
    say(f"solving {len(b.sessions)} sessions")
    limit = time_limit or cfg.solver_time_limit
    status, place, info = _solve_phases(b, b.cfg, limit, locked, prev, hints, say, control)
    if place is None:
        if info.get("cancelled"):
            raise PipelineError("stopped before any timetable was found", report=b.report, cancelled=True)
        problems = info.get("problems") or []
        if not problems and diagnose_on_fail:
            say("no timetable found — working out why")
            problems = diagnose.explain(b, locked, b.cfg.diagnose_seconds, say)
            if status == "UNKNOWN":
                problems.insert(0, f"No timetable found within {limit}s "
                                   f"(the search was not finished — a longer time limit may be enough).")
        raise PipelineError(f"no timetable found ({status})", problems, b.report)
    say("assigning rooms")
    room_of, home, fail = R.assign(b, place, info["elig"], fixed=fixed_rooms,
                                   prefer={s: r for s, r in (prev_rooms or {}).items()
                                           if prev and s in place and tuple(prev.get(s, ())) == place[s]})
    if fail and prev_rooms:        # keeping last run's rooms boxed something in: assign fresh
        room_of, home, fail = R.assign(b, place, info["elig"], fixed=fixed_rooms)
    say("verifying every rule")
    errs, stats = verify.check(b, place, room_of)
    stats.update({k: info[k] for k in ("status", "seconds", "objective", "bound", "moved_from_previous",
                                       "draft_seconds", "stop_reason") if k in info and info[k] is not None})
    stats["room_failures"] = len(fail)
    if info.get("cancelled"):
        stats["stopped_early"] = True
    return Timetable(b, place, room_of, home, locked=locked or {}), errs, stats
