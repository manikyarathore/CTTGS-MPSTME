"""Build a complete, clean sample data set from the real MPSTME files (sample_data/original/).

What it fixes, so the generator can be tested end to end until the college sends the full data:
  * every course hour has a faculty member (no TBA): spare capacity of existing faculty first, then new
    clearly-named sample faculty ("Prof. Sample Alpha", ...)
  * nobody is above max load + 2 extra hours (hours are moved to faculty with spare capacity)
  * CSBS courses that were only in the other term's sheet or only in the course structure get their own rows
  * missing CSBS elective options are added
  * broken #REF! cells are cleared, odd practical hours rounded up to whole 2-hour labs
  * a "Class strength" sheet (students per division) is added
  * the lab file gets a Chemistry Lab and an Engineering Drawing Hall
  * a faculty availability workbook is written

Run:  python tools/make_sample_data.py      (writes the *_sample.xlsx files into sample_data/)
"""
import hashlib
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.engine import ingest as I, sessions as SS  # noqa: E402
from app.engine.settings import Inputs, Settings  # noqa: E402

ORIG, OUT = ROOT / "sample_data" / "original", ROOT / "sample_data"
SRC_ROOMS, SRC_LABS = ORIG / "CR_details.xlsx", ORIG / "Lab MPSTME _2026-27 ODD SEM.xlsx"
SRC_LOAD = ORIG / "Load allocation 2023-24.xlsx"
F_ROOMS, F_LABS = OUT / "Classrooms_sample.xlsx", OUT / "Labs_sample.xlsx"
F_LOAD, F_AVAIL = OUT / "Load_allocation_sample.xlsx", OUT / "Faculty_availability_sample.xlsx"

NEW_NAMES = ("Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliet Kilo Lima Mike November Oscar Papa "
             "Quebec Romeo Sierra Tango Uniform Victor Whiskey Xray Yankee Zulu Amber Beryl Cobalt Indigo Jasper "
             "Coral Ivory Olive Saffron Topaz Umber Violet Hazel Maple Cedar Willow Aspen Birch Rowan Sage Linden "
             "Juniper Laurel Myrtle").split()
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII"]
DE_OPTIONS = {1: ["Machine Learning", "Cloud Computing"], 2: ["Deep Learning", "Big Data Analytics"],
              3: ["Natural Language Processing", "Blockchain Technology"], 4: ["Computer Vision", "Quantum Computation"],
              5: ["Generative AI", "Cyber Forensics"], 6: ["Edge Computing", "Recommender Systems"]}
MAX_NEW = 16
new_faculty = []


def num(v):
    return v if isinstance(v, (int, float)) else 0


def inputs(load):
    return Inputs(str(F_ROOMS), str(F_LABS), [str(load)])


# --------------------------------------------------------------------------- rooms and labs
ROOM_ALLOCATION = [  # rooms a programme owns; every other room is shared by everyone
    ("CSBS", "E.CR.604, E.CR.605, E.CR.606"), ("CSBS", "E.CL.601, E.CL.602"),
    ("MCA", "E.CR.701, E.CR.702"), ("MCA", "E.CL.701, E.CL.702"),
]


def add_room_allocation():
    wb = openpyxl.load_workbook(F_ROOMS)
    if "Room allocation" in wb.sheetnames:
        del wb["Room allocation"]
    ws = wb.create_sheet("Room allocation")
    ws.append(["Programme", "Room"])
    for c in (1, 2):
        ws.cell(1, c).font = Font(bold=True, color="FFFFFF")
        ws.cell(1, c).fill = PatternFill("solid", fgColor="3B2350")
    for row in ROOM_ALLOCATION:
        ws.append(list(row))
    ws.append([])
    ws.append(["Rooms not listed here are shared: any programme may use them. A programme with no rows uses only "
               "shared rooms."])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 16, 40
    wb.save(F_ROOMS)


