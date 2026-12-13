import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from data_server.datasource.schemas import DataSourceBase


class PostgresConnector:
    def __init__(self, datasource: DataSourceBase):
        self.datasource = datasource

    def _connect(self):
        return psycopg2.connect(
            host=self.datasource.host,
            port=self.datasource.port,
            user=self.datasource.username,
            password=self.datasource.password,
            dbname=self.datasource.database,
            cursor_factory=RealDictCursor,
            connect_timeout=10,
        )

    def test_connection(self):
        try:
            conn = self._connect()
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
                return {"success": True, "message": "Connection successful"}
            finally:
                conn.close()
        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_tables(self):
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT tablename FROM pg_catalog.pg_tables "
                    "WHERE schemaname = current_schema() ORDER BY tablename"
                )
                return [row["tablename"] for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_tables_and_columns(self):
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT table_name, column_name "
                    "FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "ORDER BY table_name, ordinal_position"
                )
                results = cursor.fetchall()

                tables_dict = {}
                for row in results:
                    tables_dict.setdefault(row["table_name"], []).append(
                        {"column_name": row["column_name"]}
                    )

                return [
                    {"table_name": table, "columns": columns}
                    for table, columns in tables_dict.items()
                ]
        finally:
            conn.close()

    def get_table_columns(self, table_name: str):
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = %s "
                    "ORDER BY ordinal_position",
                    (table_name,),
                )
                return [{"column_name": row["column_name"]} for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_table_total_count(self, table_name):
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    sql.SQL("SELECT COUNT(*) AS total_count FROM {}").format(
                        sql.Identifier(table_name)
                    )
                )
                result = cursor.fetchone()
                return result["total_count"]
        finally:
            conn.close()

    def query_table(self, table_name: str, columns: list, offset: int, limit: int) -> list:
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                query = sql.SQL("SELECT {} FROM {} LIMIT %s OFFSET %s").format(
                    sql.SQL(", ").join(sql.Identifier(column) for column in columns),
                    sql.Identifier(table_name),
                )
                cursor.execute(query, (limit, offset))
                return cursor.fetchall()
        finally:
            conn.close()

    def execute_custom_query(self, query: str) -> list:
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(query)
                return cursor.fetchall()
        finally:
            conn.close()
