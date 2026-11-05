"""Email when a timetable is published. SMTP settings come from the environment (TT_SMTP_*) or the Settings page;
without them publishing still works and the notifications are recorded as skipped."""
import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage

from sqlalchemy import select

from .. import config
from ..db.models import Notification, Run, User, now
from ..db.session import session_scope
from . import store

log = logging.getLogger("timetable.mail")
FIELDS = ("host", "port", "user", "password", "sender", "security", "also_notify")


def mail_settings(db, reveal=False):
    """saved settings with the environment on top; the password is never shown"""
    d = {"host": "", "port": 587, "user": "", "password": "", "sender": "", "security": "starttls",
         "also_notify": []}
    d.update({k: v for k, v in store.get_doc(db, "mail").items() if k in FIELDS})
    env = config.cfg.smtp
    d.update(env)
    d["port"] = int(d.get("port") or 587)
    d["from_environment"] = sorted(env)
    d["configured"] = bool(d["host"] and (d["sender"] or d["user"]))
    if not reveal:
        d["password_set"] = bool(d.pop("password"))
    return d


def put_mail_settings(db, patch):
    cur = store.get_doc(db, "mail")
    for k, v in patch.items():
        if k not in FIELDS:
            raise ValueError(f"unknown mail setting {k}")
        if k == "password" and v in (None, ""):
            continue                     # empty = keep the saved password
        cur[k] = v
    if cur.get("security", "starttls") not in ("starttls", "ssl", "none"):
        raise ValueError("security must be starttls, ssl or none")
    if not isinstance(cur.get("also_notify", []), list):
        raise ValueError("also_notify must be a list of email addresses")
    store.put_doc(db, "mail", cur)
    return mail_settings(db)


def _send(cfg, to, subject, text, attachments=()):
    msg = EmailMessage()
    msg["From"] = cfg["sender"] or cfg["user"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    for name, data, mime in attachments:
        main, sub = mime.split("/", 1)
        msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
    sec = cfg.get("security", "starttls")
    if sec == "ssl":
        s = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=30, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(cfg["host"], cfg["port"], timeout=30)
    try:
        if sec == "starttls":
            s.starttls(context=ssl.create_default_context())
        if cfg.get("user"):
            s.login(cfg["user"], cfg["password"])
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


def send_test(db, to):
    cfg = mail_settings(db, reveal=True)
    if not cfg["configured"]:
        raise ValueError("email is not set up: fill in the SMTP server and sender first")
    n = Notification(to=to, subject="Timetable generator: test email")
    db.add(n)
    db.commit()
    try:
        _send(cfg, to, n.subject, "Email from the timetable generator works.")
        n.status = "sent"
    except Exception as e:  # noqa
        n.status, n.error = "failed", f"{type(e).__name__}: {e}"
    db.commit()
    if n.status != "sent":
        raise ValueError(f"could not send: {n.error}")
    return n


# ---------------------------------------------------------------- publish
def _personal(tt, user, cfg=None):
    """(text block, .ics bytes or None) for a user's own timetable, if we know which one is theirs"""
    from ..engine import ical
    kind = key = None
    if user.faculty_name and user.faculty_name in {f["name"] for f in tt.faculty()}:
        kind, key = "faculty", user.faculty_name
    elif user.division:
        d = next((x for x in tt.divisions() if x["name"] == user.division), None)
        if d:
            kind, key = "class", d["id"]
    if not kind:
        return "", None
    v = tt.view(kind, key)
    lines = []
    for di, day in enumerate(v["days"]):
        items = sorted((i for i in v["items"] if i["day"] == di), key=lambda i: i["start"])
        if items:
            lines.append(day)
            for i in items:
                h = tt.cfg.start_hour + i["start"]
                lines.append(f"  {h:02d}:00-{h + i['dur']:02d}:00  {i['course']} ({i['type']})  {i.get('room') or ''}"
                             f"  {i.get('group') or ''}".rstrip())
    data = None
    cal = cfg or tt.cfg
    if cal.term_start:
        try:
            data = ical.build(v, cal, v["title"]).encode()
        except ValueError:
            data = None
    return "Your week:\n" + "\n".join(lines) + "\n", data


def publish_messages(db, run: Run, tt, note=""):
    """[(to, subject, text, attachments)] for everyone who wants to know"""
    cfg = mail_settings(db)
    url = config.cfg.public_url.rstrip("/")
    import copy
    cal = copy.copy(tt.cfg)                     # calendar dates from the current settings
    now_cfg = store.get_settings(db)
    cal.term_start, cal.term_weeks = now_cfg.term_start or cal.term_start, now_cfg.term_weeks
    term = (run.settings or {}).get("term", "").lower()
    subject = f"Timetable published: {term} term"
    out, seen = [], set()
    for u in db.scalars(select(User).where(User.email.is_not(None), User.notify.is_(True))):
        if not u.email or u.email in seen:
            continue
        seen.add(u.email)
        mine, ics = _personal(tt, u, cal)
        text = (f"Hello {u.username},\n\nThe {term} term timetable has been published (run {run.id}).\n"
                + (f"\n{note}\n" if note else "") + (f"\nOpen it: {url}/timetables\n" if url else "")
                + (f"\n{mine}" if mine else "") + "\n— Timetable generator\n")
        out.append((u.email, subject, text, [("timetable.ics", ics, "text/calendar")] if ics else []))
    for e in cfg.get("also_notify") or []:
        if e and e not in seen:
            seen.add(e)
            out.append((e, subject, f"The {term} term timetable has been published (run {run.id}).\n"
                        + (f"\n{note}\n" if note else "") + (f"\nOpen it: {url}/timetables\n" if url else ""), []))
    return out


def queue_publish(db, run: Run, tt, note=""):
    """records one notification per recipient and sends them in the background; returns (queued, skipped)"""
    msgs = publish_messages(db, run, tt, note)
    cfg = mail_settings(db, reveal=True)
    ids = []
    for to, subject, text, att in msgs:
        n = Notification(run_id=run.id, to=to, subject=subject,
                         status="queued" if cfg["configured"] else "skipped",
                         error="" if cfg["configured"] else "email is not set up")
        db.add(n)
        db.flush()
        ids.append((n.id, to, subject, text, att))
    db.commit()
    if cfg["configured"] and ids:
        threading.Thread(target=_deliver, args=(cfg, ids), daemon=True, name="mail").start()
    return (len(ids), 0) if cfg["configured"] else (0, len(ids))


def _deliver(cfg, items):
    for nid, to, subject, text, att in items:
        status, err = "sent", ""
        try:
            _send(cfg, to, subject, text, att)
        except Exception as e:  # noqa
            status, err = "failed", f"{type(e).__name__}: {e}"
            log.warning("mail to %s failed: %s", to, err)
        with session_scope() as db:
            n = db.get(Notification, nid)
            n.status, n.error, n.at = status, err, now()


def outbox(db, limit=100):
    return [{"id": n.id, "run_id": n.run_id, "to": n.to, "subject": n.subject, "status": n.status, "error": n.error,
             "at": n.at.isoformat() if n.at else None}
            for n in db.scalars(select(Notification).order_by(Notification.id.desc()).limit(limit))]
