# MPSTME Timetable Generator — backend

Upload the **classroom**, **lab** and **load-allocation** workbooks (plus an optional **faculty availability**
sheet) → get a clash-free timetable for the whole college (Class, Lab, Classroom and Faculty timetables + a
verification report). Works as a **website** or as an **offline desktop app** — same code.

## Input files
`sample_data/` has a complete set to test with (`tools/make_sample_data.py` builds it from the college's real files
in `sample_data/original/`, filling every gap):

| File | Holds |
|---|---|
| `Classrooms_sample.xlsx` | Room No., Capacity, Room Type (STEP/FLAT), Floor; optional **Room allocation** sheet (Programme, Room): rooms a programme owns. Unlisted rooms are shared; a programme with no rows uses only shared rooms |
| `Labs_sample.xlsx` | lab tables (Labs Name, Total Capacity, School, Department) + weekly colour grids (green = free) |
| `Load_allocation_sample.xlsx` | odd and even term sheets: course, programme, sem, Th, Div, Practical, Tutorial, batches, faculty T/P hours, max load row; a **Class strength** sheet (Programme, Sem, Students per division) |
| `Faculty_availability_sample.xlsx` | optional: Faculty, Day (or All), From, To [, Type] — hours a faculty member can't teach. Faculty **All faculty** = everyone (e.g. a department meeting: no classes then). Type **Prefers** = hours they would like to teach in (a wish the generator tries to meet) |

**B.Tech CSBS, even term 2026-27 (Sem IV + VI):** `sample_data/csbs_even/` has the four files, ready to upload
(set the term to **EVEN**). Built by `tools/make_csbs_sample.py` from the department's service request sheet:
classroom E.CR.404, labs E.CL.802 (30 seats) and E.CL.705 (40 seats), both locked to CSBS; Thursday 12-1
department meeting; Dr. Shubha Puthran (HoD) and Dr. Poulami Das prefer 8-10; Coursera and Design Experience
are not timetabled. The maximum-load row is empty: fill each teacher's maximum load for the "max load + 2" check.

**Department service request sheets** (one row per course, faculty names written in) are converted with
`python tools/convert_service_request.py SHEET.xlsx OUT.xlsx --sheet CSBS --sems IV,VI` into the load-allocation
layout above. The converted file also has a **Course structure** sheet (Programme, Sem, Course, Credits); when a
load file has one, it replaces the built-in curriculum of that programme, so a new syllabus needs no Settings edit.

**Department rules (on by default, Settings → Rules):** a faculty member is in college at most 8 hours a day
(first class to last); a course has at most 2 lecture hours a day per class; elective lectures may use a lab with
enough seats when no classroom is free; lab batches are sized exactly (61 students → 31 + 30), so a batch only goes
to a lab it fits (Settings → "Extra students a lab may take above its seats", 0 by default).

