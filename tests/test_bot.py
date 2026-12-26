import json
import os

import httpx
import pytest

from bot_checker.bot import DEFAULT_MODEL, BotError, get_reply
from bot_checker.config import MissingKeyError

HELLO = [{"role": "user", "content": "Hello"}]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    # Restores os.environ afterwards, including anything load_dotenv adds.
    monkeypatch.setattr(os, "environ", os.environ.copy())
    os.environ["OPENROUTER_API_KEY"] = "test-key"
    os.environ.pop("OPENROUTER_MODEL", None)
    monkeypatch.chdir(tmp_path)


def fake_client(status=200, requests=None, **response):
    def handle(request):
        if requests is not None:
            requests.append(request)
        return httpx.Response(status, **response)

    return httpx.Client(transport=httpx.MockTransport(handle))


def answer(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_sends_key_from_environment_and_returns_reply():
    requests = []
    assert get_reply(HELLO, fake_client(requests=requests, json=answer(" Hi! "))) == "Hi!"
    assert requests[0].headers["Authorization"] == "Bearer test-key"
    sent = json.loads(requests[0].content)
    assert sent["model"] == DEFAULT_MODEL
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][1:] == HELLO


def test_model_can_be_changed_in_env_file(tmp_path):
    (tmp_path / ".env").write_text("OPENROUTER_MODEL=some/model\n")
    requests = []
    get_reply(HELLO, fake_client(requests=requests, json=answer("Hi!")))
    assert json.loads(requests[0].content)["model"] == "some/model"


def test_missing_key_sends_nothing():
    del os.environ["OPENROUTER_API_KEY"]
    requests = []
    with pytest.raises(MissingKeyError):
        get_reply(HELLO, fake_client(requests=requests, json=answer("Hi!")))
    assert requests == []


@pytest.mark.parametrize(
    ("status", "response", "message"),
    [
        (401, {"json": {"error": {"code": 401, "message": "Bad key"}}}, "Bad key"),
        (200, {"json": {"error": {"code": 502, "message": "Model down"}}}, "Model down"),
        (200, {"json": {"choices": [{"error": {"message": "Cut off"}}]}}, "Cut off"),
        (200, {"json": answer(None)}, "empty reply"),
        (502, {"text": "<html>"}, "unreadable"),
    ],
)
def test_failures_are_errors_not_replies(status, response, message):
    with pytest.raises(BotError, match=message):
        get_reply(HELLO, fake_client(status, **response))


def test_connection_failure_is_a_bot_error():
    def fail(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(BotError, match="offline"):
        get_reply(HELLO, httpx.Client(transport=httpx.MockTransport(fail)))
