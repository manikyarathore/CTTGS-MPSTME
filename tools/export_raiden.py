"""Write the published timetable for the RAIDEN app to raiden.json and (optionally) push it to GitHub Pages.

    python tools/export_raiden.py ~/raiden-data            # just write ~/raiden-data/raiden.json
    python tools/export_raiden.py ~/raiden/docs --push     # ... and git commit + push it

~/raiden-data is a clone of your GitHub Pages repo (e.g. the docs/ folder of github.com/<you>/raiden with Pages on main /docs).
Uses the same data folder as the app (TT_HOME, default ~/.mpstme-timetable). Run it after publishing,
or after adding extra classes / cancellations / announcements, so phones see them."""
import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="where to write raiden.json (a git clone of the Pages repo for --push)")
    ap.add_argument("--push", action="store_true", help="git add, commit and push the file")
    a = ap.parse_args()
    from app.api.mobile import published_bundle
    from app.db import session as dbs
    dbs.init()
    with dbs.session_scope() as db:
        data = published_bundle(db)
    out = Path(a.folder).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (out / "raiden.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    nojekyll = out / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("")
    print(f"wrote {out / 'raiden.json'}: run {data['run_id']}, {len(data['sessions'])} classes, "
          f"{len(data['changes'])} changes, {len(data['announcements'])} announcements")
    if a.push:
        git = lambda *c: subprocess.run(["git", "-C", str(out), *c], check=False)
        git("add", "raiden.json", ".nojekyll")
        if subprocess.run(["git", "-C", str(out), "diff", "--cached", "--quiet"]).returncode == 0:
            print("nothing changed since the last push")
            return
        git("commit", "-m", f"timetable update {datetime.now():%Y-%m-%d %H:%M}")
        r = git("push", "-u", "origin", "HEAD")
        print("pushed — phones get it within a few minutes" if r.returncode == 0 else "push failed (see above)")


if __name__ == "__main__":
    main()
