"""Unit tests verifying Alembic ignores Supabase-managed schemas and non-app tables."""

from sqlalchemy import Column, Integer, MetaData, Table

from app.db.base import APP_TABLES, include_name, include_object


def test_include_name_allows_only_app_schema() -> None:
    assert include_name(None, "schema", {}) is True
    assert include_name("public", "schema", {}) is True
    for forbidden in ("auth", "storage", "extensions", "realtime", "vault", "pgbouncer"):
        assert include_name(forbidden, "schema", {}) is False


def test_include_name_allows_only_app_tables() -> None:
    for table_name in APP_TABLES:
        assert include_name(table_name, "table", {}) is True
    assert include_name("objects", "table", {}) is False
    assert include_name("migrations", "table", {}) is False


def test_include_object_ignores_foreign_schema_even_with_same_table_name() -> None:
    meta = MetaData()
    supabase_users = Table("users", meta, Column("id", Integer), schema="auth")
    app_users = Table("users", meta, Column("id", Integer), schema="public")
    extra_table = Table("scratch_notes", meta, Column("id", Integer), schema="public")

    assert include_object(supabase_users, "users", "table", True, None) is False
    assert include_object(app_users, "users", "table", True, None) is True
    assert include_object(extra_table, "scratch_notes", "table", True, None) is False
