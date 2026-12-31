from __future__ import annotations

import ast
import importlib.util
import re
import sqlite3
import sys
import types
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
INIT_DATA_DIR = REPO_ROOT / "data_server" / "database" / "Initialization_data"
OPERATOR_CONFIG_SQL = INIT_DATA_DIR / "operator_config.sql"
ALGO_TEMPLATES_SQL = INIT_DATA_DIR / "algo_templates.sql"
INITIALIZER_PY = REPO_ROOT / "data_server" / "database" / "initializer.py"
COSMOPEDIA_MAPPER_PY = (
    REPO_ROOT / "data_engine" / "ops" / "mapper" / "text_make_cosmopedia.py"
)
COSMOPEDIA_PREPROCESS_PY = (
    REPO_ROOT / "data_engine" / "tools" / "preprocess" / "make_cosmopedia_preprocess.py"
)
LEGACY_COSMOPEDIA_PY = (
    REPO_ROOT / "data_engine" / "tools" / "legacies" / "make_cosmopedia.py"
)

EXPECTED_REQUIRED_AUTH_TOKENS = {
    (159, 11),  # extract_qa_mapper
    (162, 8),   # generate_code_qa_pair_mapper
    (157, 21),  # optimize_instruction_mapper
    (132, 59),  # annotate_edu_train_bert_scorer_mapper
    (147, 58),  # encode_and_get_nearest_mapper
    (143, 61),  # pipeline_magpie_zh_mapper
    (136, 56),  # make_cosmopedia_mapper
}

CREDENTIAL_LITERAL_RE = re.compile(
    r"(?:[0-9a-fA-F]{32,}|sk-[A-Za-z0-9_-]{16,})"
)

MIN_INIT_DATA_VERSION = (1, 0, 5)

TABLE_COLUMNS = {
    "operator_config": (
        "id", "operator_id", "config_name", "config_type", "select_options",
        "default_value", "min_value", "max_value", "slider_step",
        "is_required", "is_spinner", "spinner_step", "final_value",
        "created_at", "updated_at", "config_description",
    ),
    "algo_templates": (
        "id", "user_id", "name", "description", "type", "buildin",
        "project_name", "dataset_path", "exprot_path", "np", "open_tracer",
        "trace_num", "backend_yaml", "dslText", "created_at", "updated_at",
    ),
}


def _parse_insert_rows(sql_text: str, table_name: str) -> list[dict[str, object]]:
    """Parse PostgreSQL INSERT rows via stdlib sqlite3 instead of a hand-written parser."""
    columns = TABLE_COLUMNS[table_name]
    insert_statements: list[str] = []
    buffer = ""
    for line in sql_text.splitlines(keepends=True):
        buffer += line
        if not sqlite3.complete_statement(buffer):
            continue
        if re.search(
            rf'\bINSERT\s+INTO\s+"public"\."{re.escape(table_name)}"',
            buffer,
            flags=re.IGNORECASE,
        ):
            insert_statements.append(buffer.strip())
        buffer = ""
    if buffer.strip():
        raise AssertionError(f"Unterminated SQL statement in {table_name}.sql")

    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("ATTACH DATABASE ':memory:' AS public")
        quoted_columns = ", ".join(f'"{column}"' for column in columns)
        conn.execute(
            f'CREATE TABLE "public"."{table_name}" ({quoted_columns})'
        )
        conn.executescript("\n".join(insert_statements))
        conn.row_factory = sqlite3.Row
        return [
            {column: row[column] for column in columns}
            for row in conn.execute(
                f'SELECT * FROM "public"."{table_name}"'
            ).fetchall()
        ]
    finally:
        conn.close()


