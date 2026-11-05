"""Excel exports: Class TT, Lab TT, Classroom TT, Faculty (individual) TT and the run Report."""
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .verify import rule_table

F = "Arial"
FILL = {"TH": "DDEBF7", "LAB": "E2EFDA", "TUT": "FFF2CC", "EL": "EADCF4", "BLOCK": "D9D9D9", "HEAD": "1F3864"}
THIN = Side(style="thin", color="A6A6A6")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
FILES = {"class": "Class_TT.xlsx", "lab": "Lab_TT.xlsx", "room": "Classroom_TT.xlsx",
         "faculty": "Faculty_TT.xlsx", "report": "Report.xlsx"}


def safe_title(name, used):
    t = re.sub(r"[\\/*?:\[\]]", "-", name)[:31]
    base, i = t, 2
    while t.lower() in used:
        suf = f" ({i})"
        t = base[:31 - len(suf)] + suf
        i += 1
    used.add(t.lower())
    return t


def style_header(ws, row, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row, c)
        cell.font = Font(name=F, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=FILL["HEAD"])
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BOX


def cells_from_view(v):
    entries = defaultdict(list)
    for it in v["items"]:
        for k in range(it["dur"]):
            entries[(it["day"], it["start"] + k)].append(it)
    cells, done = {}, set()
    for (d, t), lst in sorted(entries.items()):
        if (d, t) in done:
            continue
        ids = sorted(i["sid"] for i in lst)
        nxt = entries.get((d, t + 1))
        span = 2 if nxt and sorted(i["sid"] for i in nxt) == ids and all(i["start"] == t and i["dur"] == 2
                                                                          for i in lst) else 1
        kinds = {i["kind"] for i in lst}
        kind = "EL" if "EL" in kinds else "LAB" if kinds == {"LAB"} else "TH" if "TH" in kinds else next(iter(kinds))
        cells[(d, t)] = ("\n".join(i["text"] for i in lst), kind, span)
        if span == 2:
            done.add((d, t + 1))
    return cells


