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
| `Faculty_availability_sample.xlsx` | optional: Faculty, Day (or All), From, To — hours a faculty member can't teach |

**Extra load:** nobody may be given more than their max load + 2 hours (`max_extra_load`). The validation report
lists anyone above it, generation refuses to start, and fixes in the app that would break it are refused.

## Run

**Offline app (no internet, no login)**
```bash
pip install -r requirements.txt
python launcher.py                # opens http://127.0.0.1:8765 in the browser
```
Single executable: `./build_linux.sh` (Linux) or `build_windows.bat` (on a Windows PC) →
`dist/TimetableGenerator/TimetableGenerator[.exe]`. Data lives in `~/.mpstme-timetable`.

**Website / server (login on)**
```bash
docker compose up -d              # http://<server>:8000  — set TT_ADMIN_PASSWORD in docker-compose.yml first
# or: TT_AUTH=on TT_ADMIN_PASSWORD=... uvicorn app.main:app --host 0.0.0.0 --port 8000
```
LAN without Docker: `python launcher.py --host 0.0.0.0 --port 8000 --auth`.

## Admin panel
Open the app in a browser (the launcher does it for you): upload, check data, fix faculty/courses/divisions/rooms,
generate with live progress, and edit the week on a drag-and-drop board (every rule re-checked on drop, undo, history,
re-solve, exports, calendar files). Gold-plum theme shared with PyGoC (Syne, DM Sans, JetBrains Mono; gold or purple
accent). The old single page is at `/classic`.

The panel's source is in `admin/` (React + Vite + TypeScript + Tailwind); a built copy ships in `app/static/admin`, so
Node is only needed to change it:
```bash
cd admin && npm ci
npm run dev        # http://localhost:5173, talks to the backend on :8765 (python launcher.py --port 8765)
npm run build      # writes app/static/admin
```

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
(default 7) · optional lunch hour for every class (`lunch_hours`, e.g. `[12, 13]`).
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
| `POST /api/runs/{id}/publish` · `/unpublish` | publish (emails everyone) · take back |
| `GET/PUT /api/mail` · `POST /api/mail/test` · `GET /api/notifications` | email settings · test · sent log |
| `GET/POST /api/backups` · `POST /api/backups/{name}/restore` · `POST /api/backups/restore-upload` | backups |
| `POST /api/download-token` | 10-minute token for links (login tokens are never accepted in URLs) |
| `GET /api/conflicts` · `GET /api/export?kind=all\|class\|lab\|room\|faculty\|report` | violations · Excel/zip |

## Config (environment)
`TT_HOME` data folder · `TT_DB_URL` (default SQLite in TT_HOME) · `TT_AUTH` on/off · `TT_ADMIN_USER` /
`TT_ADMIN_PASSWORD` (first admin) · `TT_SECRET` (JWT key, auto-generated) · `TT_MAX_UPLOAD_MB` ·
`TT_BACKUP_HOURS` / `TT_BACKUP_KEEP` · `TT_PUBLIC_URL` · `TT_SMTP_*` (see above).

Security: the first admin must change the default password; 8 failed logins from one address in 10 minutes
are blocked; database columns added by newer versions are migrated automatically on start.

## Tests
`pip install -r requirements-dev.txt && pytest -q` — rule checker cases, both terms, locks, unavailability, and the
full HTTP pipeline on `sample_data/`. GitHub Actions (`.github/workflows/tests.yml`) runs them on every push and
builds the Windows app as a downloadable artifact on `main`.
