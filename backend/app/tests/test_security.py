from __future__ import annotations

import uuid
from datetime import timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    utcnow,
    verify_password,
)


def test_password_hash_is_argon2id_and_verifies() -> None:
    h = hash_password("Some-password-123")
    assert h.startswith("$argon2id$")
    assert verify_password("Some-password-123", h)
    assert not verify_password("wrong-password-123", h)


def test_verify_password_handles_missing_or_garbage_hash() -> None:
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-hash")


def test_access_token_roundtrip() -> None:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    token, ttl = create_access_token(user_id=uid, role="patient", session_id=sid)
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["sid"] == str(sid)
    assert payload["role"] == "patient"
    assert ttl == get_settings().access_token_expire_minutes * 60


def test_expired_token_rejected() -> None:
    s = get_settings()
    now = utcnow()
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "type": "access",
            "iss": s.jwt_issuer,
            "iat": now - timedelta(hours=1),
            "exp": now - timedelta(minutes=1),
        },
        s.jwt_secret_key,
        algorithm=s.jwt_algorithm,
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_token_signed_with_other_key_rejected() -> None:
    s = get_settings()
    now = utcnow()
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "type": "access",
            "iss": s.jwt_issuer,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        "an-attacker-controlled-key-that-is-long-enough",
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token)


def test_alg_none_rejected() -> None:
    s = get_settings()
    token = jwt.encode({"sub": "x", "sid": "y", "type": "access", "iss": s.jwt_issuer}, key="", algorithm="none")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token)


def test_wrong_token_type_rejected() -> None:
    s = get_settings()
    now = utcnow()
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "type": "refresh",
            "iss": s.jwt_issuer,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        s.jwt_secret_key,
        algorithm=s.jwt_algorithm,
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)


def test_refresh_tokens_are_random_and_hashed() -> None:
    a, b = generate_refresh_token(), generate_refresh_token()
    assert a != b and len(a) >= 64
    assert hash_token(a) != a and len(hash_token(a)) == 64


def test_insecure_secret_rejected() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(jwt_secret_key="x")  # too short
    with pytest.raises(ValidationError):
        Settings(jwt_secret_key="a" * 40, environment="production", cookie_secure=False)
