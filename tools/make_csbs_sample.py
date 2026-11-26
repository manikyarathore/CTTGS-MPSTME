"""Build the B.Tech CSBS even-term sample set (Sem IV and VI) from the department's service request sheet.

    python tools/make_csbs_sample.py "2026-27_Even_Semester_Load_Distribution_and_Service_Request_Sheet.xlsx"
        -> sample_data/csbs_even/  (4 files, ready to upload)

Rules from the department (Nov 2026):
  * Sem IV and VI only; Coursera and Design Experience are not timetabled
  * classroom E.CR.404; labs E.CL.802 and E.CL.705 (seats from the college seating files)
  * Dr. Shubha Puthran (HoD) and Dr. Poulami Das prefer to teach 8:00-10:00
  * Thursday 12:00-13:00: departmental meeting, no classes
"""
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import convert_service_request as conv      # noqa: E402

OUT = ROOT / "sample_data" / "csbs_even"
PROG = "CSBS"
CLASSROOMS = [("E.CR.404", 68, "STEP", "4th")]                    # from CR_details.xlsx
LABS = [("Computer Lab 27", 30, "EIGHTH FLOOR", "CSBS", "E. CL 802"),  # from the labs seating file
        ("Computer Lab 25", 40, "SEVENTH FLOOR", "CSBS", "E. CL 705")]
PREFER_8_10 = ["Dr. Shubha Puthran", "Dr. Poulami Das"]
HOD = "Dr. Shubha Puthran"
BOLD = Font(bold=True)


def classrooms():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CR details"
    ws.append(["Room No.", "Capacity", "Room Type", "Floor"])
    for row in CLASSROOMS:
        ws.append(list(row))
    al = wb.create_sheet("Room allocation")
    al.append(["Programme", "Room"])
    al.append([PROG, ", ".join([c[0] for c in CLASSROOMS] + [l[4].replace(" ", "").replace("E.CL", "E.CL.")
                                                            for l in LABS])])
    al.append([])
    al.append(["Rooms listed here belong to the programme: no other programme may use them."])
    for s in wb.worksheets:
        for c in s[1]:
            c.font = BOLD
    wb.save(OUT / "Classrooms_CSBS.xlsx")


def labs():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Labs summary"
    ws.cell(1, 2, "Computer labs (no weekly grid: free all week)").font = BOLD
    hdr = ["Sr. No.", "Labs Name", "Total Capacity", "Floor", "School", "Department", "New Name"]
    for i, t in enumerate(hdr, 2):
        ws.cell(2, i, t).font = BOLD
    for k, (name, cap, floor, dept, code) in enumerate(LABS, 1):
        for i, v in enumerate([k, name, cap, floor, "MPSTME", dept, code], 2):
            ws.cell(2 + k, i, v)
    wb.save(OUT / "Labs_CSBS.xlsx")


def availability():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Unavailable hours"
    ws.append(["Faculty", "Day", "From", "To", "Reason", "Type"])
    ws.append(["All faculty", "Thu", "12:00", "13:00", "Departmental meeting", "Unavailable"])
    for f in PREFER_8_10:
        ws.append([f, "All", "8:00", "10:00", "Prefers to teach 8-10", "Prefers"])
    for c in ws[1]:
        c.font = BOLD
    how = wb.create_sheet("How to fill")
    for line in ["One row per period.",
                 "Faculty: a name as in the load sheet, or 'All faculty' for everyone (e.g. a department meeting).",
                 "Day: Mon, Tue, Wed, Thu, Fri, Sat, or All (every teaching day).",
                 "From / To: clock time like 8:00, 14:00 or 2 pm. Leave both empty for the whole day.",
                 "Type: Unavailable (default) = never teaches then. Prefers = would like to teach then; the "
                 "generator puts as many of their classes there as it can."]:
        how.append([line])
    wb.save(OUT / "Faculty_availability_CSBS.xlsx")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    OUT.mkdir(parents=True, exist_ok=True)
    conv.main([sys.argv[1], str(OUT / "Load_allocation_CSBS_even.xlsx"), "--sheet", "CSBS", "--programme", PROG,
               "--sems", "IV,VI", "--hod", HOD])
    classrooms()
    labs()
    availability()
    print(f"written to {OUT}")
