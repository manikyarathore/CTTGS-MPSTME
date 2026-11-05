"""Timetable views (class / lab / classroom / faculty) shared by the API and the Excel export."""
from collections import defaultdict

KIND_WORD = {"TH": "lecture", "LAB": "lab", "TUT": "tutorial"}


class Timetable:
    """A solved timetable: builder + placements + rooms."""

    def __init__(self, b, place, room_of, home, locked=None):
        self.b, self.place, self.room_of, self.home = b, place, room_of, home
        self.locked = set(locked or ())
        self.cfg = b.cfg

    # ------------------------------------------------------------------ lists
    def divisions(self):
        out = []
        for co in sorted(self.b.cohorts.values(), key=lambda c: (c.prog, c.sem)):
            for d in range(co.n_div):
                out.append({"id": f"{co.cid}|{d}", "name": co.div_name(d), "programme": co.prog, "sem": co.sem,
                            "home_room": self.home.get((co.cid, d)), "batches": co.nb, "size": co.size})
        return out

    def rooms(self, labs=False):
        src = self.b.labs if labs else self.b.rooms
        hrs = defaultdict(int)
        for s in self.b.sessions:
            hrs[self.room_of.get(s.sid)] += s.dur
        return [{"id": r.code, "name": r.code, "capacity": r.cap, "type": r.style, "floor": r.floor, "pool": r.pool,
                 "hours": hrs.get(r.code, 0)} for r in sorted(src, key=lambda r: (r.pool, r.code))]

    def faculty(self):
        hrs = defaultdict(int)
        for s in self.b.sessions:
            if not s.tba:
                hrs[s.faculty] += s.dur
        return [{"id": f, "name": f, "hours": h, "max_load": self.b.maxload.get(f),
                 "designation": self.b.desig.get(f, "")} for f, h in sorted(hrs.items(), key=lambda x: -x[1])]

    # ------------------------------------------------------------------ one grid
    def _item(self, s, text):
        d, h = self.place[s.sid]
        return {"sid": s.sid, "course": s.course, "kind": "EL" if s.elective else s.kind, "type": s.kind,
                "start": h, "dur": s.dur, "faculty": s.faculty, "tba": s.tba, "room": self.room_of.get(s.sid),
                "group": s.group_label, "elective": s.elective, "locked": s.sid in self.locked, "text": text}

    def view(self, kind, key):
        b, S = self.b, self.b.sessions
        fs = lambda s: "TBA" if s.tba else s.faculty
        items = []
        if kind == "class":
            cid, dv = key.rsplit("|", 1)
            dv = int(dv)
            co = next(c for c in b.cohorts.values() if c.cid == cid)
            units = {(cid, dv, x) for x in range(co.nb)}
            for s in S:
                if s.sid not in self.place:
                    continue
                direct = units & set(s.units)
                if direct:
                    if s.kind == "TH":
                        txt = f"{s.course}\n{fs(s)} · {self.room_of.get(s.sid)}"
                    else:
                        bt = ",".join(f"B{u[2] + 1}" for u in sorted(direct))
                        txt = f"{bt}: {s.course} ({KIND_WORD[s.kind]}) · {fs(s)} · {self.room_of.get(s.sid)}"
                    items.append(self._item(s, txt))
                elif any(k[:2] == (co.prog, co.sem) for k in s.keys):
                    txt = f"{s.elective}: {s.group_label.split(' [')[0]} ({KIND_WORD[s.kind]}) · {fs(s)} · " \
                          f"{self.room_of.get(s.sid)}"
                    items.append(self._item(s, txt))
            title = f"Class Timetable — {co.div_name(dv)}"
            sub = f"Home classroom {self.home.get((cid, dv), '—')} · {co.nb} lab batches · {co.size} students"
        elif kind in ("lab", "room"):
            r = next(r for r in b.labs + b.rooms if r.code == key)
            for s in S:
                if self.room_of.get(s.sid) == key and s.sid in self.place:
                    items.append(self._item(s, f"{s.course} ({KIND_WORD[s.kind]})\n{s.group_label}\n{fs(s)}"))
            owner = [k for k, v in self.home.items() if v == key]
            title = f"{'Lab' if r.kind == 'LAB' else 'Classroom'} Timetable — {key}"
            sub = f"Capacity {r.cap} · {r.style} · {r.floor}" + (
                f" · home room of {owner[0][0]} Div {chr(65 + owner[0][1])}" if owner else "")
        elif kind == "faculty":
            for s in S:
                if s.faculty == key and s.sid in self.place:
                    items.append(self._item(s, f"{s.course} ({KIND_WORD[s.kind]})\n{s.group_label}\n"
                                               f"{self.room_of.get(s.sid)}"))
            mx = b.maxload.get(key)
            title = f"Individual Timetable — {key}"
            sub = f"{b.desig.get(key, '')} · {sum(i['dur'] for i in items)} hrs/week" + \
                  (f" · max load {mx}" if mx else "")
        else:
            raise KeyError(kind)
        cells = defaultdict(list)
        for it in items:
            d, h = self.place[it["sid"]]
            it["day"] = d
            cells[(d, h)].append(it)
        blocked = []
        if kind == "lab":
            r = next(r for r in b.labs if r.code == key)
            blocked = sorted([d, t] for d in range(len(self.cfg.days)) for t in range(self.cfg.slots)
                             if (d, t) not in r.avail)
        return {"title": title, "subtitle": sub, "days": self.cfg.days, "start_hour": self.cfg.start_hour,
                "slots": self.cfg.slots, "items": items, "blocked": blocked,
                "hours": len({(i["day"], i["start"] + k) for i in items for k in range(i["dur"])})}

    def all_views(self):
        out = {"class": [(d["id"], d["name"]) for d in self.divisions()],
               "lab": [(r["id"], r["name"]) for r in self.rooms(labs=True)],
               "room": [(r["id"], r["name"]) for r in self.rooms()],
               "faculty": [(f["id"], f["name"]) for f in self.faculty()]}
        return out