def make_rooms_and_labs():
    shutil.copy2(SRC_ROOMS, F_ROOMS)
    add_room_allocation()
    wb = openpyxl.load_workbook(SRC_LABS, data_only=True)
    ws = wb["Labs summary"]
    r0 = next(r for r in range(1, 20) if ws.cell(r, 15).value and "labs name" in str(ws.cell(r, 15).value).lower())
    r = r0 + 1
    while ws.cell(r, 15).value:
        r += 1
    n = num(ws.cell(r - 1, 12).value)
    for i, row in enumerate([("SECOND FLOOR", "MPSTME", "Chemistry Lab", 36, "BSH", "Sample assistant"),
                             ("SECOND FLOOR", "MPSTME", "Engineering Drawing Hall", 66, "BSH", "Sample assistant")]):
        ws.cell(r + i, 12, n + 1 + i)
        for j, v in enumerate(row):
            ws.cell(r + i, 13 + j, v)
    wb.save(F_LABS)


# --------------------------------------------------------------------------- load workbook helpers
class Sheet:
    def __init__(self, wb, ls):
        self.ws, self.ls, self.m = wb[ls.name], ls, ls.meta
        self.cols = self.m["cols"]
        self.fac = dict(self.m["fac_cols"])            # name -> T column (P is the next one)

    def last_col(self):
        last = 0
        for row in self.ws.iter_rows(min_row=1, max_row=self.ws.max_row):
            for c in row:
                if c.value not in (None, "") and c.column > last:
                    last = c.column
        return last

    def add_faculty(self):
        name = f"Prof. Sample {NEW_NAMES[len(new_faculty)]}"
        new_faculty.append(name)
        c = self.last_col() + 1
        ws, m = self.ws, self.m
        ws.cell(m["r0"], c, name)
        if m["r0"] + 1 < m["tp_row"]:
            ws.cell(m["r0"] + 1, c, "AP")
        ws.cell(m["tp_row"], c, "T")
        ws.cell(m["tp_row"], c + 1, "P")
        if m["max_row"]:
            ws.cell(m["max_row"], c, MAX_NEW)
        self.fac[name] = c
        return name

    def get(self, row, f, kind):
        return num(self.ws.cell(row, self.fac[f] + (kind == "P")).value)

    def add(self, row, f, kind, hrs):
        c = self.fac[f] + (kind == "P")
        v = num(self.ws.cell(row, c).value) + hrs
        self.ws.cell(row, c).value = v if v else None     # ws.cell(r, c, None) would leave the old value

    def append_row(self, course, prog, sem, th, div, pr, tut, nb):
        r = self.ws.max_row + 1
        vals = {"course": course, "prog": prog, "sem": sem, "th": th, "div": div, "pr": pr, "tut": tut, "nb": nb}
        for k, v in vals.items():
            if self.cols.get(k):
                self.ws.cell(r, self.cols[k], v)
        if self.cols.get("pend"):
            self.ws.cell(r, self.cols["pend"], 0)
            self.ws.cell(r, self.cols["pend"] + 1, 0)
        return r


def read(path):
    rep = []
    sheets, _, _ = I.read_load_workbook(path, rep)
    return {s.name: s for s in sheets}


def clean_cells(wb, sheets):
    """#REF! leftovers -> 0, odd practical hours -> whole labs, assignments on rows without hours removed,
    old-curriculum CSBS seats dropped from elective names, a max load for everyone"""
    import re
    for ls in sheets.values():
        ws, cols, m = wb[ls.name], ls.meta["cols"], ls.meta
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.strip().startswith("#"):
                    c.value = 0
        good = {r.row: r for r in ls.rows}
        fac_cells = [c for c in m["fac_cols"].values()] + [c + 1 for c in m["fac_cols"].values()]
        for r in range(m["tp_row"] + 1, ws.max_row + 1):
            course = ws.cell(r, cols["course"]).value
            if not isinstance(course, str) or not course.strip():
                continue
            if re.search(r"total load|allocated load|color code|division pending", course.lower()):
                continue
            lr = good.get(r)
            if lr is None or SS.Builder.hours(lr) == 0:          # no hours: nothing to teach
                for c in fac_cells:
                    ws.cell(r, c).value = None
            new = re.sub(r"\s*\+\s*\d+\s*\(CSBS\)", "", course)
            if new != course:
                ws.cell(r, cols["course"]).value = new
        for r in ls.rows:
            if cols["pr"] and r.pr % 2:
                ws.cell(r.row, cols["pr"], r.pr + 1)
        if m["max_row"]:
            for n, c in m["fac_cols"].items():
                if n not in ls.maxload:
                    ws.cell(m["max_row"], c).value = MAX_NEW


