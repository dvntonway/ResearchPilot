"""API smoke tests for health checks, request IDs, and unified error envelopes."""

from fastapi.testclient import TestClient

from app.api.v1.health import check_database_readiness
from app.core.config import Settings
from app.core.exceptions import AppError
from app.main import create_app


def _make_test_app(debug: bool = True):
    settings = Settings(app_env="development", debug=debug)
    return create_app(settings=settings)


def test_health_live_returns_alive_and_request_id() -> None:
    app = _make_test_app()
    client = TestClient(app)

    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    assert response.headers["X-Request-ID"].startswith("req_")


def test_health_live_echoes_provided_request_id() -> None:
    app = _make_test_app()
    client = TestClient(app)

    response = client.get("/health/live", headers={"X-Request-ID": "req_custom_123"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req_custom_123"


def test_health_ready_returns_200_when_database_is_ready() -> None:
    app = _make_test_app()
    app.dependency_overrides[check_database_readiness] = lambda: (True, "ok")
    client = TestClient(app)

    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_health_ready_returns_503_when_dependency_unready() -> None:
    app = _make_test_app()
    app.dependency_overrides[check_database_readiness] = lambda: (False, "unreachable")
    client = TestClient(app)

    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unreachable"}


def test_unified_error_envelope_for_app_error() -> None:
    app = _make_test_app()

    @app.get("/_test-error")
    def trigger_error() -> None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="The requested document could not be found.",
            status_code=404,
        )

    client = TestClient(app)
    response = client.get("/_test-error")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "DOCUMENT_NOT_FOUND"
    assert body["error"]["message"] == "The requested document could not be found."
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    assert body["error"]["details"] is None


def test_docs_hidden_when_debug_false() -> None:
    app = _make_test_app(debug=False)
    client = TestClient(app)

    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_validation_error_strips_raw_input() -> None:
    from pydantic import BaseModel, Field

    class SecretPayload(BaseModel):
        password: str = Field(min_length=12)

    app = _make_test_app()

    @app.post("/_test-validate")
    def trigger_validation(payload: SecretPayload) -> dict[str, str]:
        return {"ok": payload.password}

    client = TestClient(app)
    response = client.post("/_test-validate", json={"password": "tiny-sec"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "tiny-sec" not in response.text
    for err in body["error"]["details"]:
        assert set(err.keys()) == {"loc", "msg", "type"}


def test_cors_exposes_request_id_header() -> None:
    app = create_app(
        settings=Settings(
            _env_file=None, app_env="development", allowed_origins="http://localhost:3000"
        )
    )
    client = TestClient(app)

    response = client.get("/health/live", headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "X-Request-ID" in response.headers.get("access-control-expose-headers", "")
