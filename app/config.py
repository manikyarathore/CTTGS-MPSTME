"""App configuration from environment variables (sane defaults for both server and offline use)."""
import os
import secrets
from pathlib import Path

VERSION = "1.4.0"


class AppConfig:
    def __init__(self):
        self.home = Path(os.environ.get("TT_HOME", Path.home() / ".mpstme-timetable")).expanduser()
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "uploads").mkdir(exist_ok=True)
        (self.home / "runs").mkdir(exist_ok=True)
        self.db_url = os.environ.get("TT_DB_URL", f"sqlite:///{self.home / 'timetable.db'}")
        self.auth = os.environ.get("TT_AUTH", "on").lower() not in ("off", "0", "false", "no")
        self.admin_user = os.environ.get("TT_ADMIN_USER", "admin")
        self.admin_password = os.environ.get("TT_ADMIN_PASSWORD", "admin")
        self.token_hours = int(os.environ.get("TT_TOKEN_HOURS", "12"))
        self.max_upload_mb = int(os.environ.get("TT_MAX_UPLOAD_MB", "25"))
        (self.home / "backups").mkdir(exist_ok=True)
        self.backup_hours = float(os.environ.get("TT_BACKUP_HOURS", "24"))   # automatic backup interval, 0 = off
        self.backup_keep = int(os.environ.get("TT_BACKUP_KEEP", "20"))
        self.public_url = os.environ.get("TT_PUBLIC_URL", "")               # link put in emails
        # email (environment wins over what is saved on the Settings page)
        self.smtp = {k: os.environ[f"TT_SMTP_{k.upper()}"] for k in
                     ("host", "port", "user", "password", "sender", "security") if f"TT_SMTP_{k.upper()}" in os.environ}
        key_file = self.home / "secret.key"
        env_secret = os.environ.get("TT_SECRET")
        if env_secret:
            self.secret = env_secret
        else:
            if not key_file.exists():
                key_file.write_text(secrets.token_hex(32))
            self.secret = key_file.read_text().strip()


cfg = AppConfig()


def reload():
    global cfg
    cfg = AppConfig()
    return cfg
