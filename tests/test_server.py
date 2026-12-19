import pytest
from fastapi.testclient import TestClient

from baton import server
from baton.llm import LLMError
from baton.mock import MockLLM

URL = "/api/cases/found_down"


class Broken:
    name, live = "broken", False

    def ask(self, system, user, schema):
        raise LLMError("Could not reach the API.")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "llm", MockLLM())
    server.sessions.clear()
    return TestClient(server.app)


def test_a_case_plays_over_http(client):
    while not (snap := client.post(f"{URL}/ems").json())["ems"]["done"]:
        pass
    client.post(f"{URL}/witness/start")
    snap = client.post(f"{URL}/witness/reply", json={"text": "I'm in the car right behind the ambulance."}).json()
    assert snap["witness"]["pending"] == "driving_pause"


def test_when_the_model_fails_nothing_changes(client, monkeypatch):
    client.post(f"{URL}/ems")
    before = client.get(URL).json()
    monkeypatch.setattr(server.sessions["found_down"], "llm", Broken())
    response = client.post(f"{URL}/ems")
    assert response.status_code == 502 and "Could not reach" in response.json()["detail"]
    after = client.get(URL).json()
    assert {k: v for k, v in after.items() if k != "llm"} == {k: v for k, v in before.items() if k != "llm"}


def test_the_mock_refuses_lines_it_does_not_know(client):
    """It must never look as if it understood something it didn't."""
    while not client.post(f"{URL}/ems").json()["ems"]["done"]:
        pass
    client.post(f"{URL}/witness/start")
    response = client.post(f"{URL}/witness/reply", json={"text": "He's been like this since noon."})
    assert response.status_code == 502 and "only knows the scripted lines" in response.json()["detail"]


def test_unknown_case(client):
    assert client.get("/api/cases/nope").status_code == 404
