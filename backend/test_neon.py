"""Manual database diagnostic for a disposable development database."""

import sys
from contextlib import closing
from pathlib import Path
from secrets import token_urlsafe

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import database
from backend.deployment import is_hosted


def run_diagnostic():
    if is_hosted():
        raise SystemExit("Use an isolated development database for this diagnostic.")
    try:
        database.init_db()
        email = f"diagnostic-{token_urlsafe(12).lower()}@skyreader.internal"
        password = token_urlsafe(32)
        user, token = database.register_with_session(email, password, "Diagnostic user")
        try:
            authenticated = database.authenticate_user(email, password)
            session = database.get_user_by_session_token(token)
            if not authenticated or not session or session["id"] != user["id"]:
                raise RuntimeError()
            database.delete_session(token)
            if database.get_user_by_session_token(token):
                raise RuntimeError()
        finally:
            with closing(database.get_db_connection()) as conn, conn:
                conn.execute("DELETE FROM users WHERE id = ? AND email = ?", (user["id"], email))
        print(f"Database connectivity and session lifecycle passed ({database.get_db_type()}).")
    except Exception:
        raise SystemExit("Database diagnostic failed. Check database configuration and access.") from None


if __name__ == "__main__":
    run_diagnostic()
