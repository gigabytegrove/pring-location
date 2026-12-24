"""For when you can't sign in. Only someone with access to the server itself can run this.

    docker compose exec pring python -m app.rescue password brad       asks for a new password and signs that person out everywhere
    docker compose exec pring python -m app.rescue two-step-off brad   lets them in with the password alone
    docker compose exec pring python -m app.rescue sign-out-all        signs out every browser; phones stay connected
    docker compose exec pring python -m app.rescue reset-access        allows sign-in without https and forgets the trusted proxies set in the web page
"""
import sys
from getpass import getpass

from fastapi import HTTPException

from . import access
from .db import DB, hash_password


def main(args: list[str], ask=getpass) -> str:
    what, name = (args + ["", ""])[:2]
    if what not in ("password", "two-step-off", "sign-out-all", "reset-access"):
        return __doc__
    db = DB()
    if what == "reset-access":
        db.run("DELETE FROM kv WHERE key IN ('https_only','trusted_proxies')")
        return "Done. Now run: docker compose restart pring"
    if what == "sign-out-all":
        return f"Signed out {db.run('DELETE FROM tokens WHERE kind=?', 'web').rowcount} browsers."
    u = db.one("SELECT id,username FROM users WHERE username=?", name)
    if not u:
        return "Nobody has that username. There are: " + ", ".join(r["username"] for r in db.all("SELECT username FROM users WHERE username IS NOT NULL"))
    if what == "two-step-off":
        db.run("UPDATE users SET totp=NULL, totp_new=NULL, recovery='[]' WHERE id=?", u["id"])
        return f"{u['username']} can sign in with just the password. Turn two-step sign-in back on under Settings, My sign-in."
    pw = ask("New password (at least 10 characters): ")
    if len(pw) < 10 or pw != ask("Once more: "):
        return "Nothing was changed: too short, or the two didn't match."
    try:
        access.judge_password(pw, u["username"])
    except HTTPException as e:
        return f"Nothing was changed. {e.detail}"
    db.run("UPDATE users SET pw_hash=? WHERE id=?", hash_password(pw), u["id"])
    db.run("DELETE FROM tokens WHERE kind='web' AND user_id=?", u["id"])
    return "Password changed."


if __name__ == "__main__":
    print(main(sys.argv[1:]))