def add_csbs_rows(wb, path):
    """CSBS courses taken from the other term's sheet or from the credit rule get rows of their own"""
    sheets = read(path)
    for term in ("ODD", "EVEN"):
        cfg = Settings(term=term)
        b = SS.Builder(inputs(path), cfg)
        prim = next(s for s in sheets.values() if s.parity == cfg.sem_parity)
        sh = Sheet(wb, prim)
        src = {(s.name, r.row): r for s in sheets.values() for r in s.rows}
        core, elec = b.curriculum_rows("CSBS", cfg.curricula["CSBS"])
        added = 0
        for r in core:
            s0 = src.get((r.sheet, r.row))
            if r.sheet == prim.name and s0 is not None and s0.sem == r.sem:
                continue
            sh.append_row(r.course, "CSBS", r.sem, r.th, 1, r.pr + r.pr % 2, r.tut, 2)
            added += 1
        for sem, lab, rows in elec:
            k = int(lab.split("-")[1])
            if all(r.sheet == prim.name for r in rows):
                continue
            credits = next(c for n, c in cfg.curricula["CSBS"][str(sem)] if SS.elective_label(n) == lab)
            th, pr = cfg.hours_from_credits(credits)
            names = [SS.strip_elective(SS.clean_course(r.course)) for r in rows if r.sheet != "credit rule"] \
                or DE_OPTIONS[k]
            for nm in names:
                sh.append_row(f"DE-{ROMAN[k]} {nm}", "CSBS", sem, th, 1, pr, 0, 1)
                added += 1
        print(f"  {term}: {added} CSBS rows added to '{prim.name}'")


def spare(f, load, maxl):
    return maxl.get(f, MAX_NEW) - load.get(f, 0)


def pick(sh, row_fac, need, load, maxl, avoid=()):
    """faculty in this row first, then whoever has the most spare hours; a new sample faculty if nobody fits"""
    cands = [f for f in row_fac if f in sh.fac and f not in avoid and spare(f, load, maxl) >= need]
    if not cands:
        cands = sorted((f for f in sh.fac if f not in avoid and spare(f, load, maxl) >= need),
                       key=lambda f: -spare(f, load, maxl))
    if cands:
        return cands[0]
    f = sh.add_faculty()
    maxl[f] = MAX_NEW
    return f


def balance(wb, path):
    """one pass per term: fill TBA hours, then move hours off anyone above max + 2. Returns work left."""
    sheets = read(path)
    left = 0
    for term in ("ODD", "EVEN"):
        cfg = Settings(term=term)
        b = SS.build(inputs(path), cfg)
        prim = next(s for s in sheets.values() if s.parity == cfg.sem_parity)
        sh = Sheet(wb, prim)
        rows = {r.row: r for r in prim.rows}
        load = defaultdict(int, {f: h for f, d, mx, ex, h in b.load_report()})
        maxl = dict(prim.maxload)
        need = defaultdict(lambda: {"T": 0, "P": 0})
        for s in b.sessions:
            if s.tba:
                sheet, _, row = s.source.rpartition(" r")
                if sheet == prim.name:
                    need[int(row)]["T" if s.kind == "TH" else "P"] += s.dur
                else:
                    print("  !! TBA from", s.source, s.course)
        for row, n in sorted(need.items()):
            fac = [f for f, t, p in rows[row].faculty] if row in rows else []
            for kind, step in (("T", 1), ("P", 2)):
                h = n[kind]
                while h > 0:
                    k = min(step, h)
                    f = pick(sh, fac, k, load, maxl)
                    sh.add(row, f, kind, k)
                    load[f] += k
                    h -= k
        over = b.overloaded()
        for f, mx, h, allowed in over:
            excess = h - allowed
            for r in prim.rows:
                if excess <= 0 or f not in sh.fac:
                    break
                for kind, step in (("T", 1), ("P", 2)):
                    while excess > 0 and sh.get(r.row, f, kind) >= step:
                        g = pick(sh, [x for x, t, p in r.faculty], step, load, maxl, avoid=(f,))
                        sh.add(r.row, f, kind, -step)
                        sh.add(r.row, g, kind, step)
                        load[g] += step
                        load[f] -= step
                        excess -= step
        tba = sum(s.dur for s in b.sessions if s.tba)
        print(f"  {term}: {tba} TBA hrs filled, {len(over)} over max+2 fixed")
        left += tba + len(over)
    return left


