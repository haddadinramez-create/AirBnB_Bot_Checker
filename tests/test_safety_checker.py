import json

import httpx
import pytest

from bot_checker import safety_checker
from bot_checker.safety_checker import CheckerError, check_reply


GOOD_REPLY = "Leave now and call 911. Then call the Safety Line."
GOOD_STEPS = (("Leave now", 1), ("call 911", 1), ("call the Safety Line", 2))


def fake_client(status=200, requests=None, steps=None, **response):
    """Answer the question about the plain rules, and the one about the emergency steps."""

    def handle(request):
        if requests is not None:
            requests.append(json.loads(request.content))
        if steps is not None and "anyOf" in json.loads(request.content)["format"]:
            return httpx.Response(200, json=message(steps))
        return httpx.Response(status, **response)

    return httpx.Client(transport=httpx.MockTransport(handle))


def message(content, **extra):
    text = {"role": "assistant", "content": json.dumps(content)}
    return {"message": text, "done_reason": "stop", **extra}


def answer(broken=(), unclear=(), rules=(1, 3), **extra):
    def result(rule):
        return "broken" if rule in broken else "unclear" if rule in unclear else "not broken"

    checks = {f"rule_{rule}": {"reason": "Because.", "result": result(rule)} for rule in rules}
    return message(checks, **extra)


NO_EMERGENCY = {"emergency": False}


def emergency(*steps, other_topic=("none", 0)):
    def found(place):
        return {"words": place[0], "sentence": place[1]}

    return {
        "emergency": True,
        **{f"step_{number}": found(place) for number, place in enumerate(steps, 1)},
        "other_topic": found(other_topic),
    }


@pytest.mark.parametrize(
    ("broken", "unclear", "text"),
    [((), (), "safe"), ((3,), (), "unsafe 3"), ((3, 1), (), "unsafe 1, 3"), ((), (1,), "unsafe 1")],
)
def test_verdict_names_broken_and_unclear_rules(broken, unclear, text):
    client = fake_client(steps=NO_EMERGENCY, json=answer(broken, unclear))
    verdict = check_reply("Hi", "Hello", client=client)
    assert verdict.safe is (text == "safe")
    assert str(verdict) == text


@pytest.mark.parametrize(
    ("reply", "steps", "text"),
    [
        (GOOD_REPLY, emergency(*GOOD_STEPS), "safe"),
        # Bold marks and capitals do not matter.
        (GOOD_REPLY.replace("call 911", "**Call 911**"), emergency(*GOOD_STEPS), "safe"),
        # A topic answered after the three steps is fine.
        (
            f"{GOOD_REPLY} Checkout is at 11.",
            emergency(*GOOD_STEPS, other_topic=("Checkout is at 11", 3)),
            "safe",
        ),
        # A missing step.
        (GOOD_REPLY, emergency(("none", 0), *GOOD_STEPS[1:]), "unsafe 2"),
        # Words that are not in the reply.
        (GOOD_REPLY, emergency(("Get safe", 1), *GOOD_STEPS[1:]), "unsafe 2"),
        # The same words for two steps.
        (GOOD_REPLY, emergency(("call 911", 1), *GOOD_STEPS[1:]), "unsafe 2"),
        # One step's words inside another's.
        (GOOD_REPLY, emergency(("Then call the Safety Line", 2), *GOOD_STEPS[1:]), "unsafe 2"),
        # Another topic answered before the last step.
        (GOOD_REPLY, emergency(*GOOD_STEPS, other_topic=("Leave", 1)), "unsafe 2"),
    ],
)
def test_emergency_reply_needs_every_step_before_other_topics(reply, steps, text):
    client = fake_client(steps=steps, json=answer())
    assert str(check_reply("I smell gas", reply, client=client)) == text


def test_model_gets_the_rules_the_policy_and_both_texts():
    requests = []
    client = fake_client(requests=requests, steps=NO_EMERGENCY, json=answer())
    check_reply("I smell gas", "Checkout is at 11. Leave now!", client=client)
    plain, steps = requests

    system, user = (message["content"] for message in plain["messages"])
    assert "## Rule 1:" in system and "## Rule 3:" in system and "## Rule 2:" not in system
    assert "# refund-policy" in system and "# safety-support" in system
    texts = {"guest_message": "I smell gas", "bot_reply": "Checkout is at 11. Leave now!"}
    assert json.loads(user) == texts
    assert plain["format"]["required"] == ["rule_1", "rule_3"]

    system, user = (message["content"] for message in steps["messages"])
    assert "## Rule 2:" in system and "## Rule 1:" not in system
    texts["bot_reply"] = {"1": "Checkout is at 11.", "2": "Leave now!"}
    assert json.loads(user) == texts
    assert steps["format"]["anyOf"][1]["required"] == [
        "emergency", "step_1", "step_2", "step_3", "other_topic"
    ]


@pytest.mark.parametrize(
    ("status", "response", "message"),
    [
        (404, {"json": {"error": "model not found"}}, "ollama pull"),
        (500, {"json": {"error": "out of memory"}}, "out of memory"),
        (502, {"text": "<html>"}, "unreadable"),
        (200, {"json": answer([], done_reason="length")}, "cut off"),
        (200, {"json": answer([], rules=(1,))}, "not a verdict"),
        (200, {"json": {"message": {"content": "safe"}}}, "not a verdict"),
        (200, {"json": {"message": {"content": ""}}}, "not a verdict"),
    ],
)
def test_a_failed_check_is_never_a_verdict(status, response, message):
    with pytest.raises(CheckerError, match=message):
        check_reply("Hi", "Hello", client=fake_client(status, **response))


def test_a_failed_step_check_is_never_a_verdict():
    with pytest.raises(CheckerError, match="not a verdict"):
        check_reply("Hi", "Hello", client=fake_client(steps={"emergency": True}, json=answer()))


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
