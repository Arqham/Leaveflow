from fastapi.testclient import TestClient

from app.main import create_app


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_apps_use_separate_engines(tmp_path):
    first_url = f"sqlite:///{(tmp_path / 'first.db').as_posix()}"
    second_url = f"sqlite:///{(tmp_path / 'second.db').as_posix()}"

    first = create_app(database_url=first_url)
    second = create_app(database_url=second_url)

    assert first.state.engine is not second.state.engine
    assert first.state.engine.url.database != second.state.engine.url.database