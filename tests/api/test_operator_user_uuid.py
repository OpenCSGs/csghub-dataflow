import base64
import importlib
import json
import sys
import time
import types
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ENDPOINT = "/api/v1/dataflow/operator/types/grouped-by-condition"
VALID_NANOID = "V1StGXR8_Z5jdHi6B-myT"


class _FakeDb:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def _make_jwt(payload):
    def encode(data):
        raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{encode({'alg': 'HS256', 'typ': 'JWT'})}.{encode(payload)}.signature"


@pytest.fixture()
def operator_api(monkeypatch):
    """Load the operator endpoint with a stub DB module and a fake mapper."""
    session_stub = types.ModuleType("data_server.database.session")
    session_stub.get_sync_session = lambda: None
    monkeypatch.setitem(sys.modules, "data_server.database.session", session_stub)

    original_operator = sys.modules.pop("data_server.api.endpoints.operator", None)
    try:
        operator_module = importlib.import_module("data_server.api.endpoints.operator")

        calls = []

        def fake_get_grouped_operators(db, uuid, paths):
            calls.append({"db": db, "uuid": uuid, "paths": paths})
            return [
                {
                    "typeName": "Mapper",
                    "list": [
                        {
                            "id": 1,
                            "operator_name": "sample",
                            "icon": None,
                            "configs": [],
                        }
                    ],
                }
            ]

        monkeypatch.setattr(
            operator_module,
            "get_operators_grouped_by_condition",
            fake_get_grouped_operators,
        )

        fake_db = _FakeDb()
        app = FastAPI()
        app.include_router(operator_module.router, prefix="/api/v1/dataflow/operator")
        app.dependency_overrides[operator_module.get_sync_session] = lambda: fake_db

        with TestClient(app) as client:
            yield SimpleNamespace(client=client, calls=calls, db=fake_db)
    finally:
        sys.modules.pop("data_server.api.endpoints.operator", None)
        if original_operator is not None:
            sys.modules["data_server.api.endpoints.operator"] = original_operator


def test_valid_user_uuid_returns_operator_list(operator_api):
    response = operator_api.client.get(
        ENDPOINT, headers={"User-UUID": VALID_NANOID}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"][0]["typeName"] == "Mapper"
    assert operator_api.calls == [
        {"db": operator_api.db, "uuid": VALID_NANOID, "paths": []}
    ]
    assert operator_api.db.closed is True


def test_valid_user_uuid_with_full_path(operator_api):
    response = operator_api.client.get(
        ENDPOINT,
        params={"full_path": "org/a,org/b"},
        headers={"User-UUID": VALID_NANOID},
    )

    assert response.status_code == 200
    assert operator_api.calls[0]["uuid"] == VALID_NANOID
    assert operator_api.calls[0]["paths"] == ["org/a", "org/b"]


@pytest.mark.parametrize(
    "header_name,header_value",
    [
        ("User-UUID", VALID_NANOID),
        ("user-uuid", VALID_NANOID),
        ("USER-UUID", VALID_NANOID),
        ("User-UUID", f"  {VALID_NANOID}\t"),
    ],
)
def test_user_uuid_header_is_case_insensitive_and_trimmed(
    operator_api, header_name, header_value
):
    response = operator_api.client.get(
        ENDPOINT, headers={header_name: header_value}
    )

    assert response.status_code == 200
    assert operator_api.calls[0]["uuid"] == VALID_NANOID


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"User-UUID": ""},
        {"User-UUID": "   "},
        {"User-UUID": " \t\n "},
    ],
)
def test_missing_or_blank_user_uuid_returns_401(operator_api, headers):
    response = operator_api.client.get(ENDPOINT, headers=headers)

    assert response.status_code == 401
    assert response.json()["detail"] == "User-UUID header is missing"
    assert operator_api.calls == []


@pytest.mark.parametrize(
    "value",
    [
        "bad uuid",
        "uuid/with/slash",
        "uuid.with.dots",
        "uuid,other",
        "V1StGXR8_Z5jdHi6B-myT!",
        "uuid;drop",
        "a" * 65,
    ],
)
def test_invalid_user_uuid_returns_401(operator_api, value):
    response = operator_api.client.get(
        ENDPOINT, headers={"User-UUID": value}
    )

    assert response.status_code == 401
    assert "Invalid User-UUID header" in response.json()["detail"]
    assert operator_api.calls == []


def test_other_identity_headers_are_not_used_as_fallback(operator_api):
    response = operator_api.client.get(
        ENDPOINT,
        headers={
            "X-User-UUID": VALID_NANOID,
            "User-Id": "1",
            "User-Name": "alice",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "User-UUID header is missing"
    assert operator_api.calls == []


def test_jwt_uuid_is_not_used_as_fallback_or_identity(operator_api):
    token = _make_jwt({"uuid": "jwt-user-uuid", "exp": int(time.time()) + 3600})
    authorization = f"Bearer {token}"

    # A JWT uuid alone must not be used as the request identity.
    response = operator_api.client.get(
        ENDPOINT, headers={"Authorization": authorization}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "User-UUID header is missing"
    assert operator_api.calls == []

    # When both are present, the User-UUID header is the identity.
    response = operator_api.client.get(
        ENDPOINT,
        headers={
            "Authorization": authorization,
            "User-UUID": "header-user-uuid",
        },
    )
    assert response.status_code == 200
    assert operator_api.calls[0]["uuid"] == "header-user-uuid"

    # A malformed Authorization header does not affect the header identity.
    response = operator_api.client.get(
        ENDPOINT,
        headers={
            "Authorization": "Bearer not-a-jwt",
            "User-UUID": VALID_NANOID,
        },
    )
    assert response.status_code == 200
    assert operator_api.calls[-1]["uuid"] == VALID_NANOID