**HOD day off:** heads of department get no classes on Wednesday (Settings → Rules → "Day heads of department have no
classes"; pick another day or None). HODs come from the load sheet's designation ("HoD", "Head of Department") or
are marked by the admin under Data → Faculty.

**Extra load:** nobody may be given more than their max load + 2 hours (`max_extra_load`). The validation report
lists anyone above it, generation refuses to start, and fixes in the app that would break it are refused.

## Run

**Windows (one file):** double-click **`CTTGS.bat`**. The first time it finds or installs Python 3.12, builds
`dist\TimetableGenerator\TimetableGenerator.exe` (5–10 minutes, internet needed once), then starts the app **with
login** and opens the browser. After that it starts straight away. First sign-in: `admin` / `admin` (you set a new
password). Options: `CTTGS.bat offline` (no login), `CTTGS.bat lan` (login, shared on the network at port 8000),
`CTTGS.bat rebuild`. Data lives in `%USERPROFILE%\.mpstme-timetable`.

**Linux (one file):** `chmod +x CTTGS.sh && ./CTTGS.sh`: same as the Windows file (builds
`dist/TimetableGenerator/TimetableGenerator` the first time, then starts with login). Options: `./CTTGS.sh offline`,
`./CTTGS.sh lan`, `./CTTGS.sh rebuild`. Needs Python 3.10–3.13 with venv (Ubuntu: `sudo apt install python3-venv`).

**Any OS with Python 3.10–3.13**
```bash
pip install -r requirements.txt
python launcher.py --auth         # with login (Dean panel) — opens http://127.0.0.1:8765
python launcher.py                # offline, no login
python launcher.py --host 0.0.0.0 --port 8000 --auth    # share on the college LAN
```

**Server (Docker)**
```bash
docker compose up -d              # http://<server>:8000  — set TT_ADMIN_PASSWORD in docker-compose.yml first
```

## Admin panel
Open the app in a browser (the launcher does it for you): upload, check data, fix faculty/courses/divisions/rooms,
generate with live progress, and edit the week on a drag-and-drop board (every rule re-checked on drop, undo, history,
re-solve, exports, calendar files), floor map and My week. Light / dark mode and a blue or orange accent (Settings).
The old single page is at `/classic`.

The panel's source is in `admin/` (React + Vite + TypeScript + Tailwind); a built copy ships in `app/static/admin`, so
Node is only needed to change it:
```bash
cd admin && npm ci
npm run dev        # http://localhost:5173, talks to the backend on :8765 (python launcher.py --port 8765)
npm run build      # writes app/static/admin
```

## Roles (login on)
| Role | Sees | Can change |
|---|---|---|
| **Admin** | everything, every run | everything: data, generate, edit, publish, users, settings, backups, who is HOD |
| **Dean** | **Faculty status**: every teacher free / in class / unavailable at any day and hour, an **All teachers / HODs only** filter, each teacher's week; plus the published timetables and floor map | nothing |
| **Faculty** | the published timetable, My week, floor map | nothing (own password) |
| **Student** | the published timetable, My week, floor map | nothing (own password) |

Offline mode has no login: whoever runs it is the admin. To use the Dean panel, run with login on (`--auth`, Docker
or the server command above), sign in as admin, add a user with role **Dean** (Users → Add user) and **publish** a
run: the dean only sees the published timetable. HODs come from the load sheet's designation ("HoD", "Head of
Department"); the admin can mark or unmark anyone under Data → Faculty → a name → Mark as HOD.

## RAIDEN app (students, teachers, dean, admin on their phones)
RAIDEN is the Android app that goes with this server (its own repository, `raiden`). It shows the **published**
timetable: a student's next class with the room and floor, their day and week (only their batch's labs and their
electives), a teacher's classes, and every one-day change the moment the admin makes it.

| Role | In the app |
|---|---|
| **Student** (signs in with SAP ID) | next class + countdown, today, this / next week, updates, class reminders |
| **Teacher** (college email) | the same for their classes, free rooms, when a class is free, change requests |
| **Dean** | who's free now (All / HODs / Free), any class / teacher / room, announcements, answers requests |
| **Admin** | extra class / cancel a class / change room for one day (clash-checked), requests, announcements |

* The app needs this server running **with login** (`CTTGS.bat lan`, `./CTTGS.sh lan`, Docker, or a host) and a
  **published** run. In the app, set the server address once on the sign-in screen, e.g. `http://192.168.1.20:8000`.
* Accounts: Users → **Import for the RAIDEN app** (Excel/CSV, template in `sample_data/raiden/Raiden_accounts_template.xlsx`:
  role, login, password, name, class, batch, electives, faculty_name), or one by one with Users → Add user.
* A fresh install creates three demo accounts to try it: dean `dean@nmims.edu` / `dean123`, teacher
  `poulami.das@nmims.edu` / `teacher123`, student `70572300001` / `student123` (CSBS S6 Div A, batch 1).
  Delete them on the Users page once real accounts are in; `TT_DEMO_USERS=off` skips them.
