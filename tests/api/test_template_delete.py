import asyncio
import importlib.util
import sys
import types
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import BaseModel

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "data_server"
    / "api"
    / "endpoints"
    / "template.py"
)


@pytest.fixture()
def template_module(tmp_path, monkeypatch):
    """Load the template endpoints without importing the heavy data engine."""
    modules = {
        "data_server": types.ModuleType("data_server"),
        "data_server.logic": types.ModuleType("data_server.logic"),
    }
    models = types.ModuleType("data_server.logic.models")
    models.Recipe = type("Recipe", (BaseModel,), {})
    config = types.ModuleType("data_server.logic.config")
    config.TEMPLATE_DIR = "templates"
    config.build_templates = lambda *args, **kwargs: []
    modules["data_server.logic.models"] = models
    modules["data_server.logic.config"] = config
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)

    spec = importlib.util.spec_from_file_location("_template_under_test", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "_template_under_test", module)
    spec.loader.exec_module(module)

    # remove_template resolves TEMPLATE_DIR against the current directory.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "templates").mkdir()
    return module


def _delete(module, template_id, user_id, isadmin=False):
    return asyncio.run(
        module.remove_template(template_id, user_id=user_id, isadmin=isadmin)
    )


def _create_template_file(tmp_path, template_id):
    path = tmp_path / "templates" / f"{template_id}.yaml"
    path.write_text("name: test\n", encoding="utf-8")
    return path


def test_delete_missing_template_returns_404_for_regular_user(template_module):
    with pytest.raises(HTTPException) as exc_info:
        _delete(template_module, "api-test-invalid-id", "lyhtest")

    assert exc_info.value.status_code == 404
    assert not str(exc_info.value.detail).startswith("403")


def test_delete_missing_template_returns_404_for_admin(template_module):
    with pytest.raises(HTTPException) as exc_info:
        _delete(template_module, "api-test-invalid-id", "1", isadmin=True)

    assert exc_info.value.status_code == 404


def test_delete_other_users_template_returns_403_and_keeps_file(
    template_module, tmp_path
):
    path = _create_template_file(tmp_path, "1_existing-template")

    with pytest.raises(HTTPException) as exc_info:
        _delete(template_module, "1_existing-template", "2")

    assert exc_info.value.status_code == 403
    assert path.exists()


def test_delete_own_template_removes_file(template_module, tmp_path):
    path = _create_template_file(tmp_path, "1_existing-template")

    result = _delete(template_module, "1_existing-template", "1")

    assert result == {"detail": "Successfully deleted."}
    assert not path.exists()


def test_delete_own_template_twice_returns_404(template_module, tmp_path):
    _create_template_file(tmp_path, "1_existing-template")
    _delete(template_module, "1_existing-template", "1")

    with pytest.raises(HTTPException) as exc_info:
        _delete(template_module, "1_existing-template", "1")

    assert exc_info.value.status_code == 404


def test_admin_can_delete_any_template(template_module, tmp_path):
    path = _create_template_file(tmp_path, "1_existing-template")

    result = _delete(template_module, "1_existing-template", "999", isadmin=True)

    assert result == {"detail": "Successfully deleted."}
    assert not path.exists()


@pytest.mark.parametrize(
    "template_id",
    [
        "1_../../secret",
        "../secret",
        "1_..",
        "1_/abs",
        "",
    ],
)
def test_delete_rejects_unsafe_template_id(template_module, tmp_path, template_id):
    secret = (tmp_path / "secret.yaml")
    secret.write_text("name: secret\n", encoding="utf-8")

    with pytest.raises(HTTPException) as exc_info:
        _delete(template_module, template_id, "1", isadmin=True)

    assert exc_info.value.status_code == 400
    assert secret.exists()
