from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="student")   # admin | dean | faculty | student
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[str] = mapped_column(String(200), nullable=True)
    faculty_name: Mapped[str] = mapped_column(String(200), nullable=True)   # their own timetable in emails
    division: Mapped[str] = mapped_column(String(200), nullable=True)       # e.g. "CSBS S5 Div A"
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=True)   # shown in the RAIDEN app
    batch: Mapped[int] = mapped_column(Integer, nullable=True)              # students: lab/tutorial batch (1, 2, ...)
    electives: Mapped[list] = mapped_column(JSON, nullable=True)            # students: elective course names
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class InputFile(Base):
    __tablename__ = "input_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)          # rooms | labs | load
    filename: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class KV(Base):
    """settings / overrides documents"""
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed
    stage: Mapped[str] = mapped_column(String(200), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    parent_id: Mapped[int] = mapped_column(Integer, nullable=True)
    time_limit: Mapped[int] = mapped_column(Integer, default=300)
    files: Mapped[list] = mapped_column(JSON, default=list)       # [{kind, filename, path}]
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[dict] = mapped_column(JSON, default=dict)
    problems: Mapped[list] = mapped_column(JSON, default=list)
    report: Mapped[list] = mapped_column(JSON, default=list)
    exports_stale: Mapped[bool] = mapped_column(Boolean, default=True)
    trace: Mapped[list] = mapped_column(JSON, nullable=True)   # [[seconds, score], ...] while solving
    scope: Mapped[list] = mapped_column(JSON, nullable=True)   # partial re-solve: programmes/classes regenerated
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[str] = mapped_column(String(80), nullable=True)
    placements: Mapped[list["Placement"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Placement(Base):
    __tablename__ = "placements"
    __table_args__ = (UniqueConstraint("run_id", "sid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    sid: Mapped[int] = mapped_column(Integer)
    skey: Mapped[str] = mapped_column(String(400), nullable=True)   # stable session identity
    day: Mapped[int] = mapped_column(Integer)
    start: Mapped[int] = mapped_column(Integer)          # slot index from start_hour
    room: Mapped[str] = mapped_column(String(120), nullable=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    run: Mapped[Run] = relationship(back_populates="placements")


class PlacementEdit(Base):
    """history of manual moves/locks (for audit and undo)"""
    __tablename__ = "placement_edits"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    sid: Mapped[int] = mapped_column(Integer)
    skey: Mapped[str] = mapped_column(String(400), nullable=True)
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    username: Mapped[str] = mapped_column(String(80), default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    undone: Mapped[bool] = mapped_column(Boolean, default=False)


class Notification(Base):
    """emails sent when a timetable is published (and test mails)"""
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=True, index=True)
    to: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued | sent | failed | skipped
    error: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ClassChange(Base):
    """one-day change to the published timetable, made from the RAIDEN app:
    extra = an extra class, cancel = a class does not happen, room = a class moves to another room that day"""
    __tablename__ = "class_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[str] = mapped_column(String(10), index=True)               # YYYY-MM-DD
    kind: Mapped[str] = mapped_column(String(10))                           # extra | cancel | room
    skey: Mapped[str] = mapped_column(String(400), nullable=True)           # cancel / room: which class
    division: Mapped[str] = mapped_column(String(120), nullable=True)       # extra: "CSBS S6|0"
    batch: Mapped[int] = mapped_column(Integer, nullable=True)              # extra: one batch only (None = whole class)
    course: Mapped[str] = mapped_column(String(300), nullable=True)
    kind_of_class: Mapped[str] = mapped_column(String(10), default="TH")    # TH | LAB | TUT
    faculty: Mapped[str] = mapped_column(String(200), nullable=True)
    hour: Mapped[int] = mapped_column(Integer, nullable=True)
    dur: Mapped[int] = mapped_column(Integer, default=1)
    room: Mapped[str] = mapped_column(String(120), nullable=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Announcement(Base):
    __tablename__ = "announcements"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[str] = mapped_column(String(160), default="all")      # all | students | faculty | division id
    created_by: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ChangeRequest(Base):
    """a teacher asks the admin for a change (leave, move, swap, extra class, ...)"""
    __tablename__ = "change_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), index=True)
    faculty: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[str] = mapped_column(String(20), default="other")         # leave | move | swap | extra | other
    date: Mapped[str] = mapped_column(String(10), nullable=True)
    skey: Mapped[str] = mapped_column(String(400), nullable=True)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")     # pending | approved | rejected
    response: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
