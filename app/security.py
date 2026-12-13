"""Password hashing, HMAC session tokens, and user sanitization helpers."""
import base64
import hashlib
import hmac
import secrets
import time

from app.config import SESSION_SECRET


def hash_password(password, salt=None):
    """PBKDF2-HMAC-SHA256 with 100,000 rounds and 16-byte random salt."""
    if not salt:
        salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return f"{salt}:{hashed.hex()}"


def verify_password(stored_hash, password_to_check):
    """Constant-time password verification."""
    try:
        salt, expected_hex = stored_hash.split(":")
        check_hashed = hashlib.pbkdf2_hmac("sha256", password_to_check.encode("utf-8"), salt.encode("utf-8"), 100000)
        return hmac.compare_digest(check_hashed.hex(), expected_hex)
    except Exception:
        return False


def generate_session_token(user_id, role="user"):
    """Cryptographically signed HMAC-SHA256 session token valid for 30 days."""
    expires_at = int(time.time()) + 86400 * 30
    payload = f"{user_id}:{role}:{expires_at}"
    sig = hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    raw_token = f"{payload}:{sig}"
    return base64.urlsafe_b64encode(raw_token.encode("utf-8")).decode("utf-8")


def verify_session_token(token_str):
    """Validate HMAC signature and expiration of a session token."""
    try:
        raw_token = base64.urlsafe_b64decode(token_str.encode("utf-8")).decode("utf-8")
        parts = raw_token.split(":")
        if len(parts) != 4:
            return None
        user_id, role, expires_at_str, sig = parts
        expires_at = int(expires_at_str)
        if time.time() > expires_at:
            return None
        payload = f"{user_id}:{role}:{expires_at_str}"
        expected_sig = hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, sig):
            return None
        return {"userId": user_id, "role": role, "expiresAt": expires_at}
    except Exception:
        return None


def sanitize_user(user):
    """Strip private credential fields before sending user data over the wire."""
    if not user:
        return None
    safe = dict(user)
    safe.pop("passwordHash", None)
    safe.pop("otpHash", None)
    safe.pop("otpExpiresAt", None)
    return safe
