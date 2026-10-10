# CTTGS — College Time Table Generator System
CSBS Department · Year 1–4 · Real-time updates · C++ scheduling engine

## Stack
- **client/** — React (Vite) + Tailwind + Socket.io client
- **server/** — Node.js + Express + Mongoose + Socket.io server (the only thing that talks to MongoDB and the browser)
- **scheduler-engine/** — C++ HTTP microservice (cpp-httplib), solves the global cross-semester timetable on a background thread
- **seed/subjects.json** — all 51 CSBS courses (Year 1–4), pre-filled with credits; `hasLab`/`labSessionsPerWeek` are best-guess defaults — review before first generation

## Quick start (local, no Docker)

### 1. MongoDB
Run a local MongoDB (or point `MONGO_URI` at Atlas).

### 2. Scheduler engine (C++)
```bash
cd scheduler-engine
# First: vendor the two header-only deps — see scheduler-engine/README.md
mkdir build && cd build
cmake .. && cmake --build .
./scheduler_engine     # listens on :9000
```

### 3. Server (Node)
```bash
cd server
cp .env.example .env      # fill in JWT_SECRET etc.
npm install
npm run seed               # loads all 51 CSBS subjects into MongoDB
npm run dev                 # listens on :5000
```
Then create an admin account once, either via a one-off script or by
temporarily removing the `requireRole("admin")` guard on `/api/auth/register`
for the very first account.

### 4. Client (React)
```bash
cd client
cp .env.example .env
npm install
npm run dev                 # http://localhost:5173
```

## Or with Docker Compose
```bash
docker compose up --build
```
(You still need to vendor `httplib.h` and `json.hpp` into
`scheduler-engine/third_party/` before the build — see that folder's README.)

## How generation works end-to-end
1. Admin clicks **Generate All Semesters** in `/admin`.
2. Node (`POST /api/timetable/generate`) pulls every `regular` subject +
   faculty + classrooms, and calls the C++ engine — which responds instantly
   with a `jobId` (non-blocking).
3. The C++ engine solves all 8 semesters together on a background thread
   (shared faculty/room occupancy, so no cross-year clashes), then POSTs the
   result to `/api/timetable/callback`.
4. Node persists the 8 timetables and emits `timetable:updated` over
   Socket.io, scoped to each `year:sem` room.
5. Every open browser tab (admin/faculty/student) re-fetches and re-renders
   automatically — no refresh needed.

## What's scaffolded vs. what's left
Done: auth (JWT+RBAC), subject CRUD, full async generate→solve→callback→
broadcast pipeline, credit/lab slot-unit conversion, elective-group same-slot
logic, real-time timetable view, curriculum seed data.

Still to build out: faculty/classroom CRUD screens (models + routes exist,
UI doesn't yet), PDF export, admin conflict-report UI (the engine already
reports which units failed to place — just needs a screen), and a proper
faculty-availability editor.
