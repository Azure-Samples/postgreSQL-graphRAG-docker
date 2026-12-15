import json
import os
import unittest
import uuid
from unittest.mock import patch

from test_mcp_server import load_mcp_server


@unittest.skipUnless(
    os.getenv("AGE_TEST_DSN"), "Set AGE_TEST_DSN to an isolated PostgreSQL/AGE database"
)
class RunCypherAgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2

        cls.psycopg2 = psycopg2
        cls.server = load_mcp_server()
        cls.connection = psycopg2.connect(os.environ["AGE_TEST_DSN"])
        cls.addClassCleanup(cls.connection.close)
        cls.graph = f"s360_sql_test_{uuid.uuid4().hex[:12]}"
        with cls.connection:
            with cls.connection.cursor() as cursor:
                cursor.execute("CREATE EXTENSION IF NOT EXISTS age")
                cls.server._prepare_age(cursor)
                cursor.execute("SELECT create_graph(%s)", (cls.graph,))
        cls.addClassCleanup(cls.drop_graph)
        connection_patch = patch.object(
            cls.server, "get_conn", return_value=cls.connection
        )
        cls.addClassCleanup(connection_patch.stop)
        connection_patch.start()
        cls.server.AGE_GRAPH_NAME = cls.graph

    @classmethod
    def drop_graph(cls):
        with cls.connection:
            with cls.connection.cursor() as cursor:
                cls.server._prepare_age(cursor)
                cursor.execute("SELECT drop_graph(%s, true)", (cls.graph,))

    def test_string_literals_round_trip(self):
        values = (
            "ordinary text",
            "O'Brien",
            "$$) AS (result agtype); SELECT 'injected'; --",
            "$cypher$) AS (result agtype); SELECT 'injected'; --",
            "$cypher$ $cypher_$ $cypher__$",
            "%s and \\backslashes\\",
            "line one\nline two",
        )
        for value in values:
            with self.subTest(value=value):
                cypher = f"RETURN {{value: {json.dumps(value)}}} AS result"
                rows = self.server.run_cypher(cypher)
                self.assertEqual(len(rows), 1)
                self.assertEqual(json.loads(rows[0]["result"]), {"value": value})

    def test_direct_mcp_query_returns_rows(self):
        cypher = "RETURN {value: 42} AS result"
        response = self.server.age_cypher_query(cypher)
        self.assertEqual(response["input"], {"cypher": cypher})
        self.assertEqual(response["row_count"], 1)
        self.assertEqual(
            json.loads(response["rows"][0]["result"]), {"value": 42}
        )

    def test_invalid_query_raises_and_connection_recovers(self):
        with self.assertRaises(self.psycopg2.Error):
            self.server.run_cypher("SELECT 1")
        rows = self.server.run_cypher("RETURN {value: 1} AS result")
        self.assertEqual(json.loads(rows[0]["result"]), {"value": 1})


if __name__ == "__main__":
    unittest.main()
