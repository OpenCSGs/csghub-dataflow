from __future__ import annotations

import ast
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
INIT_DATA_DIR = REPO_ROOT / "data_server" / "database" / "Initialization_data"
OPERATOR_CONFIG_SQL = INIT_DATA_DIR / "operator_config.sql"
ALGO_TEMPLATES_SQL = INIT_DATA_DIR / "algo_templates.sql"
INITIALIZER_PY = REPO_ROOT / "data_server" / "database" / "initializer.py"

EXPECTED_REQUIRED_AUTH_TOKENS = {
    (159, 11),  # extract_qa_mapper
    (162, 8),   # generate_code_qa_pair_mapper
    (157, 21),  # optimize_instruction_mapper
    (132, 59),  # annotate_edu_train_bert_scorer_mapper
    (147, 58),  # encode_and_get_nearest_mapper
    (143, 61),  # pipeline_magpie_zh_mapper
    (136, 56),  # make_cosmopedia_mapper
}


def _parse_insert_rows(sql_text: str, table_name: str) -> list[list[str | None]]:
    """Parse PostgreSQL VALUES tuples for INSERT INTO "public"."<table>"."""
    prefix = f'INSERT INTO "public"."{table_name}" VALUES ('
    rows: list[list[str | None]] = []
    pos = 0
    while True:
        start = sql_text.find(prefix, pos)
        if start == -1:
            break
        i = start + len(prefix)
        fields: list[str | None] = []
        n = len(sql_text)
        while i < n:
            while i < n and sql_text[i] in " \t\r\n":
                i += 1
            if sql_text[i] == "'":
                i += 1
                chars: list[str] = []
                while i < n:
                    ch = sql_text[i]
                    if ch == "'":
                        if i + 1 < n and sql_text[i + 1] == "'":
                            chars.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        chars.append(ch)
                        i += 1
                fields.append("".join(chars))
            else:
                token_start = i
                while i < n and sql_text[i] not in ",)":
                    i += 1
                token = sql_text[token_start:i].strip()
                fields.append(None if token.upper() == "NULL" else token)
            while i < n and sql_text[i] in " \t\r\n":
                i += 1
            if sql_text[i] == ",":
                i += 1
                continue
            if sql_text[i] == ")":
                i += 1
                break
        rows.append(fields)
        pos = i
    return rows


def _read_init_data_version() -> str:
    tree = ast.parse(INITIALIZER_PY.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "INIT_DATA_VERSION":
                    return ast.literal_eval(node.value)
    raise AssertionError("INIT_DATA_VERSION not found in initializer.py")


class TestAuthTokenRequiredInitData(unittest.TestCase):
    def test_operator_config_auth_token_rows_required(self):
        sql_text = OPERATOR_CONFIG_SQL.read_text(encoding="utf-8")
        rows = _parse_insert_rows(sql_text, "operator_config")
        self.assertGreater(len(rows), 0)

        auth_token_rows = {}
        for row in rows:
            self.assertEqual(len(row), 16, f"Unexpected column count in row: {row[:3]}")
            if row[2] == "auth_token":
                config_id = int(row[0])
                operator_id = int(row[1])
                is_required = row[9]
                auth_token_rows[(config_id, operator_id)] = is_required

        self.assertEqual(set(auth_token_rows.keys()), EXPECTED_REQUIRED_AUTH_TOKENS)
        for key, is_required in auth_token_rows.items():
            self.assertEqual(is_required, "t", f"auth_token {key} must have is_required='t'")

    def test_algo_templates_auth_token_required_and_valid_yaml(self):
        sql_text = ALGO_TEMPLATES_SQL.read_text(encoding="utf-8")
        rows = _parse_insert_rows(sql_text, "algo_templates")
        self.assertEqual(len(rows), 8)

        found_auth_token_configs = set()
        for row in rows:
            self.assertEqual(len(row), 16, f"Unexpected column count in template row: {row[:3]}")
            template_id = int(row[0])
            backend_yaml = row[12]
            dsl_text = row[13]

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

        self.assertEqual(
            found_auth_token_configs,
            {
                (6, "annotate_edu_train_bert_scorer_mapper"),
                (4, "extract_qa_mapper"),
                (3, "optimize_instruction_mapper"),
            },
        )

    def test_init_data_version_bumped(self):
        self.assertEqual(_read_init_data_version(), "1.0.5")


if __name__ == "__main__":
    unittest.main()
