"""Local household access. No cloud identity provider or plaintext passwords."""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

COOKIE = "homeboard_session"
SESSION_SECONDS = 30 * 86400
ROUNDS = 600_000


def write_private_json(path, value):
    """Atomically replace a local JSON file, with owner-only permissions."""
    path = Path(path)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".homeboard-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ROUNDS).hex()


def set_password(directory, password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Use a password between 12 and 256 characters.")
    salt = secrets.token_hex(16)
    write_private_json(Path(directory) / "household-auth.json", {
        "salt": salt, "hash": hash_password(password, salt),
        "generation": secrets.token_hex(16),
    })


class HouseholdAuth:
    def __init__(self, directory):
        self.credentials = Path(directory) / "household-auth.json"
        self.database = Path(directory) / "household-sessions.sqlite3"
        self.lock = threading.Lock()
        self.attempts = {}
        self.global_attempts = deque()
        self.hash_slots = threading.BoundedSemaphore(2)

    def record(self):
        try:
            record = json.loads(self.credentials.read_text(encoding="utf-8"))
            if (len(bytes.fromhex(record["salt"])) != 16
                    or len(bytes.fromhex(record["hash"])) != 32
                    or len(bytes.fromhex(record["generation"])) != 16):
                return None
            return record
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def allow_attempt(self, address):
        now = time.monotonic()
        with self.lock:
            for key, queue in list(self.attempts.items()):
                while queue and queue[0] <= now - 60:
                    queue.popleft()
                if not queue:
                    del self.attempts[key]
            while self.global_attempts and self.global_attempts[0] <= now - 60:
                self.global_attempts.popleft()
            queue = self.attempts.get(address, deque())
            if len(queue) >= 8 or len(self.global_attempts) >= 30:
                return False
            queue.append(now)
            self.attempts[address] = queue
            self.global_attempts.append(now)
            return True

    def connect(self):
        # The file stores only token digests and expiration data, never raw cookies.
        db = sqlite3.connect(self.database, timeout=5)
        try:
            os.chmod(self.database, 0o600)
            db.execute("CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, expires INTEGER NOT NULL, generation TEXT NOT NULL)")
        except Exception:
            db.close()
            raise
        return db

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def csrf(token):
        # Separate the CSRF proof from the session credential.
        return hashlib.sha256(("homeboard-csrf:" + token).encode()).hexdigest()

    def login(self, password, address):
        if not self.allow_attempt(address) or not self.hash_slots.acquire(blocking=False):
            return "limited", None
        try:
            record = self.record()
            if record is None:
                return "setup", None
            if (not isinstance(password, str) or not 12 <= len(password) <= 256
                    or not hmac.compare_digest(hash_password(password, record["salt"]), record["hash"])):
                return "invalid", None
            token = secrets.token_urlsafe(32)
            db = self.connect()
            try:
                with db:
                    db.execute("DELETE FROM sessions WHERE expires <= ? OR generation != ?", (int(time.time()), record["generation"]))
                    db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (self.digest(token), int(time.time()) + SESSION_SECONDS, record["generation"]))
            finally:
                db.close()
            return "ok", token
        finally:
            self.hash_slots.release()

    def valid(self, token):
        if not token or len(token) != 43 or not self.database.is_file():
            return False
        record = self.record()
        if record is None:
            return False
        db = self.connect()
        try:
            return db.execute("SELECT 1 FROM sessions WHERE digest = ? AND expires > ? AND generation = ?", (
                self.digest(token), int(time.time()), record["generation"])).fetchone() is not None
        finally:
            db.close()

    def revoke(self, token):
        if token and self.database.is_file():
            db = self.connect()
            try:
                with db:
                    db.execute("DELETE FROM sessions WHERE digest = ?", (self.digest(token),))
            finally:
                db.close()


def main():
    if sys.argv[1:] != ["set-password"]:
        raise SystemExit("Usage: python household_auth.py set-password")
    directory = Path(os.environ.get("HOMEBOARD_DATA_DIR", Path(__file__).parent)).resolve()
    config_path = directory / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    password = getpass.getpass("New household password (12+ characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords did not match; nothing changed.")
    try:
        set_password(directory, password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    config.setdefault("auth", {})["enabled"] = True
    config["auth"].setdefault("secure_cookie", True)
    write_private_json(config_path, config)
    print("Password saved; household sign-in enabled. Restart Homeboard. Existing sessions are revoked.")


if __name__ == "__main__":
    main()