def grid(ws, v, width=34, legend=""):
    days, slots, sh = v["days"], v["slots"], v["start_hour"]
    cells = cells_from_view(v)
    blocked = {tuple(x) for x in v.get("blocked", [])}
    ws["A1"] = v["title"]
    ws["A1"].font = Font(name=F, bold=True, size=14)
    ws["A2"] = v["subtitle"] + f" · {v['hours']} hrs/week" + (f" · {legend}" if legend else "")
    ws["A2"].font = Font(name=F, italic=True, size=9, color="595959")
    ws.cell(4, 1, "Time")
    for d, day in enumerate(days):
        ws.cell(4, d + 2, day)
    style_header(ws, 4, len(days) + 1)
    ws.column_dimensions["A"].width = 13
    for d in range(len(days)):
        ws.column_dimensions[get_column_letter(d + 2)].width = width
    skip = set()
    cpl = max(int(width * 1.15), 10)
    for t in range(slots):
        r = 5 + t
        c = ws.cell(r, 1, f"{sh + t:02d}:00-{sh + t + 1:02d}:00")
        c.font = Font(name=F, bold=True, size=9)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BOX
        lines = 1
        for d in range(len(days)):
            cell = ws.cell(r, d + 2)
            cell.border = BOX
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            cell.font = Font(name=F, size=8)
            if (d, t) in skip:
                continue
            if (d, t) in cells:
                text, kind, span = cells[(d, t)]
                cell.value = text
                cell.fill = PatternFill("solid", fgColor=FILL[kind])
                if span == 2 and t + 1 < slots:
                    ws.merge_cells(start_row=r, start_column=d + 2, end_row=r + 1, end_column=d + 2)
                    skip.add((d, t + 1))
                nl = sum(max(1, -(-len(line) // cpl)) for line in text.split("\n"))
                lines = max(lines, nl / span)
            elif (d, t) in blocked:
                cell.value = "blocked"
                cell.fill = PatternFill("solid", fgColor=FILL["BLOCK"])
                cell.font = Font(name=F, size=8, color="7F7F7F")
        ws.row_dimensions[r].height = max(30, 11 * lines + 6)
    ws.freeze_panes = "B5"


def index_sheet(ws, title, hdr, rows, widths):
    ws["A1"] = title
    ws["A1"].font = Font(name=F, bold=True, size=14)
    for i, h in enumerate(hdr):
        ws.cell(3, i + 1, h)
    style_header(ws, 3, len(hdr))
    for r, row in enumerate(rows, start=4):
        for i, val in enumerate(row[:-1]):
            c = ws.cell(r, i + 1, val)
            c.font = Font(name=F, size=10)
            c.border = BOX
        c = ws.cell(r, len(hdr), "open")
        c.hyperlink = f"#'{row[-1]}'!A1"
        c.font = Font(name=F, size=10, color="0563C1", underline="single")
        c.border = BOX
    for i, w in enumerate(widths):
        ws.column_dimensions[get_column_letter(i + 1)].width = w
    ws.freeze_panes = "A4"


def book_of(tt, kind, label, legend=""):
    wb = Workbook()
    idx = wb.active
    idx.title = "Index"
    used = {"index"}
    rows = []
    if kind == "class":
        ents = tt.divisions()
        for e in ents:
            v = tt.view("class", e["id"])
            name = safe_title(f"{e['programme']} S{e['sem']} {e['name'][-1]}", used)
            grid(wb.create_sheet(name), v, legend=legend)
            rows.append((e["name"], e["home_room"] or "—", v["hours"], name))
        index_sheet(idx, label, ["Division", "Home classroom", "Busy hrs/week", "Sheet"], rows, (30, 18, 15, 10))
    elif kind in ("lab", "room"):
        for e in tt.rooms(labs=kind == "lab"):
            v = tt.view(kind, e["id"])
            name = safe_title(e["id"], used)
            grid(wb.create_sheet(name), v, width=30, legend="grey = blocked in the lab grid" if v["blocked"] else "")
            rows.append((e["id"], e["capacity"], e["type"], e["floor"], e["hours"], name))
        index_sheet(idx, label, ["Room", "Capacity", "Type / dept", "Floor", "Hours booked", "Sheet"], rows,
                    (34, 10, 22, 16, 13, 10))
    return wb


def faculty_book(tt):
    b = tt.b
    wb = Workbook()
    idx = wb.active
    idx.title = "Load"
    used = {"load", "tba sessions"}
    sheet_of = {}
    for e in tt.faculty():
        v = tt.view("faculty", e["id"])
        sheet_of[e["id"]] = safe_title(e["id"], used)
        ex = b.extra_hours(e["id"])
        if ex:
            v["subtitle"] += f" · offered {ex} extra hrs"
        grid(wb.create_sheet(sheet_of[e["id"]]), v, width=30)
    idx["A1"] = "Faculty load — scheduled vs maximum"
    idx["A1"].font = Font(name=F, bold=True, size=14)
    idx["A2"] = "Max load and designation from the load sheet (or overrides). Over max = Scheduled − Max − Extra."
    idx["A2"].font = Font(name=F, italic=True, size=9)
    hdr = ["Faculty", "Designation", "Max load (hrs)", "Extra hrs offered", "Scheduled (hrs)", "Over max (hrs)",
           "Status", "Timetable"]
    for i, h in enumerate(hdr):
        idx.cell(4, i + 1, h)
    style_header(idx, 4, len(hdr))
    r = 5
    for f, d, mx, ex, h in b.load_report():
        for i, val in enumerate([f, d, mx, ex or 0, h]):
            idx.cell(r, i + 1, val).font = Font(name=F, size=10, color="0000FF" if i in (2, 3) else "000000")
        idx.cell(r, 6, f'=IF(C{r}="","",MAX(0,E{r}-C{r}-D{r}))').font = Font(name=F, size=10)
        idx.cell(r, 7, f'=IF(C{r}="","no max given",IF(F{r}>0,"OVER","ok"))').font = Font(name=F, size=10)
        c = idx.cell(r, 8, "open")
        c.hyperlink = f"#'{sheet_of[f]}'!A1"
        c.font = Font(name=F, size=10, color="0563C1", underline="single")
        for i in range(1, 9):
            idx.cell(r, i).border = BOX
        r += 1
    idx.cell(r + 1, 4, "Total scheduled").font = Font(name=F, bold=True)
    idx.cell(r + 1, 5, f"=SUM(E5:E{max(r - 1, 5)})").font = Font(name=F, bold=True)
    idx.cell(r + 2, 4, "Faculty over max").font = Font(name=F, bold=True)
    idx.cell(r + 2, 5, f'=COUNTIF(G5:G{max(r - 1, 5)},"OVER")').font = Font(name=F, bold=True)
    for col, w in zip("ABCDEFGH", (30, 22, 14, 16, 15, 14, 14, 11)):
        idx.column_dimensions[col].width = w
    idx.freeze_panes = "A5"
    session_table(wb.create_sheet("TBA sessions"), tt, [s for s in b.sessions if s.tba],
                  "Sessions with no faculty in the load sheet (to be assigned)")
    return wb


def session_table(ws, tt, ss, title):
    cfg = tt.cfg
    ws["A1"] = title
    ws["A1"].font = Font(name=F, bold=True, size=12)
    hdr = ["ID", "Programme", "Sem", "Course", "Type", "Elective", "Group", "Faculty", "Day", "Time", "Hours",
           "Room", "Size", "Locked", "Source"]
    for i, h in enumerate(hdr):
        ws.cell(3, i + 1, h)
    style_header(ws, 3, len(hdr))
    ss = sorted(ss, key=lambda s: (s.prog, s.sem, tt.place[s.sid], s.course))
    for r, s in enumerate(ss, start=4):
        d, h = tt.place[s.sid]
        vals = [s.sid, s.prog, s.sem, s.course, s.kind, s.elective or "", s.group_label, s.faculty, cfg.days[d],
                f"{cfg.start_hour + h:02d}:00-{cfg.start_hour + h + s.dur:02d}:00", s.dur, tt.room_of.get(s.sid),
                s.size, "yes" if s.sid in tt.locked else "", s.source]
        for i, val in enumerate(vals):
            ws.cell(r, i + 1, val).font = Font(name=F, size=9)
    for i, w in enumerate((6, 12, 5, 40, 6, 12, 42, 34, 6, 12, 6, 30, 6, 7, 18)):
        ws.column_dimensions[get_column_letter(i + 1)].width = w
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:O{3 + len(ss)}"


def report_book(tt, errs, stats, assumptions=()):
    b = tt.b
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "Timetable run — verification summary"
    ws["A1"].font = Font(name=F, bold=True, size=14)
    hdr = ["Rule", "Check", "Violations", "Result"]
    for i, h in enumerate(hdr):
        ws.cell(3, i + 1, h)
    style_header(ws, 3, 4)
    rt = rule_table(errs)
    for r, row in enumerate(rt, start=4):
        for i, val in enumerate([row["rule"], row["check"], row["violations"]]):
            ws.cell(r, i + 1, val).font = Font(name=F, size=10)
        ws.cell(r, 4, f'=IF(C{r}=0,"PASS","FAIL")').font = Font(name=F, size=10, bold=True)
        for i in range(1, 5):
            ws.cell(r, i).border = BOX
    r = 5 + len(rt)
    labels = {"sessions": "Sessions", "hours": "Teaching hours / week", "tba_hours": "Hours with faculty TBA",
              "saturday_hours": "Saturday hours used", "division_idle_hours": "Idle hours inside class days",
              "classroom_use_pct": "Classroom utilisation (%)",
              "faculty_idle_hours": "Faculty idle hours (beyond one free hour a day)",
              "faculty_single_class_days": "Faculty days with only one class",
              "faculty_max_hours_in_a_day": "Most hours any faculty teaches in a day",
              "moved_from_previous": "Sessions moved vs the previous run", "status": "Solver status",
              "seconds": "Solver seconds", "objective": "Score (lower = better)"}
    for k, lab in labels.items():
        if k in stats:
            ws.cell(r, 2, lab).font = Font(name=F, size=10)
            ws.cell(r, 3, stats[k]).font = Font(name=F, size=10)
            r += 1
    for col, w in zip("ABCD", (8, 62, 14, 10)):
        ws.column_dimensions[col].width = w

    ws = wb.create_sheet("Settings used")
    ws["A1"] = "Settings and assumptions used in this run"
    ws["A1"].font = Font(name=F, bold=True, size=14)
    r = 3
    for k, val in b.cfg.to_dict().items():
        if k == "curricula":
            val = ", ".join(val) + " (course structure drives these programmes)"
        ws.cell(r, 1, k).font = Font(name=F, size=10, bold=True)
        c = ws.cell(r, 2, str(val))
        c.font = Font(name=F, size=10)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    for a in assumptions:
        r += 1
        c = ws.cell(r, 2, a)
        c.font = Font(name=F, size=10)
        c.alignment = Alignment(wrap_text=True)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 110

    ws = wb.create_sheet("Data problems")
    for i, h in enumerate(["Level", "Area", "Message"]):
        ws.cell(1, i + 1, h)
    style_header(ws, 1, 3)
    for r, (lvl, area, msg) in enumerate(sorted(b.report, key=lambda x: x[0] != "warn"), start=2):
        for i, val in enumerate((lvl.upper(), area, msg.replace("#REF!", "#REF"))):
            c = ws.cell(r, i + 1, val)
            c.font = Font(name=F, size=9, color="C00000" if lvl == "warn" and i == 0 else "000000")
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABC", (8, 12, 140)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    ws = wb.create_sheet("Violations")
    for i, h in enumerate(["Rule", "Session ID", "Detail"]):
        ws.cell(1, i + 1, h)
    style_header(ws, 1, 3)
    r = 2
    for key, lst in errs.items():
        for e in lst:
            for i, val in enumerate((key, e.get("sid"), e.get("msg"))):
                ws.cell(r, i + 1, val).font = Font(name=F, size=9)
            r += 1
    if r == 2:
        ws.cell(2, 1, "No violations").font = Font(name=F, size=10, bold=True)
    for col, w in zip("ABC", (34, 11, 100)):
        ws.column_dimensions[col].width = w

    session_table(wb.create_sheet("All sessions"), tt, [s for s in b.sessions if s.sid in tt.place],
                  "Every scheduled session (flat list)")
    return wb


ASSUMPTIONS = [
    "Elective options of one basket run in parallel; students merged from another programme sit in the option's "
    "last section/batch, so only those sessions block their own class.",
    "Lab colour grids: green = free, anything else = blocked; labs without a grid are free all week.",
    "Over-max faculty keep the sheet's assignments (dropping hours would leave classes untaught); see Faculty_TT > Load.",
    "Division strength comes from settings/overrides (the load sheet has none).",
]


def write_all(tt, errs, stats, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    leg = "blue = lecture, green = lab, yellow = tutorial, purple = elective (attend your option)"
    book_of(tt, "class", "Class Timetables", legend=leg).save(out / FILES["class"])
    book_of(tt, "lab", "Lab Timetables").save(out / FILES["lab"])
    book_of(tt, "room", "Classroom Timetables").save(out / FILES["room"])
    faculty_book(tt).save(out / FILES["faculty"])
    report_book(tt, errs, stats, ASSUMPTIONS).save(out / FILES["report"])
    z = out / "timetables.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in FILES.values():
            zf.write(out / f, f)
    return {k: str(out / f) for k, f in FILES.items()} | {"all": str(z)}
