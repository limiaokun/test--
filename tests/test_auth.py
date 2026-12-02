import base64

from issue_fix_bot.auth import AuthDirectory, authenticate_request


def test_auth_disabled_returns_anonymous() -> None:
    assert authenticate_request({}, None) == "anonymous"
    assert authenticate_request({}, AuthDirectory({})) == "anonymous"


def test_bearer_token_matches_operator() -> None:
    auth = AuthDirectory({"alice": "secret-a", "bob": "secret-b"})
    assert authenticate_request({"Authorization": "Bearer secret-b"}, auth) == "bob"
    assert authenticate_request({"Authorization": "Bearer nope"}, auth) is None


def test_basic_auth_matches_operator() -> None:
    auth = AuthDirectory({"alice": "secret-a"})
    token = base64.b64encode(b"alice:secret-a").decode("ascii")
    assert authenticate_request({"Authorization": f"Basic {token}"}, auth) == "alice"
    bad = base64.b64encode(b"alice:wrong").decode("ascii")
    assert authenticate_request({"Authorization": f"Basic {bad}"}, auth) is None


def test_x_operator_token_header() -> None:
    auth = AuthDirectory.from_token("solo-token", operator="ops")
    assert authenticate_request({"X-Operator-Token": "solo-token"}, auth) == "ops"


def test_from_env_map(monkeypatch) -> None:
    monkeypatch.setenv("OP_TOKEN", "value")
    auth = AuthDirectory.from_env_map({"alice": "OP_TOKEN"})
    assert auth.operators["alice"] == "value"
