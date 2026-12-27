
import hashlib
import hmac
import secrets
import sqlite3

from datetime import datetime, timedelta, timezone

from commerce_api.config import (
    AUTH_TOKEN_SECRET,
    ACCESS_TOKEN_EXPIRE_HOURS,
)
from commerce_api.database import get_connection


# ==========================================
# AUTHENTICATION DATABASE
# ==========================================

def initialize_auth_tables():
    """Create authentication tables."""

    with get_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS auth_users (
                user_id TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS auth_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id)
                    REFERENCES auth_users(user_id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_auth_tokens_user
            ON auth_tokens(user_id)
        """)


# ==========================================
# PASSWORD SECURITY
# ==========================================

def hash_password(password: str, salt: str) -> str:
    """Hash a password using PBKDF2."""

    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        310000
    ).hex()


def verify_password(
    password: str,
    salt: str,
    stored_hash: str
) -> bool:
    """Verify a password securely."""

    calculated_hash = hash_password(password, salt)

    return hmac.compare_digest(
        calculated_hash,
        stored_hash
    )


# ==========================================
# ACCESS TOKEN SECURITY
# ==========================================

def hash_access_token(token: str) -> str:
    """Create an HMAC hash of an access token."""

    if not AUTH_TOKEN_SECRET:
        raise RuntimeError(
            "AUTH_TOKEN_SECRET is not configured."
        )

    return hmac.new(
        AUTH_TOKEN_SECRET.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


# ==========================================
# USER REGISTRATION
# ==========================================

def register_user(
    user_id: str,
    password: str
) -> dict:
    """Register a new authentication account."""

    if not user_id or not user_id.strip():
        raise ValueError("User ID is required.")

    if len(password) < 12:
        raise ValueError(
            "Password must contain at least 12 characters."
        )

    salt = secrets.token_hex(16)

    password_hash = hash_password(
        password,
        salt
    )

    try:
        with get_connection() as connection:

            connection.execute("""
                INSERT INTO auth_users (
                    user_id,
                    password_hash,
                    password_salt
                )
                VALUES (?, ?, ?)
            """, (
                user_id.strip(),
                password_hash,
                salt
            ))

    except sqlite3.IntegrityError as exc:
        raise ValueError(
            "An account with this user ID already exists."
        ) from exc

    return {
        "user_id": user_id.strip(),
        "message": "Account registered successfully."
    }


# ==========================================
# USER LOGIN
# ==========================================

def login_user(
    user_id: str,
    password: str
) -> dict:
    """Authenticate a user and issue an access token."""

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                user_id,
                password_hash,
                password_salt
            FROM auth_users
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    if row is None:
        raise ValueError("Invalid user ID or password.")

    if not verify_password(
        password,
        row["password_salt"],
        row["password_hash"]
    ):
        raise ValueError("Invalid user ID or password.")

    # Generate a unique, unpredictable access token.
    access_token = secrets.token_urlsafe(48)

    token_hash = hash_access_token(access_token)

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    ).isoformat()

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO auth_tokens (
                token_hash,
                user_id,
                expires_at
            )
            VALUES (?, ?, ?)
        """, (
            token_hash,
            user_id,
            expires_at
        ))

    # Return the original token only at login.
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user_id": user_id,
        "expires_at": expires_at
    }


# ==========================================
# TOKEN VERIFICATION
# ==========================================

def get_user_from_token(token: str):
    """Resolve a valid access token to its user."""

    if not token:
        return None

    token_hash = hash_access_token(token)

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                user_id,
                expires_at
            FROM auth_tokens
            WHERE token_hash = ?
        """, (token_hash,)).fetchone()

    if row is None:
        return None

    expires_at = datetime.fromisoformat(
        row["expires_at"]
    )

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(
            tzinfo=timezone.utc
        )

    if datetime.now(timezone.utc) >= expires_at:
        return None

    return row["user_id"]


# ==========================================
# TOKEN REVOCATION
# ==========================================

def revoke_token(token: str) -> bool:
    """Revoke an access token."""

    if not token:
        return False

    token_hash = hash_access_token(token)

    with get_connection() as connection:

        cursor = connection.execute("""
            DELETE FROM auth_tokens
            WHERE token_hash = ?
        """, (token_hash,))

    return cursor.rowcount > 0


# Initialize authentication tables.
initialize_auth_tables()
