"""시험이 저장소 루트의 실제 .env 를 읽지 않는지 확인합니다."""

import os

import pytest
from dotenv import load_dotenv

from slotagent.common import db, llm


def test_load_dotenv_does_not_change_the_environment(tmp_path):
    path = tmp_path / ".env"
    path.write_text("SLOTAGENT_GUARD_PROBE=leaked\n", encoding="utf-8")
    assert load_dotenv(path) is False
    assert "SLOTAGENT_GUARD_PROBE" not in os.environ


def test_database_url_and_api_keys_do_not_fall_back_to_the_real_file(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(db.DatabaseConfigurationError):
        db.get_database_url()
    for provider, name in llm.KEY_NAMES.items():
        monkeypatch.delenv(name, raising=False)
        with pytest.raises(ValueError, match=name):
            llm._api_key(provider)
