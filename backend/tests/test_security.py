"""密码哈希与 JWT 的离线测试。"""

import pytest

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_and_verify() -> None:
    hashed = hash_password("s3cret-pass")
    assert hashed != "s3cret-pass"
    assert hashed.startswith("$argon2")
    assert verify_password("s3cret-pass", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_verify_password_tolerates_invalid_hash() -> None:
    assert verify_password("anything", "not-a-hash") is False


def test_jwt_round_trip_and_expiry() -> None:
    settings = Settings(app_env="test", jwt_secret="unit-test-secret-0123456789abcdef-0123456789abcdef", jwt_expire_minutes=30)
    token = create_access_token(42, settings)
    assert decode_access_token(token, settings) == 42

    expired = Settings(app_env="test", jwt_secret="unit-test-secret-0123456789abcdef-0123456789abcdef", jwt_expire_minutes=-1)
    expired_token = create_access_token(42, expired)
    with pytest.raises(ValueError):
        decode_access_token(expired_token, settings)


def test_jwt_rejects_tampered_or_wrong_secret() -> None:
    settings = Settings(app_env="test", jwt_secret="unit-test-secret-0123456789abcdef-0123456789abcdef")
    token = create_access_token(1, settings)

    with pytest.raises(ValueError):
        decode_access_token(token + "x", settings)
    with pytest.raises(ValueError):
        decode_access_token(token, Settings(app_env="test", jwt_secret="other-test-secret-0123456789abcdef-0123456789abcdef"))
    with pytest.raises(ValueError):
        decode_access_token("not.a.jwt", settings)