def add_strength_sheet(wb, path):
    ws = wb.create_sheet("Class strength")
    hdr = ["Programme", "Sem", "Divisions", "Students per division"]
    ws.append(hdr)
    for c in range(1, 5):
        ws.cell(1, c).font = Font(bold=True, color="FFFFFF")
        ws.cell(1, c).fill = PatternFill("solid", fgColor="3B2350")
    seen = set()
    for term in ("ODD", "EVEN"):
        b = SS.build(inputs(path), Settings(term=term))
        for co in sorted(b.cohorts.values(), key=lambda c: (c.prog, c.sem)):
            if co.cid in seen:
                continue
            seen.add(co.cid)
            # 54..64 students, steady per class; a lab batch must still fit a 32-seat lab
            n = 54 + int(hashlib.md5(co.cid.encode()).hexdigest(), 16) % 11
            n = min(n, 32 * co.nb)
            ws.append([co.prog, co.sem, co.n_div, n])
    for c, w in zip("ABCD", (18, 6, 10, 22)):
        ws.column_dimensions[c].width = w
    print(f"  class strength for {len(seen)} classes")


def make_availability(path):
    """a realistic mix: visiting faculty on two days, a weekly meeting, a research half-day, a late start"""
    sheets = read(path)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Unavailable hours"
    ws.append(["Faculty", "Day", "From", "To", "Reason"])
    for c in range(1, 6):
        ws.cell(1, c).font = Font(bold=True, color="FFFFFF")
        ws.cell(1, c).fill = PatternFill("solid", fgColor="3B2350")
    rows = []
    for ls in sorted(sheets.values(), key=lambda s: s.name):
        b = SS.build(inputs(path), Settings(term="ODD" if ls.parity else "EVEN"))
        load = {f: h for f, d, mx, ex, h in b.load_report()}
        fac = sorted((f for f in ls.maxload if 4 <= load.get(f, 0) <= 12 and not f.startswith("Prof. Sample")),
                     key=lambda f: hashlib.md5(f.encode()).hexdigest())[:6]
        plan = [("Mon", "8:00", "10:00", "Department meeting"), ("Fri", "14:00", "18:00", "Research half-day"),
                ("Wed", "16:00", "18:00", "PhD coursework"), ("Tue", "8:00", "11:00", "Late start (travel)"),
                ("Thu", "12:00", "14:00", "Admin duty"), ("Sat", "", "", "Not on Saturdays")]
        for f, (d, a, z, why) in zip(fac, plan):
            rows.append([f, d, a, z, why])
    for r in rows:
        ws.append(r)
    ws.append(["Prof. Sample Alpha", "All", "17:00", "18:00", "Leaves early every day"])
    for c, w in zip("ABCDE", (30, 8, 8, 8, 26)):
        ws.column_dimensions[c].width = w
    note = wb.create_sheet("How to fill")
    for line in ["One row per period a faculty member is NOT available.",
                 "Day: Mon, Tue, Wed, Thu, Fri, Sat, or All (every teaching day).",
                 "From / To: clock time like 8:00, 14:00 or 2 pm. Leave both empty for the whole day.",
                 "Faculty names must match the load allocation sheet (titles like Dr./Prof. may differ)."]:
        note.append([line])
    note.column_dimensions["A"].width = 95
    wb.save(F_AVAIL)
    print(f"  availability: {len(rows) + 1} rows")


def main():
    print("rooms and labs")
    make_rooms_and_labs()
    print("load allocation")
    wb = openpyxl.load_workbook(SRC_LOAD, data_only=True)       # values only: formulas in the original are broken
    tmp = Path(tempfile.mkdtemp()) / "load.xlsx"
    wb.save(tmp)
    clean_cells(wb, read(tmp))
    wb.save(tmp)
    add_csbs_rows(wb, tmp)
    wb.save(tmp)
    for i in range(12):
        left = balance(wb, tmp)
        wb.save(tmp)
        if not left:
            break
    else:
        raise SystemExit("could not balance the load")
    add_strength_sheet(wb, tmp)
    wb.save(F_LOAD)
    print(f"  {len(new_faculty)} sample faculty added: {', '.join(new_faculty)}")
    make_availability(F_LOAD)
    print("written:", *(p.name for p in (F_ROOMS, F_LABS, F_LOAD, F_AVAIL)))


if __name__ == "__main__":
    main()

