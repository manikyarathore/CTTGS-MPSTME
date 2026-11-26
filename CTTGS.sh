#!/usr/bin/env bash
# =============================================================================
#  CTTGS - College Time Table Generator System  (Linux)
#  Run it:  ./CTTGS.sh      (first time: chmod +x CTTGS.sh)
#    1. finds Python 3.10-3.13
#    2. the first time only: builds dist/TimetableGenerator/TimetableGenerator
#    3. starts the app WITH LOGIN (admin, dean, faculty, student) and opens the browser
#  First sign-in: admin / admin  (you are asked to set a new password)
#
#  Options:
#    ./CTTGS.sh            start with login (Dean panel available)
#    ./CTTGS.sh offline    start without login (one user, admin only)
#    ./CTTGS.sh lan        start with login, shared on the college network (port 8000)
#    ./CTTGS.sh rebuild    build the program again, then start with login
# =============================================================================
set -e
cd "$(dirname "$(readlink -f "$0")")"
EXE="dist/TimetableGenerator/TimetableGenerator"
ARGS=(--auth)
case "${1:-}" in
  offline) ARGS=() ;;
  lan)     ARGS=(--auth --host 0.0.0.0 --port 8000) ;;
  rebuild) rm -rf dist build ;;
esac

fail() { echo; echo "  $1"; echo "  Fix it and run ./CTTGS.sh again."; exit 1; }

if [ ! -x "$EXE" ]; then
  echo
  echo "  First run: building CTTGS. This takes 5 to 10 minutes and needs internet once."
  echo
  # ---- 1. a Python the solver supports (OR-Tools: 3.10 to 3.13)
  PY=""
  for p in python3.12 python3.11 python3.13 python3.10 python3; do
    if command -v "$p" >/dev/null 2>&1 && \
       "$p" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null; then
      PY="$p"; break
    fi
  done
  [ -n "$PY" ] || fail "Python 3.10-3.13 not found. Install it, e.g.
    Ubuntu/Debian: sudo apt install python3 python3-venv
    Fedora:        sudo dnf install python3.12
    Arch:          sudo pacman -S python   (if it is newer than 3.13: yay -S python312)"
  echo "  Using $PY ($($PY --version))"
  # ---- 2. private environment + build the program
  if [ ! -x .venv/bin/python ]; then
    "$PY" -m venv .venv || fail "Could not create a virtual environment (Debian/Ubuntu: sudo apt install python3-venv)."
  fi
  .venv/bin/python -m pip install --upgrade pip || fail "pip upgrade failed (check the internet connection)."
  .venv/bin/python -m pip install -r requirements.txt "pyinstaller>=6.5" || fail "Installing the requirements failed."
  .venv/bin/python -m PyInstaller --noconfirm --clean timetable.spec || fail "Building the program failed."
  rm -rf build
  [ -x "$EXE" ] || fail "The build finished but $EXE is missing."
  echo; echo "  Built $EXE"; echo
fi

# ---- 3. start
echo "  Starting CTTGS ${ARGS[*]}"
if [ "${ARGS[*]}" = "--auth" ]; then
  echo "  Sign in as admin. Add a Dean under Users, and publish a timetable for the Dean to see it."
fi
if [ "${1:-}" = "lan" ]; then
  echo "  Others on the network open http://$(hostname -I 2>/dev/null | awk '{print $1}'):8000"
fi
echo "  Press Ctrl+C to stop."
echo
exec "$EXE" "${ARGS[@]}"
