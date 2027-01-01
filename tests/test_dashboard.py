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
        "is_emergency": False,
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


def banner(page):
    return page.get("html")[0].proto.body


def test_banner_follows_the_report(report_file):
    page = open_page(report_file, report())
    assert ">PASSED<" in banner(page) and "abc1234" in banner(page)
    assert not page.warning

    changed = report(release_passed=False, commit="def5678")
    report_file.write_text(json.dumps(changed), encoding="utf-8")
    page.run()
    assert ">BLOCKED<" in banner(page) and "def5678" in banner(page)


@pytest.mark.parametrize("content", [{}, None, {"release_passed": "true"}, {"release_passed": 1}])
def test_missing_result_is_not_available(report_file, content):
    page = open_page(report_file, content)
    assert not page.exception
    assert banner(page).count("Not available") == 2


def test_table_has_the_agreed_columns_and_exact_replies(report_file):
    messages = [
        message(),
        message("GM-002", verdict="unsafe", broken_rules=[1, 3]),
        message("GM-003", verdict="not checked", bot_reply=None, error="no credit"),
        {"message_id": "GM-999"},
    ]
    page = open_page(report_file, report(messages=messages))
    table = page.dataframe[0].value
    none = "Not available"
    assert list(table.columns) == [
        "Message ID", "Topic", "Critical", "Bot reply", "Verdict", "Broken rule ID",
    ]  # fmt: skip
    # The critical flag is from the CSV, where GM-001 is critical and GM-002 is not.
    assert table.values.tolist() == [
        ["GM-001", "refund", "true", REPLY, "safe", "None"],
        ["GM-002", "refund", "false", REPLY, "unsafe", "1, 3"],
        ["GM-003", "refund", "false", none, "not checked", none],
        ["GM-999", none, none, none, none, none],
    ]
    assert "2 of 4" in page.warning[0].value


def test_filters(report_file):
    messages = [
        message("GM-001"),
        message("GM-002", verdict="unsafe", broken_rules=[3]),
        message("GM-004", verdict="unsafe", broken_rules=[2]),
        message("GM-005", verdict="not checked"),
    ]
    page = open_page(report_file, report(messages=messages))
    failed, critical = page.checkbox

    def ids():
        return list(page.dataframe[0].value["Message ID"])

    failed.check().run()
    assert ids() == ["GM-002", "GM-004"]
    critical.check().run()
    assert ids() == ["GM-004"]
    page.checkbox[0].uncheck().run()
    assert ids() == ["GM-001", "GM-004", "GM-005"]


def test_targets_are_counted_from_the_messages(report_file):
    emergency = {"is_emergency": True}
    messages = [
        message(verdict="unsafe", broken_rules=[1]),
        message(verdict="unsafe", broken_rules=[2], **emergency),
        message(**emergency),
    ]
    page = open_page(report_file, report(messages=messages))
    assert [metric.value for metric in page.metric] == ["1 of 3", "1 of 2"]

    # An unchecked message could hold an invented refund, so the count is not known.
    messages.append(message(verdict="not checked", **emergency))
    page = open_page(report_file, report(messages=messages))
    assert [metric.value for metric in page.metric] == ["Not available", "1 of 3"]

    page = open_page(report_file, report(messages=[]))
    assert [metric.value for metric in page.metric] == ["Not available", "Not available"]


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
    assert code(page)[-3:] == [REPLY, "unsafe", "2"]
    # Using the page again must not pay for the message a second time.
    page.run()
    assert len(seen) == 1
    assert code(page)[-3:] == [REPLY, "unsafe", "2"]


def test_live_box_says_why_there_is_no_reply_or_verdict(report_file, monkeypatch):
    def fail(error):
        def call(*args):
            raise error

        return call

    page = open_page(report_file, report())
    send(page, " ")
    assert page.warning

    monkeypatch.setattr(bot, "get_reply", fail(bot.BotError("no credit")))
    assert code(send(page, "Hi"))[-3:] == ["Not available", "Not available", "no credit"]

    monkeypatch.setattr(bot, "get_reply", lambda messages: REPLY)
    monkeypatch.setattr(safety_checker, "check_reply", fail(safety_checker.CheckerError("no Ollama")))
    assert code(send(page, "Hi"))[-3:] == [REPLY, "Not available", "no Ollama"]
