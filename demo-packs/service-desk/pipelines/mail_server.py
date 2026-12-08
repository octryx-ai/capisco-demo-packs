"""Where the desk's mail server is: GreenMail from `make mail-up` by default, or a real server from the environment.

    python pipelines/mail_server.py ensure-password   # creates the GreenMail password of it-help@ once; prints where it is
    python pipelines/mail_server.py wait       # waits until SMTP and IMAP of the mail server answer

The GreenMail password is DESK_MAIL_PASSWORD, or a random one kept in data/mail/password (git-ignored, mode 600).
"""
from __future__ import annotations

import os
import secrets
import socket
import sys
import time
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
PASSWORD_FILE = PACK / "data" / "mail" / "password"


def password() -> str:
    given = os.environ.get("DESK_MAIL_PASSWORD")
    if given:
        return given
    if PASSWORD_FILE.exists():
        return PASSWORD_FILE.read_text(encoding="utf-8").strip()
    PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(18)
    PASSWORD_FILE.write_text(value + "\n", encoding="utf-8")
    PASSWORD_FILE.chmod(0o600)
    return value


def smtp() -> tuple[str, int]:
    return (os.environ.get("DESK_SMTP_HOST", "127.0.0.1"),
            int(os.environ.get("DESK_SMTP_PORT") or os.environ.get("DESK_MAIL_SMTP_PORT") or 55443))


def imap() -> tuple[str, int]:
    return (os.environ.get("DESK_IMAP_HOST", "127.0.0.1"),
            int(os.environ.get("DESK_IMAP_PORT") or os.environ.get("DESK_MAIL_IMAP_PORT") or 55444))


def local() -> bool:
    """True while the desk uses the local GreenMail (no real mail server named)."""
    return not os.environ.get("DESK_IMAP_HOST") and not os.environ.get("DESK_SMTP_HOST")


def wait(seconds: int = 60) -> None:
    end = time.time() + seconds
    for host, port in (smtp(), imap()):
        while True:
            try:
                with socket.create_connection((host, port), timeout=2) as conn:
                    if conn.recv(64):
                        break
            except OSError:
                pass
            if time.time() > end:
                raise SystemExit(f"no mail server answers on {host}:{port}")
            time.sleep(1)


def main(argv: list) -> int:
    if argv[:1] == ["ensure-password"]:
        # Creates the password file when needed; never prints the password itself.
        password()
        print("DESK_MAIL_PASSWORD" if os.environ.get("DESK_MAIL_PASSWORD") else PASSWORD_FILE)
    elif argv[:1] == ["wait"]:
        wait()
        print("mail server ready: SMTP %s:%d, IMAP %s:%d" % (*smtp(), *imap()))
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