* One-day changes never touch the generated timetable: they live next to it and apply to their date only.
* **No server needed (free, forever):** the app can read the published timetable from GitHub Pages instead.
  After publishing (and after any extra class / cancellation / announcement) run
  `python tools/export_raiden.py ~/raiden/docs --push` (the `docs/` folder of your public `raiden` repo, Pages on: main, /docs),
  or Timetables → Export → **RAIDEN app data** and push the file yourself. Phones pick it up within minutes.
  In this mode there's no sign-in: people pick their class / name once. The file holds the timetable only, no accounts.

## Publishing, email, backups
* **Publish** a run (Timetables → Publish): faculty and students only ever see the published timetable. Everyone with
  an email address gets their own week (and a calendar file once `term_start` is set). Email: Settings → Email, or
  `TT_SMTP_HOST`, `TT_SMTP_PORT`, `TT_SMTP_USER`, `TT_SMTP_PASSWORD`, `TT_SMTP_SENDER`, `TT_SMTP_SECURITY`
  (starttls/ssl/none); `TT_PUBLIC_URL` puts a link in the email.
* **Partial re-solve** (Timetables → Re-solve → Only some programmes): rebuild just CSBS, or just B Tech S3; every
  other class keeps its exact slots and rooms.
* **Backups**: everything (runs, fixes, settings, users, uploaded files) in one zip, automatically every
  `TT_BACKUP_HOURS` (default 24, newest `TT_BACKUP_KEEP`=20 kept), before every restore, and on demand
  (Settings → Backups). Download one to move to another computer and restore it there.
* **Course structure** (Settings): edit each curriculum-driven programme's semesters, courses and credits.

## Pipeline
`upload → detect file type → read & clean → validation report → build sessions → CP-SAT solve →
assign rooms → independent rule check → store (SQLite/PostgreSQL) → Excel export → edit / lock / re-solve`

Hard rules: no faculty above max load + 2 hours · programmes only in their own or shared rooms · no faculty takes 3 theory lectures in a row (a lab breaks the run) · no class has more than 5 hours in a row ·
labs are 2-hour blocks · tutorials 1 hour · nothing before 8am · no clashes (students, faculty, rooms) · room big enough and of the right type ·
School of Commerce labs never used · labs only in green grid slots · faculty only in available hours · faculty max hours/day
(default 7) · optional break window (Generate → "Break: one free hour between", e.g. 10:00 to 15:00): every class, all batches together, gets one common free hour in it every day. In the service request sheet, write TBA as the faculty name when the teacher is not decided yet; the course is still timetabled.
Soft goals: no Saturday unless needed, nothing in the last hour, at most one free hour in a class day, faculty days packed
(few idle hours, no trips for a single class), and on re-solve: change as little as possible from the previous run.

Speed: phase 1 finds any valid week (usually in under 10 s, Monday to Friday first, Saturday only if the week can't
fit); phase 2 polishes it and stops by itself after 60 s without improvement (or within 2% of the proven best). New
generations start from the last timetable (completed into a full solver hint), so generating again after small changes
takes about a minute. The solver runs one search strategy per CPU core, so more cores means faster results. All of this
is adjustable on the Settings page.

If no timetable exists, the run explains why: exact capacity numbers ("X must teach 18 hrs but has 15 usable") and which
rule, when relaxed, makes it possible. A running generation can be stopped and keeps the best timetable found so far.
Manual moves are validated (impossible moves refused, clashes reported), recorded in an edit history and can be undone.

