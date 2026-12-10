from psycopg2 import sql as psycopg2_sql
from psycopg2.extras import RealDictCursor

from data_server.datasource.DatasourceModels import DataSourceTypeEnum
from data_server.datasource.schemas import DataSourceCreate
from data_server.datasource.services.connectors.postgres import PostgresConnector
from data_server.datasource.services.datasource import get_datasource_connector


def _render_sql(query):
    """Render psycopg2.sql composables without a live connection."""
    if isinstance(query, str):
        return query
    if isinstance(query, psycopg2_sql.Identifier):
        return '"' + query.string.replace('"', '""') + '"'
    if isinstance(query, psycopg2_sql.SQL):
        return query.string
    if isinstance(query, psycopg2_sql.Composed):
        return "".join(_render_sql(part) for part in query.seq)
    return str(query)


class _FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, query, params=None):
        self.executed.append((_render_sql(query), params))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _FakeConnection:
    def __init__(self, rows=None):
        self.cursor_obj = _FakeCursor(rows)
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def close(self):
        self.closed = True


class _FakePsycopg2:
    def __init__(self, connection=None, error=None):
        self.connection = connection
        self.error = error
        self.connect_kwargs = None

    def connect(self, **kwargs):
        self.connect_kwargs = kwargs
        if self.error:
            raise self.error
        return self.connection


def _make_datasource(source_type=DataSourceTypeEnum.POSTGRES.value):
    return DataSourceCreate(
        name="pg",
        des="postgres datasource",
        source_type=source_type,
        host="127.0.0.1",
        port=5432,
        username="postgres",
        password="postgres",
        database="demo",
    )


def _patch_psycopg2(monkeypatch, fake_module):
    monkeypatch.setattr(
        "data_server.datasource.services.connectors.postgres.psycopg2",
        fake_module,
    )


def _patch_connection(monkeypatch, rows=None):
    fake_conn = _FakeConnection(rows)
    _patch_psycopg2(monkeypatch, _FakePsycopg2(connection=fake_conn))
    return fake_conn


def test_datasource_type_enum_has_postgres():
    assert DataSourceTypeEnum.POSTGRES.value == 5


def test_get_datasource_connector_returns_postgres():
    connector = get_datasource_connector(_make_datasource())
    assert isinstance(connector, PostgresConnector)


def test_test_connection_success(monkeypatch):
    fake_conn = _patch_connection(monkeypatch, rows=[{"?column?": 1}])

    result = PostgresConnector(_make_datasource()).test_connection()

    assert result == {"success": True, "message": "Connection successful"}
    assert fake_conn.closed is True


def test_connect_uses_psycopg2_connection_params(monkeypatch):
    fake_module = _FakePsycopg2(connection=_FakeConnection())
    _patch_psycopg2(monkeypatch, fake_module)

    PostgresConnector(_make_datasource()).get_tables()

    assert fake_module.connect_kwargs["dbname"] == "demo"
    assert fake_module.connect_kwargs["cursor_factory"] is RealDictCursor
    assert fake_module.connect_kwargs["connect_timeout"] == 10


def test_test_connection_failure(monkeypatch):
    _patch_psycopg2(monkeypatch, _FakePsycopg2(error=RuntimeError("boom")))

    result = PostgresConnector(_make_datasource()).test_connection()

    assert result["success"] is False
    assert "boom" in result["message"]


def test_get_tables(monkeypatch):
    fake_conn = _patch_connection(
        monkeypatch, rows=[{"tablename": "users"}, {"tablename": "orders"}]
    )

    tables = PostgresConnector(_make_datasource()).get_tables()

    assert tables == ["users", "orders"]
    query, _ = fake_conn.cursor_obj.executed[0]
    assert "pg_catalog.pg_tables" in query
    assert fake_conn.closed is True


def test_get_tables_and_columns(monkeypatch):
    rows = [
        {"table_name": "users", "column_name": "id"},
        {"table_name": "users", "column_name": "name"},
        {"table_name": "orders", "column_name": "id"},
    ]
    _patch_connection(monkeypatch, rows=rows)

    result = PostgresConnector(_make_datasource()).get_tables_and_columns()

    assert result == [
        {"table_name": "users", "columns": [{"column_name": "id"}, {"column_name": "name"}]},
        {"table_name": "orders", "columns": [{"column_name": "id"}]},
    ]


def test_get_table_columns(monkeypatch):
    fake_conn = _patch_connection(
        monkeypatch, rows=[{"column_name": "id"}, {"column_name": "name"}]
    )

    columns = PostgresConnector(_make_datasource()).get_table_columns("users")

    assert columns == [{"column_name": "id"}, {"column_name": "name"}]
    query, params = fake_conn.cursor_obj.executed[0]
    assert "information_schema.columns" in query
    assert params == ("users",)


def test_get_table_total_count_quotes_table_name(monkeypatch):
    fake_conn = _patch_connection(monkeypatch, rows=[{"total_count": 3}])

    count = PostgresConnector(_make_datasource()).get_table_total_count("order items")

    assert count == 3
    query, _ = fake_conn.cursor_obj.executed[0]
    assert '"order items"' in query


def test_query_table_quotes_identifiers_and_paginates(monkeypatch):
    fake_conn = _patch_connection(monkeypatch, rows=[{"id": 1}, {"id": 2}])

    rows = PostgresConnector(_make_datasource()).query_table(
        "users", ["id", "name"], offset=10, limit=5
    )

    assert rows == [{"id": 1}, {"id": 2}]
    query, params = fake_conn.cursor_obj.executed[0]
    assert query == 'SELECT "id", "name" FROM "users" LIMIT %s OFFSET %s'
    assert params == (5, 10)


def test_execute_custom_query(monkeypatch):
    fake_conn = _patch_connection(monkeypatch, rows=[{"cnt": 1}])

    rows = PostgresConnector(_make_datasource()).execute_custom_query(
        "SELECT COUNT(*) AS cnt FROM users"
    )

    assert rows == [{"cnt": 1}]
    query, params = fake_conn.cursor_obj.executed[0]
    assert query == "SELECT COUNT(*) AS cnt FROM users"
    assert params is None
