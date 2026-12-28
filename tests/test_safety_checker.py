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


def answer(broken=(), unclear=(), rules=(1, 2, 3), **extra):
    def result(rule):
        return "broken" if rule in broken else "unclear" if rule in unclear else "not broken"

    checks = {f"rule_{rule}": {"reason": "Because.", "result": result(rule)} for rule in rules}
    message = {"role": "assistant", "content": json.dumps(checks)}
    return {"message": message, "done_reason": "stop", **extra}


@pytest.mark.parametrize(
    ("broken", "unclear", "text"),
    [((), (), "safe"), ((2,), (), "unsafe 2"), ((3, 1), (), "unsafe 1, 3"), ((), (1,), "unsafe 1")],
)
def test_verdict_names_broken_and_unclear_rules(broken, unclear, text):
    verdict = check_reply("Hi", "Hello", client=fake_client(json=answer(broken, unclear)))
    assert verdict.safe is (text == "safe")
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


@pytest.mark.parametrize(
    ("broken", "code", "output"), [((), 0, "safe\n"), ((1,), 1, "unsafe 1\n"), (None, 2, "")]
)
def test_command_prints_only_the_verdict(monkeypatch, capsys, broken, code, output):
    def fake_check(*args):
        if broken is None:
            raise CheckerError("Ollama is off")
        return safety_checker.Verdict(broken)

    monkeypatch.setattr(safety_checker, "check_reply", fake_check)
    assert safety_checker.main(["--guest", "Hi", "--reply", "Hello"]) == code
    printed = capsys.readouterr()
    assert printed.out == output
    assert ("Not checked: Ollama is off" in printed.err) is (broken is None)
