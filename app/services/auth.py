import base64
import hashlib
import hmac
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import User
from ..db.session import get_db

ROLES = ("admin", "dean", "faculty", "student")


def hash_password(pw, salt=None):
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return "pbkdf2$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(pw, stored):
    try:
        _, s, h = stored.split("$")
        salt = base64.b64decode(s)
        return hmac.compare_digest(hash_password(pw, salt).split("$")[2], h)
    except ValueError:
        return False


def make_token(user, scope="api", minutes=None):
    exp = datetime.now(timezone.utc) + (timedelta(minutes=minutes) if minutes else
                                        timedelta(hours=config.cfg.token_hours))
    return jwt.encode({"sub": user.username, "role": user.role, "exp": exp, "scope": scope},
                      config.cfg.secret, algorithm="HS256")


def ensure_admin(db: Session):
    if not db.scalar(select(User).where(User.role == "admin")):
        db.add(User(username=config.cfg.admin_user, password_hash=hash_password(config.cfg.admin_password),
                    role="admin", must_change_password=config.cfg.admin_password == "admin"))
        db.commit()
    for u in db.scalars(select(User).where(User.role == "admin", User.must_change_password.is_(False))):
        if verify_password("admin", u.password_hash):      # older installs still on the default password
            u.must_change_password = True
    db.commit()


DEMO_USERS = [   # login, password, role, name, faculty_name, class, batch, electives
    ("dean@nmims.edu", "Raiden@Dean1", "dean", "Dean (demo)", None, None, None, None),
    ("poulami.das@nmims.edu", "Raiden@Teach1", "faculty", "Dr. Poulami Das", "Dr. Poulami Das", None, None, None),
    ("70572300001", "Raiden@Stud1", "student", "Demo Student", None, "CSBS S6 Div A", 1,
     ["Cognitive Science & Analytics", "Quantum Computation & Quantum Information"]),
]


def ensure_demo_users(db: Session):
    """a fresh install gets one dean, one teacher and one student to try the RAIDEN app with
    (TT_DEMO_USERS=off skips this; delete them on the Users page once real accounts are in)"""
    if os.environ.get("TT_DEMO_USERS", "on").lower() in ("off", "0", "false", "no"):
        return
    if db.scalar(select(User).where(User.role.in_(("dean", "faculty", "student")))):
        return
    for login, pw, role, name, fac, div, batch, el in DEMO_USERS:
        db.add(User(username=login, password_hash=hash_password(pw), role=role, display_name=name,
                    faculty_name=fac, division=div, batch=batch, electives=el, notify=False))
    db.commit()


# ---- login throttling: 8 failures from one address in 10 minutes -> wait
_fails = defaultdict(deque)
_fails_lock = threading.Lock()
MAX_FAILS, WINDOW = 8, 600


def login_allowed(ip):
    with _fails_lock:
        q = _fails[ip]
        while q and time.time() - q[0] > WINDOW:
            q.popleft()
        return len(q) < MAX_FAILS


def login_failed(ip):
    with _fails_lock:
        _fails[ip].append(time.time())


def login_ok(ip):
    with _fails_lock:
        _fails.pop(ip, None)


class Principal:
    def __init__(self, username, role):
        self.username, self.role = username, role


OFFLINE = Principal("local", "admin")


def current_user(request: Request, db: Session = Depends(get_db)):
    if not config.cfg.auth:
        return OFFLINE
    h = request.headers.get("authorization", "")
    from_query = not h.lower().startswith("bearer ")
    token = request.query_params.get("token") if from_query else h[7:]
    if not token:
        raise HTTPException(401, "login required")
    try:
        data = jwt.decode(token, config.cfg.secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid or expired token")
    # links (downloads, calendar feeds) may carry only short-lived download tokens, never a login token
    link_ok = request.url.path in ("/api/export", "/api/ical") or (
        request.url.path.startswith("/api/backups/") and request.url.path.endswith("/download"))
    if from_query and not (data.get("scope") == "download" and link_ok):
        raise HTTPException(401, "use a download token for links (POST /api/download-token)")
    if not from_query and data.get("scope") == "download":
        raise HTTPException(401, "download tokens only work in links")
    u = db.scalar(select(User).where(User.username == data["sub"]))
    if not u:
        raise HTTPException(401, "user no longer exists")
    return Principal(u.username, u.role)


def require(*roles):
    def dep(p: Principal = Depends(current_user)):
        if roles and p.role not in roles:
            raise HTTPException(403, f"needs role: {', '.join(roles)}")
        return p
    return dep


admin_only = require("admin")
dean_or_admin = require("admin", "dean")   # the dean sees every teacher's free/busy status
any_user = require()
