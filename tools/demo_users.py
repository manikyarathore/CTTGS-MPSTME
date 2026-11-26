"""Add (or reset) the three RAIDEN demo accounts on an existing install. The admin account is never touched.

    python tools/demo_users.py

dean@nmims.edu / dean123 · poulami.das@nmims.edu / teacher123 · 70572300001 / student123"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.db import session as dbs  # noqa: E402
from app.db.models import User  # noqa: E402
from app.services.auth import DEMO_USERS, hash_password  # noqa: E402

dbs.init()
with dbs.session_scope() as db:
    for login, pw, role, name, fac, div, batch, el in DEMO_USERS:
        u = db.scalar(select(User).where(User.username == login))
        if u is None:
            u = User(username=login, role=role, notify=False)
            db.add(u)
        if u.role == "admin":
            continue
        u.password_hash, u.role, u.display_name, u.must_change_password = hash_password(pw), role, name, False
        u.faculty_name, u.division, u.batch, u.electives = fac, div, batch, el
        print(f"{role:8} {login:24} {pw}")
