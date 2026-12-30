"""Unit tests for the asyncpg URL normalizer.

The normalizer translates libpq-style ``sslmode=`` query parameters that
asyncpg cannot parse into ``connect_args`` it accepts. Regressing this
silently breaks every database call in production, so we keep the cases
explicit here.
"""

import ssl

import pytest

from app.core.config import Settings, settings
from app.db.database import _normalize_async_pg_url


@pytest.mark.parametrize("mode", [None, "on", "off"])
def test_jit_only_on_explicit_asyncpg_setting(monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv("SOCAI2_POSTGRES_JIT", raising=False)
    else:
        monkeypatch.setenv("SOCAI2_POSTGRES_JIT", mode)
    monkeypatch.setattr(settings, "SOCAI2_POSTGRES_JIT", Settings(_env_file=None).SOCAI2_POSTGRES_JIT)
    expected = {"ssl": "verify-full"}
    if mode is not None:
        expected["server_settings"] = {"jit": mode}
    for scheme in ("postgresql", "postgresql+asyncpg"):
        _, args = _normalize_async_pg_url(f"{scheme}://localhost/db?sslmode=verify-full")
        assert args == expected
    other = "postgresql+psycopg://localhost/db?sslmode=verify-full"
    assert _normalize_async_pg_url(other) == (other, {})


def test_postgres_scheme_rewritten_to_asyncpg():
    url, args = _normalize_async_pg_url("postgres://u:p@h:5432/db")
    assert url == "postgresql+asyncpg://u:p@h:5432/db"
    assert args == {}


def test_postgresql_scheme_rewritten_to_asyncpg():
    url, args = _normalize_async_pg_url("postgresql://u:p@h:5432/db")
    assert url == "postgresql+asyncpg://u:p@h:5432/db"
    assert args == {}


def test_explicit_driver_left_alone():
    url, args = _normalize_async_pg_url("postgresql+asyncpg://u:p@h/db")
    assert url == "postgresql+asyncpg://u:p@h/db"
    assert args == {}


def test_sslmode_require_needs_no_client_certificate_or_ca(monkeypatch):
    monkeypatch.setenv("PGSSLROOTCERT", "/missing/old-ca.crt")
    monkeypatch.setenv("PGSSLCERT", "/missing/old-client.crt")
    monkeypatch.setenv("PGSSLKEY", "/missing/old-client.key")
    url, args = _normalize_async_pg_url("postgresql://u:p@h/db?sslmode=require")
    assert url == "postgresql+asyncpg://u:p@h/db"
    assert isinstance(args["ssl"], ssl.SSLContext)
    assert args["ssl"].verify_mode == ssl.CERT_NONE
    assert args["ssl"].check_hostname is False
    assert args["ssl"].get_ca_certs() == []


def test_sslmode_disable_translated_to_false():
    url, args = _normalize_async_pg_url("postgres://u:p@h/db?sslmode=disable")
    assert url == "postgresql+asyncpg://u:p@h/db"
    assert args == {"ssl": False}


def test_other_query_params_preserved():
    url, args = _normalize_async_pg_url("postgresql://u:p@h/db?application_name=aisoc&sslmode=verify-full")
    assert "application_name=aisoc" in url
    assert "sslmode" not in url
    assert args == {"ssl": "verify-full"}


def test_channel_binding_stripped():
    url, args = _normalize_async_pg_url("postgresql://u:p@h/db?sslmode=require&channel_binding=require")
    assert "channel_binding" not in url
    assert args["ssl"].verify_mode == ssl.CERT_NONE


def test_explicit_psycopg_password_connection_preserves_require():
    original = "postgresql+psycopg://u:p@h:5432/db?sslmode=require"
    url, args = _normalize_async_pg_url(original)
    assert url == original and args == {}
