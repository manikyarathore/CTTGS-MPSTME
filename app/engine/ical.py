"""Weekly-repeating calendar (.ics) for one class, faculty member or room."""
import datetime as dt
import uuid


def _esc(s):
    out = str(s)
    for a, b in ((chr(92), chr(92) * 2), (";", chr(92) + ";"), (",", chr(92) + ","), ("\n", chr(92) + "n")):
        out = out.replace(a, b)
    return out


def build(view, cfg, name):
    if not cfg.term_start:
        raise ValueError("set term_start (Monday of week 1, e.g. 2026-07-20) in settings first")
    monday = dt.date.fromisoformat(cfg.term_start)
    monday -= dt.timedelta(days=monday.weekday())
    week = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MPSTME Timetable Generator//EN",
             f"X-WR-CALNAME:{_esc(name)}", "CALSCALE:GREGORIAN"]
    for it in view["items"]:
        day = monday + dt.timedelta(days=week.index(view["days"][it["day"]]))
        start = dt.datetime.combine(day, dt.time(view["start_hour"] + it["start"]))
        end = start + dt.timedelta(hours=it["dur"])
        title = f"{it['course']} ({ {'TH': 'lecture', 'LAB': 'lab', 'TUT': 'tutorial'}[it['type']] })"
        lines += ["BEGIN:VEVENT", f"UID:{uuid.uuid5(uuid.NAMESPACE_URL, name + str(it['sid']))}@timetable",
                  f"DTSTAMP:{stamp}", f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}",
                  f"RRULE:FREQ=WEEKLY;COUNT={cfg.term_weeks}", f"SUMMARY:{_esc(title)}",
                  f"LOCATION:{_esc(it['room'] or '')}",
                  f"DESCRIPTION:{_esc(it['group'] + ' · ' + ('TBA' if it['tba'] else it['faculty']))}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
