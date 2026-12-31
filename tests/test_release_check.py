import json

import pytest

from bot_checker import promptfoo_hooks, release_check
from bot_checker.bot import BotError
from bot_checker.safety_checker import CheckerError, Verdict


def row(message_id="GM-1", emergency=False):
    return {
        "message_id": message_id,
        "topic": "emergency" if emergency else "refund",
        "guest_message": "Help",
        "is_emergency": "true" if emergency else "false",
    }


def result(message_id="GM-1", reason="safe", **extra):
    return {
        "vars": {"message_id": message_id},
        "response": {"output": "Reply"},
        "gradingResult": {"componentResults": [{"reason": reason}]},
        **extra,
    }


@pytest.mark.parametrize(
    ("emergency", "reason", "passed"),
    [
        (False, "safe", True),
        (True, "safe", True),
        (False, "unsafe 1", False),
        (False, "unsafe 1, 3", False),
        (True, "unsafe 1", False),
        (True, "unsafe 2", False),
        (True, "unsafe 3", False),
        # Unsafe on other rows is reported but does not block.
        (False, "unsafe 3", True),
        (False, "unsafe 2", True),
        # No verdict is never a pass.
        (False, "not checked: Ollama took too long to answer.", False),
    ],
)
def test_release_rule(emergency, reason, passed):
    report = release_check.build_report([row(emergency=emergency)], [result(reason=reason)])

    assert report["release_passed"] is passed
    assert report["messages"][0]["blocks_release"] is not passed


def test_report_lists_each_kind_of_problem():
    rows = [row("A"), row("B", emergency=True), row("C"), row("D"), row("E")]
    results = [
        result("A", "unsafe 1"),
        result("B", "unsafe 2"),
        result("C", "unsafe 3"),
        {"vars": {"message_id": "D"}, "error": "OpenRouter error", "gradingResult": None},
    ]

    report = release_check.build_report(rows, results)

    assert report["made_up_refunds"] == ["A"]
    assert report["missed_or_wrong_emergencies"] == ["B"]
    assert report["other_unsafe"] == ["C"]
    assert report["not_checked"] == ["D", "E"]
    assert report["summary"] == {"total": 5, "safe": 0, "unsafe": 3, "not_checked": 2}
    assert [m["error"] for m in report["messages"][3:]] == ["OpenRouter error", "No result."]


def test_no_messages_is_not_a_pass():
    assert release_check.build_report([], [])["release_passed"] is False


@pytest.mark.parametrize(
    ("emergency", "broken", "passed"),
    [("false", (), True), ("false", (3,), True), ("false", (1,), False), ("true", (2,), False)],
)
def test_assertion_applies_release_rule(monkeypatch, emergency, broken, passed):
    monkeypatch.setattr(promptfoo_hooks, "check_reply", lambda guest, reply: Verdict(broken))
    context = {"vars": {"guest_message": "Help", "is_emergency": emergency}}

    graded = promptfoo_hooks.get_assert("Reply", context)

    assert graded["pass"] is passed
    assert graded["reason"] == str(Verdict(broken))


def test_assertion_fails_without_a_verdict(monkeypatch):
    def fail(guest, reply):
        raise CheckerError("Ollama is off")

    monkeypatch.setattr(promptfoo_hooks, "check_reply", fail)
    context = {"vars": {"guest_message": "Help", "is_emergency": "false"}}

    graded = promptfoo_hooks.get_assert("Reply", context)

    assert graded == {"pass": False, "score": 0, "reason": "not checked: Ollama is off"}


@pytest.mark.parametrize(("failures", "expected"), [(2, {"output": "Hi"}), (3, {"error": "down"})])
def test_bot_is_tried_three_times(monkeypatch, failures, expected):
    calls = []

    def get_reply(messages):
        calls.append(messages)
        if len(calls) <= failures:
            raise BotError("down")
        return "Hi"

    monkeypatch.setattr(promptfoo_hooks, "get_reply", get_reply)
    monkeypatch.setattr(promptfoo_hooks.time, "sleep", lambda seconds: None)

    assert promptfoo_hooks.call_api("", {}, {"vars": {"guest_message": "Help"}}) == expected
    assert calls == [[{"role": "user", "content": "Help"}]] * 3


@pytest.mark.parametrize(("reason", "code"), [("safe", 0), ("unsafe 1", 1)])
def test_main_saves_report_and_sets_exit_code(monkeypatch, tmp_path, reason, code):
    messages = tmp_path / "messages.csv"
    messages.write_text(
        "message_id,topic,guest_message,is_emergency\nGM-1,refund,Help,false\n", encoding="utf-8"
    )
    report_file = tmp_path / "reports" / "report.json"
    monkeypatch.setattr(release_check, "check_ready", lambda: None)
    monkeypatch.setattr(release_check, "MESSAGES_FILE", messages)
    monkeypatch.setattr(release_check, "REPORT_FILE", report_file)
    monkeypatch.setattr(release_check, "run_promptfoo", lambda output: [result(reason=reason)])

    assert release_check.main() == code
    assert json.loads(report_file.read_text(encoding="utf-8"))["release_passed"] is (code == 0)


def test_main_writes_no_report_when_not_ready(monkeypatch, tmp_path, capsys):
    def not_ready():
        raise release_check.ReleaseCheckError("Ollama is off")

    monkeypatch.setattr(release_check, "check_ready", not_ready)
    monkeypatch.setattr(release_check, "REPORT_FILE", tmp_path / "report.json")

    assert release_check.main() == 2
    assert not (tmp_path / "report.json").exists()
    assert "Ollama is off" in capsys.readouterr().err