## API (`/docs` has the interactive version)
| | |
|---|---|
| `POST /api/auth/login` | `{username, password}` → bearer token (roles: admin, faculty, student) |
| `POST /api/upload` | any number of .xlsx files, type auto-detected (`/api/upload/{rooms\|labs\|load}` to force) |
| `GET /api/validation-report` | data problems, overloaded faculty, counts — before solving |
| `GET/PUT /api/faculty/{name}` | max load, unavailable hours `[["Mon",8],…]` |
| `GET/PUT /api/rooms/{code}` | capacity, enable/disable |
| `GET/PUT /api/courses` | assign faculty to a course (`key` = `programme\|sem\|course`) |
| `GET/PUT /api/divisions/{cohort}` | divisions, batches, students per division |
| `GET/PUT /api/settings` | term ODD/EVEN, days, hours, lab start times, penalties, curricula, solver time |
| `POST /api/generate` | start a run → `GET /api/jobs/{id}` for progress |
| `GET /api/timetable/{class\|lab\|room\|faculty}?key=` | one timetable as JSON |
| `PATCH /api/placement/{run}/{sid}` | move `{day, hour, room}` / lock; every rule is re-checked immediately |
| `POST /api/runs/{id}/resolve` | new run keeping every locked session, changing as little as possible |
| `POST /api/runs/{id}/cancel` | stop a run (keeps the best timetable found so far) |
| `GET /api/runs/{id}/history` · `POST /api/runs/{id}/undo` | edit history · undo the last edit |
| `GET /api/programme-rooms` · `PUT /api/programme-rooms/{programme}` `{rooms: [...]}` | rooms each programme owns |
| `GET /api/ical?kind=&key=` | weekly calendar (.ics) for a class / faculty / room (needs `term_start`) |
| `POST /api/runs/{id}/resolve` `{only: ["CSBS", "B Tech S3"]}` | partial re-solve; `GET /api/runs/{id}/scopes` lists what can be picked |
| `POST /api/runs/{id}/lock` `{sids: [...], locked: true}` | lock or unlock many sessions at once (the Timetables page has "Lock this class") |
| `POST /api/runs/{id}/publish` · `/unpublish` | publish (emails everyone) · take back |
| `GET/PUT /api/mail` · `POST /api/mail/test` · `GET /api/notifications` | email settings · test · sent log |
| `GET/POST /api/backups` · `POST /api/backups/{name}/restore` · `POST /api/backups/restore-upload` | backups |
| `POST /api/download-token` | 10-minute token for links (login tokens are never accepted in URLs) |
| `GET /api/conflicts` · `GET /api/export?kind=all\|class\|lab\|room\|faculty\|report` | violations · Excel/zip |
| `GET /api/m/me` · `GET /api/m/schedule?start=&days=` | RAIDEN: who you are · your dated classes with that day's changes (teachers, dean, admin: `division=`, `faculty=`, `room=`) |
| `GET /api/m/free-rooms?date=&hour=` · `GET /api/m/free-hours?date=&division=` | free rooms · free hours of a class (and teacher) |
| `POST /api/m/changes` `{date, kind: extra\|cancel\|room, ...}` · `DELETE /api/m/changes/{id}` | admin: one-day changes, clash-checked |
| `GET/POST /api/m/requests` · `PATCH /api/m/requests/{id}` · `POST /api/m/announcements` · `GET /api/m/feed` | change requests, announcements, your updates |
| `POST /api/m/accounts/import` | admin: students / teachers / deans from Excel or CSV |

## Config (environment)
`TT_HOME` data folder · `TT_DB_URL` (default SQLite in TT_HOME) · `TT_AUTH` on/off · `TT_ADMIN_USER` /
`TT_ADMIN_PASSWORD` (first admin) · `TT_SECRET` (JWT key, auto-generated) · `TT_MAX_UPLOAD_MB` ·
`TT_BACKUP_HOURS` / `TT_BACKUP_KEEP` · `TT_PUBLIC_URL` · `TT_SMTP_*` (see above) · `TT_DEMO_USERS` on/off.

Security: the first admin must change the default password; 8 failed logins from one address in 10 minutes
are blocked; database columns added by newer versions are migrated automatically on start.

## Tests
`pip install -r requirements-dev.txt && pytest -q` — rule checker cases, both terms, locks, unavailability, and the
full HTTP pipeline on `sample_data/`. GitHub Actions (`.github/workflows/tests.yml`) runs them on every push and
builds the Windows app as a downloadable artifact on `main`.
