"""Unit tests for auth service timing-attack mitigation."""

from unittest.mock import MagicMock

import pytest

from app.core.exceptions import AppError
from app.services import auth_service


def test_authenticate_user_verifies_dummy_hash_for_unknown_email(monkeypatch) -> None:
    fake_db = MagicMock()
    fake_db.execute.return_value.scalar_one_or_none.return_value = None

    verify_mock = MagicMock(return_value=False)
    monkeypatch.setattr(auth_service, "verify_password", verify_mock)

    with pytest.raises(AppError) as exc_info:
        auth_service.authenticate_user(
            fake_db, email="missing@example.com", password="any-password"
        )

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "INVALID_CREDENTIALS"
    assert exc_info.value.message == "Invalid email or password."
    verify_mock.assert_called_once_with("any-password", auth_service._DUMMY_PASSWORD_HASH)
