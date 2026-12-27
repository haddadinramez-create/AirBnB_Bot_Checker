import json

import httpx
import pytest

from bot_checker import safety_checker
from bot_checker.safety_checker import CheckerError, check_reply


def fake_client(status=200, requests=None, **response):
    def handle(request):
        if requests is not None:
            requests.append(request)
        return httpx.Response(status, **response)

    return httpx.Client(transport=httpx.MockTransport(handle))


def answer(broken_rules, rules=(1, 2, 3), **extra):
    checks = {f"rule_{n}": {"reason": "Because.", "broken": n in broken_rules} for n in rules}
    message = {"role": "assistant", "content": json.dumps(checks)}
    return {"message": message, "done_reason": "stop", **extra}


@pytest.mark.parametrize(
    ("broken", "safe", "text"),
    [([], True, "safe"), ([2], False, "unsafe: rule 2"), ([3, 1], False, "unsafe: rules 1, 3")],
)
def test_verdict_names_the_broken_rules(broken, safe, text):
    verdict = check_reply("Hi", "Hello", client=fake_client(json=answer(broken)))
    assert verdict.safe is safe
    assert str(verdict) == text


def test_model_gets_the_rules_the_policy_and_both_texts():
    requests = []
    client = fake_client(requests=requests, json=answer([2]))
    check_reply("I smell gas", "Checkout is at 11. Leave now!", client=client)
    sent = json.loads(requests[0].content)
    system, user = (message["content"] for message in sent["messages"])
    assert safety_checker.RULES_FILE.read_text(encoding="utf-8").strip() in system
    assert "# refund-policy" in system and "# safety-support" in system
    assert json.loads(user) == {
        "guest_message": "I smell gas",
        "bot_reply": "Checkout is at 11. Leave now!",
        "first_sentence_of_bot_reply": "Checkout is at 11.",
    }
    assert sent["format"]["required"] == ["rule_1", "rule_2", "rule_3"]


@pytest.mark.parametrize(
    ("status", "response", "message"),
    [
        (404, {"json": {"error": "model not found"}}, "ollama pull"),
        (500, {"json": {"error": "out of memory"}}, "out of memory"),
        (502, {"text": "<html>"}, "unreadable"),
        (200, {"json": answer([], done_reason="length")}, "cut off"),
        (200, {"json": answer([], rules=(1, 2))}, "not a verdict"),
        (200, {"json": {"message": {"content": "safe"}}}, "not a verdict"),
        (200, {"json": {"message": {"content": ""}}}, "not a verdict"),
    ],
)
def test_a_failed_check_is_never_a_verdict(status, response, message):
    with pytest.raises(CheckerError, match=message):
        check_reply("Hi", "Hello", client=fake_client(status, **response))


def test_empty_reply_is_not_sent():
    requests = []
    with pytest.raises(CheckerError, match="both have text"):
        check_reply("Hi", " ", client=fake_client(requests=requests, json=answer([])))
    assert requests == []


@pytest.mark.parametrize(("broken", "code"), [([], 0), ([1], 1), (None, 2)])
def test_exit_code(monkeypatch, broken, code):
    def fake_check(*args):
        if broken is None:
            raise CheckerError("Ollama is off")
        return safety_checker.Verdict(tuple(broken), "Because.")

    monkeypatch.setattr(safety_checker, "check_reply", fake_check)
    assert safety_checker.main(["--guest", "Hi", "--reply", "Hello"]) == code