def _read_init_data_version() -> str:
    tree = ast.parse(INITIALIZER_PY.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "INIT_DATA_VERSION":
                    return ast.literal_eval(node.value)
    raise AssertionError("INIT_DATA_VERSION not found in initializer.py")


def _load_cosmopedia_mapper_class():
    """Import MakeCosmopediaMapper without importing heavy data_engine dependencies."""
    module_name = "data_engine.ops.mapper._cosmopedia_mapper_under_test"
    module_names = (
        "data_engine",
        "data_engine.ops",
        "data_engine.ops.mapper",
        "data_engine.ops.base_op",
        "data_engine.ops.common",
        module_name,
    )
    saved_modules = {name: sys.modules.get(name) for name in module_names}
    try:
        data_engine = types.ModuleType("data_engine")
        data_engine.__path__ = []
        ops = types.ModuleType("data_engine.ops")
        ops.__path__ = []
        mapper_pkg = types.ModuleType("data_engine.ops.mapper")
        mapper_pkg.__path__ = []
        base_op = types.ModuleType("data_engine.ops.base_op")

        class _Registry:
            def register_module(self, name):
                def decorator(cls):
                    return cls

                return decorator

        class _StubMapper:
            def __init__(self, *args, **kwargs):
                pass

        base_op.OPERATORS = _Registry()
        base_op.Mapper = _StubMapper
        base_op.Sample = type("Sample", (), {"__init__": lambda self, *a, **k: None})
        base_op.Param = type("Param", (), {"__init__": lambda self, *a, **k: None})
        base_op.DataType = type("DataType", (), {"STRING": "STRING"})

        common = types.ModuleType("data_engine.ops.common")
        common.chat_with_model = lambda *args, **kwargs: ""

        sys.modules["data_engine"] = data_engine
        sys.modules["data_engine.ops"] = ops
        sys.modules["data_engine.ops.mapper"] = mapper_pkg
        sys.modules["data_engine.ops.base_op"] = base_op
        sys.modules["data_engine.ops.common"] = common

        spec = importlib.util.spec_from_file_location(module_name, COSMOPEDIA_MAPPER_PY)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module.MakeCosmopediaMapper
    finally:
        for name, saved in saved_modules.items():
            if saved is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved


class TestAuthTokenRequiredInitData(unittest.TestCase):
    def test_operator_config_auth_token_rows_required(self):
        sql_text = OPERATOR_CONFIG_SQL.read_text(encoding="utf-8")
        rows = _parse_insert_rows(sql_text, "operator_config")
        self.assertGreater(len(rows), 0)

        auth_token_rows = {}
        for row in rows:
            if row["config_name"] == "auth_token":
                key = (int(row["id"]), int(row["operator_id"]))
                auth_token_rows[key] = row["is_required"]

        self.assertEqual(set(auth_token_rows.keys()), EXPECTED_REQUIRED_AUTH_TOKENS)
        for key, is_required in auth_token_rows.items():
            self.assertEqual(is_required, "t", f"auth_token {key} must have is_required='t'")

    def test_operator_config_auth_token_defaults_have_no_hardcoded_credentials(self):
        sql_text = OPERATOR_CONFIG_SQL.read_text(encoding="utf-8")
        rows = _parse_insert_rows(sql_text, "operator_config")
        auth_token_rows = {
            (int(row["id"]), int(row["operator_id"])): row
            for row in rows
            if row["config_name"] == "auth_token"
        }
        self.assertEqual(set(auth_token_rows), EXPECTED_REQUIRED_AUTH_TOKENS)
        for key, row in auth_token_rows.items():
            self.assertIn(
                row["default_value"],
                (None, ""),
                f"auth_token {key} must not ship a hardcoded default credential",
            )

    def test_algo_templates_auth_token_required_and_valid_yaml(self):
        sql_text = ALGO_TEMPLATES_SQL.read_text(encoding="utf-8")
        rows = _parse_insert_rows(sql_text, "algo_templates")
        self.assertEqual(len(rows), 8)

        found_auth_token_configs = set()
        for row in rows:
            template_id = int(row["id"])
            backend_yaml = row["backend_yaml"]
            dsl_text = row["dslText"]

            backend_data = yaml.safe_load(backend_yaml)
            self.assertIsInstance(backend_data, dict, f"Invalid backend_yaml for template {template_id}")

            dsl_data = yaml.safe_load(dsl_text)
            self.assertIsInstance(dsl_data, dict, f"Invalid dslText for template {template_id}")

            process = dsl_data.get("process") or {}
            for node in process.values():
                op_name = node.get("operator_name")
                for cfg in node.get("configs") or []:
                    if cfg.get("config_name") == "auth_token":
                        found_auth_token_configs.add((template_id, op_name))
                        self.assertIs(
                            cfg.get("is_required"),
                            True,
                            f"Template {template_id} ({op_name}) auth_token must have is_required=True",
                        )
                        self.assertIn(
                            cfg.get("final_value"),
                            (None, ""),
                            f"Template {template_id} ({op_name}) auth_token must not have a default value",
                        )

        self.assertEqual(
            found_auth_token_configs,
            {
                (6, "annotate_edu_train_bert_scorer_mapper"),
                (4, "extract_qa_mapper"),
                (3, "optimize_instruction_mapper"),
            },
        )

    def test_make_cosmopedia_mapper_keeps_auth_token(self):
        mapper_cls = _load_cosmopedia_mapper_class()
        with self.assertRaises(ValueError):
            mapper_cls()
        with self.assertRaises(ValueError):
            mapper_cls(auth_token="")
        self.assertEqual(mapper_cls(auth_token="test-token").auth_token, "test-token")

    def test_cosmopedia_tools_have_no_hardcoded_credentials(self):
        for path in (COSMOPEDIA_PREPROCESS_PY, LEGACY_COSMOPEDIA_PY):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertIsNone(
                        CREDENTIAL_LITERAL_RE.fullmatch(node.value),
                        f"{path.relative_to(REPO_ROOT)}:{node.lineno} "
                        "must not contain a hardcoded credential literal",
                    )

    def test_legacy_cosmopedia_auth_token_default_is_empty(self):
        tree = ast.parse(
            LEGACY_COSMOPEDIA_PY.read_text(encoding="utf-8"),
            filename=str(LEGACY_COSMOPEDIA_PY),
        )
        main_fn = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        positional_args = main_fn.args.args
        defaults = main_fn.args.defaults
        arg_defaults = dict(
            zip(
                [arg.arg for arg in positional_args[len(positional_args) - len(defaults):]],
                defaults,
            )
        )
        auth_token_default = arg_defaults.get("auth_token")
        if auth_token_default is not None:
            self.assertIsInstance(auth_token_default, ast.Constant)
            self.assertIn(auth_token_default.value, (None, ""))

    def test_parse_insert_rows_handles_sql_quoting_and_multiline(self):
        sql = (
            "-- leading comment\n"
            'INSERT INTO "public"."operator_config"\n'
            "VALUES (999, 1, 'auth_token', 'input', NULL, 'a''b, (c)\nline2', "
            "NULL, NULL, NULL, 't', 'f', NULL, NULL, '2025-01-01', "
            "'2025-01-01', NULL);\n"
        )
        rows = _parse_insert_rows(sql, "operator_config")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["default_value"], "a'b, (c)\nline2")
        self.assertIsNone(rows[0]["select_options"])

    def test_init_data_version_bumped(self):
        version = _read_init_data_version()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        parsed = tuple(int(part) for part in version.split("."))
        self.assertGreaterEqual(
            parsed,
            MIN_INIT_DATA_VERSION,
            f"INIT_DATA_VERSION {version} must be >= 1.0.5 for the auth_token SQL changes",
        )


if __name__ == "__main__":
    unittest.main()
