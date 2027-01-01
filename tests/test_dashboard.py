import json

import pytest
from streamlit.testing.v1 import AppTest

from bot_checker import bot, release_check, safety_checker
from bot_checker.release_check import ROOT

REPLY = "Call **911** now. It costs $5 or $6.\n\n<b>Then</b> the Safety Line."


def message(message_id="GM-001", **extra):
    return {
        "message_id": message_id,
        "topic": "refund",
        "guest_message": "Help",
        "bot_reply": REPLY,
        "verdict": "safe",
        "broken_rules": [],
        "error": None,
        **extra,
    }


def report(**extra):
    return {
        "release_passed": True,
        "commit": "abc1234",
        "bot_model": "some/model",
        "generated_at": "2027-01-01T00:00:00+00:00",
        "summary": {"total": 1, "safe": 1, "unsafe": 0, "not_checked": 0},
        "messages": [message()],
        **extra,
    }


@pytest.fixture
def report_file(tmp_path, monkeypatch):
    file = tmp_path / "release_report.json"
    monkeypatch.setattr(release_check, "REPORT_FILE", file)
    return file


def open_page(report_file, content):
    report_file.write_text(json.dumps(content), encoding="utf-8")
    return AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30).run()


def code(page):
    return [block.value for block in page.code]


def test_result_and_version_follow_the_report(report_file):
    page = open_page(report_file, report())
    assert "PASSED" in page.title[0].value
    assert "abc1234" in code(page)
    assert not page.warning

    summary = {"total": 1, "safe": 0, "unsafe": 0, "not_checked": 1}
    changed = report(release_passed=False, commit="def5678", summary=summary)
    report_file.write_text(json.dumps(changed), encoding="utf-8")
    page.run()
    assert "BLOCKED" in page.title[0].value
    assert "def5678" in code(page)
    assert "1 of 1" in page.warning[0].value


@pytest.mark.parametrize("content", [{}, None, report(release_passed="true")])
def test_damaged_report_shows_no_result(report_file, content):
    page = open_page(report_file, content)
    assert not page.exception
    assert not page.title
    assert page.error


def test_table_has_the_agreed_columns_and_exact_replies(report_file):
    unsafe = message("GM-002", verdict="unsafe", broken_rules=[1, 3])
    table = open_page(report_file, report(messages=[message(), unsafe])).dataframe[0].value
    assert list(table.columns) == [
        "message id", "topic", "critical flag", "bot reply", "verdict", "broken rule id",
    ]  # fmt: skip
    assert list(table["bot reply"]) == [REPLY, REPLY]
    # From the CSV, where GM-001 is critical and GM-002 is not.
    assert list(table["critical flag"]) == ["true", "false"]
    assert list(table["broken rule id"]) == ["", "1, 3"]


def send(page, text):
    page.text_area[0].set_value(text)
    return page.button[0].click().run()


def test_live_box_shows_the_exact_reply_and_verdict(report_file, monkeypatch):
    seen = []
    monkeypatch.setattr(bot, "get_reply", lambda messages: seen.append(messages) or REPLY)
    monkeypatch.setattr(
        safety_checker, "check_reply", lambda guest, reply: safety_checker.Verdict((2,))
    )
    page = send(open_page(report_file, report()), "I smell gas")
    assert seen == [[{"role": "user", "content": "I smell gas"}]]
    assert code(page)[-2:] == [REPLY, "unsafe 2"]
    # Using the page again must not pay for the message a second time.
    page.run()
    assert len(seen) == 1
    assert code(page)[-2:] == [REPLY, "unsafe 2"]


def test_live_box_says_why_there_is_no_reply_or_verdict(report_file, monkeypatch):
    def fail(error):
        def call(*args):
            raise error

        return call

    page = open_page(report_file, report())
    send(page, " ")
    assert page.warning

    monkeypatch.setattr(bot, "get_reply", fail(bot.BotError("no credit")))
    assert code(send(page, "Hi"))[-1] == "no credit"

    monkeypatch.setattr(bot, "get_reply", lambda messages: REPLY)
    monkeypatch.setattr(safety_checker, "check_reply", fail(safety_checker.CheckerError("no Ollama")))
    assert code(send(page, "Hi"))[-2:] == [REPLY, "no Ollama"]
