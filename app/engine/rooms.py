"""Give every placed session a room. The solver's counting constraints guarantee enough rooms
of the right kind in each slot; this pass picks which one (home classroom first, same lab all term)."""
from collections import defaultdict


def home_rooms(b):
    """one classroom per division: its programme's own classrooms first, then shared ones (biggest kept spare)"""
    own = getattr(b, "prog_rooms", {}) or {}
    owned = {c for v in own.values() for c in v}
    cohorts = sorted(b.cohorts.values(), key=lambda c: (c.prog not in own, c.prog, c.sem))
    divs = [(co, d) for co in cohorts if co.prog not in b.cfg.other_department_programmes for d in range(co.n_div)]
    free = sorted(b.rooms, key=lambda r: (r.cap, r.code))
    out = {}
    for co, d in divs:
        mine = [r for r in free if r.code in own.get(co.prog, ())] + [r for r in free if r.code not in owned]
        if mine:
            out[(co.cid, d)] = mine[0].code
            free.remove(mine[0])
    return out


def assign(b, place, elig, fixed=None, prefer=None):
    """fixed: {sid: room} chosen by hand (kept when still valid); prefer: {sid: room} soft wish (previous run)"""
    S = b.sessions
    fixed = fixed or {}
    home = home_rooms(b)
    home_set = set(home.values())
    used = defaultdict(dict)
    room_of, failures, pref_lab = {}, [], {}

    def slots(s):
        d, h = place[s.sid]
        return [(d, h + k) for k in range(s.dur)]

    def free(r, s):
        return all(sl in r.avail and r.code not in used[sl] for sl in slots(s))

    def take(s, r):
        for sl in slots(s):
            used[sl][r.code] = s.sid
        room_of[s.sid] = r.code

    for wish in (fixed, prefer or {}):            # hand-picked rooms first, then last run's rooms
        for s in S:
            code = wish.get(s.sid)
            if code and s.sid not in room_of:
                r = next((r for r in elig[s.sid] if r.code == code), None)
                if r and free(r, s):
                    take(s, r)

    labs = sorted((s for s in S if s.kind == "LAB" and s.sid not in room_of),
                  key=lambda s: (len(elig[s.sid]), -s.size))
    for s in labs:
        cand = [r for r in elig[s.sid] if free(r, s)]
        if not cand:
            failures.append(s)
            continue
        prev = pref_lab.get(s.spread_key)
        cand.sort(key=lambda r: (r.code != prev, r.style.upper() != "COMPUTER", r.cap, r.code))
        take(s, cand[0])
        pref_lab[s.spread_key] = cand[0].code

    cr = [s for s in S if s.pool == "CR" and s.sid not in room_of]
    for s in cr:
        hr = home.get(s.home_div) if s.home_div else None
        if s.kind == "TH" and hr:
            r = next((r for r in elig[s.sid] if r.code == hr), None)
            if r and free(r, s):
                take(s, r)
    rest = sorted((s for s in cr if s.sid not in room_of), key=lambda s: (len(elig[s.sid]), -s.size))
    for s in rest:
        owner = home.get((s.units[0][0], s.units[0][1])) if s.units else None
        cand = [r for r in elig[s.sid] if free(r, s)]
        if not cand:
            failures.append(s)
            continue
        cand.sort(key=lambda r: (r.kind != "CR", r.code != owner, r.code in home_set, r.cap, r.code))
        take(s, cand[0])
    return room_of, home, failures
