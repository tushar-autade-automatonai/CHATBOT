"""Manage application users (gis_audit.app_user).

  venv/bin/python -m tools.users add <username> --role viewer|editor|admin [--name "Full Name"] [--password ...]
  venv/bin/python -m tools.users passwd <username> [--password ...]
  venv/bin/python -m tools.users role <username> viewer|editor|admin
  venv/bin/python -m tools.users disable|enable <username>
  venv/bin/python -m tools.users list

Without --password a strong random password is generated and printed once."""
import argparse
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import auth, writedb  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("username")
    a.add_argument("--role", required=True, choices=auth.ROLES)
    a.add_argument("--name", default="")
    a.add_argument("--password")
    p = sub.add_parser("passwd")
    p.add_argument("username")
    p.add_argument("--password")
    r = sub.add_parser("role")
    r.add_argument("username")
    r.add_argument("role", choices=auth.ROLES)
    for c in ("disable", "enable"):
        sub.add_parser(c).add_argument("username")
    sub.add_parser("list")
    x = ap.parse_args()
    u = getattr(x, "username", "").strip().lower()
    with writedb.begin() as conn:
        if x.cmd == "add":
            pw = x.password or secrets.token_urlsafe(12)
            writedb.execute(conn, """INSERT INTO gis_audit.app_user (username, display_name, role, password_hash) VALUES (:u, :n, :r, :h)""",
                            {"u": u, "n": x.name or u, "r": x.role, "h": auth.hash_password(pw)})
            print(f"Created {x.role} '{u}'." + ("" if x.password else f"  Password: {pw}"))
        elif x.cmd == "passwd":
            pw = x.password or secrets.token_urlsafe(12)
            n = writedb.execute(conn, "UPDATE gis_audit.app_user SET password_hash = :h WHERE username = :u", {"u": u, "h": auth.hash_password(pw)}).rowcount
            print("No such user." if not n else f"Password changed." + ("" if x.password else f"  New password: {pw}"))
        elif x.cmd == "role":
            n = writedb.execute(conn, "UPDATE gis_audit.app_user SET role = :r WHERE username = :u", {"u": u, "r": x.role}).rowcount
            print("No such user." if not n else f"{u} is now {x.role}.")
        elif x.cmd in ("disable", "enable"):
            n = writedb.execute(conn, "UPDATE gis_audit.app_user SET is_active = :a WHERE username = :u", {"u": u, "a": x.cmd == "enable"}).rowcount
            print("No such user." if not n else f"{u} {x.cmd}d.")
        else:
            for r in writedb.records("SELECT username, display_name, role, is_active, created_at FROM gis_audit.app_user ORDER BY username", conn=conn):
                print(f"{r['username']:<20} {r['role']:<7} {'active' if r['is_active'] else 'DISABLED':<9} {r['display_name']}")


if __name__ == "__main__":
    main()
