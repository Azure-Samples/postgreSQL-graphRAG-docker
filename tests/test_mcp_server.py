import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, mock_open, patch

import psycopg2.sql


def load_mcp_server():
    # Isolate the SQL helper from optional ML dependencies and startup prompt I/O.
    module_names = (
        "pandas",
        "yaml",
        "mcp",
        "mcp.server",
        "mcp.server.fastmcp",
        "graphrag",
        "graphrag.api",
        "graphrag.api.query",
        "graphrag.config",
        "graphrag.config.models",
        "graphrag.config.models.graph_rag_config",
    )
    dependencies = {name: MagicMock() for name in module_names}
    dependencies.update(
        {"psycopg2": psycopg2, "psycopg2.sql": psycopg2.sql}
    )
    fast_mcp = dependencies["mcp.server.fastmcp"].FastMCP.return_value
    fast_mcp.tool.return_value = lambda function: function
    path = Path(__file__).resolve().parents[1] / "project_folder" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("mcp_server_under_test", path)
    server = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, dependencies), patch("builtins.open", mock_open()):
        spec.loader.exec_module(server)
    return server


class RunCypherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_mcp_server()

    def setUp(self):
        self.connection = MagicMock()
        self.cursor = (
            self.connection.__enter__.return_value.cursor.return_value
            .__enter__.return_value
        )
        get_conn_patch = patch.object(
            self.server, "get_conn", return_value=self.connection
        )
        self.addCleanup(get_conn_patch.stop)
        self.get_conn = get_conn_patch.start()
        prepare_age_patch = patch.object(self.server, "_prepare_age")
        self.addCleanup(prepare_age_patch.stop)
        self.prepare_age = prepare_age_patch.start()

    def test_returns_rows_and_prepares_age(self):
        self.cursor.fetchall.return_value = [
            ('{"name": "Alice"}',),
            ('{"name": "Bob"}',),
        ]
        result = self.server.run_cypher("MATCH (n) RETURN n")
        self.assertEqual(
            result,
            [{"result": '{"name": "Alice"}'}, {"result": '{"name": "Bob"}'}],
        )
        self.prepare_age.assert_called_once_with(self.cursor)
        self.get_conn.assert_called_once_with()

    def test_database_errors_propagate(self):
        self.cursor.execute.side_effect = RuntimeError("query failed")
        with self.assertRaisesRegex(RuntimeError, "query failed"):
            self.server.run_cypher("RETURN 1")
        self.cursor.fetchall.assert_not_called()


if __name__ == "__main__":
    unittest.main()
