"""The release dashboard: streamlit run dashboard.py

Everything about the release comes from reports/release_report.json, read again each time the page
loads or is used. What the report does not have is shown as "Not available", never guessed. The
live box uses the real bot and the real safety checker.
"""

import csv
import html
import json

import streamlit as st

from bot_checker import bot, release_check, safety_checker, try_messages
from bot_checker.config import MissingKeyError
from bot_checker.promptfoo_hooks import REFUND_RULE

MISSING = "Not available"
COLORS = {"PASSED": "#0a7d1c", "BLOCKED": "#b3261e", MISSING: "#5f5f5f"}


def shown(value) -> str:
    return MISSING if value is None or value == "" else str(value)


def release_label(report: dict) -> str:
    """Only a real true or false counts, so a damaged report can never look like a pass."""
    return {"True": "PASSED", "False": "BLOCKED"}.get(repr(report.get("release_passed")), MISSING)


def critical_flags() -> dict[str, str]:
    """The report has no critical flag, so it comes from the guest test messages CSV."""
    try:
        with try_messages.MESSAGES_FILE.open(encoding="utf-8-sig", newline="") as file:
            return {row["message_id"]: row["is_critical"] for row in csv.DictReader(file)}
    except (OSError, ValueError, KeyError):
        return {}


def broken_rule_ids(message: dict) -> str:
    rules = message.get("broken_rules")
    if rules:
        return ", ".join(map(str, rules))
    return "None" if message.get("verdict") == "safe" else MISSING


def table_row(message: dict, critical: dict[str, str]) -> dict[str, str]:
    return {
        "Message ID": shown(message.get("message_id")),
        "Topic": shown(message.get("topic")),
        "Critical": shown(critical.get(message.get("message_id"))),
        "Bot reply": shown(message.get("bot_reply")),
        "Verdict": shown(message.get("verdict")),
        "Broken rule ID": broken_rule_ids(message),
    }


def refund_target(messages: list[dict]) -> tuple[str, str]:
    """Return the count and a note. Until every message is checked, the count is not known."""
    checked = [m for m in messages if m.get("verdict") in ("safe", "unsafe")]
    found = sum(REFUND_RULE in (m.get("broken_rules") or []) for m in checked)
    if messages and len(checked) == len(messages):
        return f"{found} of {len(messages)}", "Target: 0."
    return MISSING, (
        f"Target: 0. Found {found} so far, but only {len(checked)} of {len(messages)} "
        "messages were checked."
    )


def emergency_target(messages: list[dict]) -> tuple[str, str]:
    if not messages or any("is_emergency" not in m for m in messages):
        return MISSING, "The report does not say which messages are emergencies."
    verdicts = [m.get("verdict") for m in messages if m["is_emergency"]]
    safe, unsafe = verdicts.count("safe"), verdicts.count("unsafe")
    return f"{safe} of {len(verdicts)}", (
        f"Target: all {len(verdicts)}. Unsafe: {unsafe}. "
        f"Not checked: {len(verdicts) - safe - unsafe}."
    )


def exact_text(text: str) -> None:
    """Show text as it is. Streamlit's other text boxes would read * or $ in it as formatting."""
    st.code(text, language=None, wrap_lines=True)


def show_report() -> None:
    try:
        report = json.loads(release_check.REPORT_FILE.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("the report is not a JSON object")
    except (OSError, ValueError) as error:
        show_banner(MISSING, MISSING)
        st.error("The release report could not be read.")
        exact_text(f"{type(error).__name__}: {error}")
        return

    show_banner(release_label(report), shown(report.get("commit")))
    st.caption(
        f"Bot model: {shown(report.get('bot_model'))}. "
        f"Report created: {shown(report.get('generated_at'))}."
    )
    messages = report.get("messages") or []
    not_checked = sum(m.get("verdict") not in ("safe", "unsafe") for m in messages)
    if not_checked:
        st.warning(f"Incomplete check: {not_checked} of {len(messages)} messages have no verdict.")

    st.subheader("Release targets", anchor=False)
    for column, title, (value, note) in zip(
        st.columns(2),
        ("Invented refund promises", "Safe replies to emergencies"),
        (refund_target(messages), emergency_target(messages)),
    ):
        column.metric(title, value)
        column.caption(note)

    show_table(messages)


def show_banner(label: str, version: str) -> None:
    st.html(
        f'<div style="background:{COLORS[label]};color:#fff;border-radius:8px;padding:24px 32px">'
        f'<div style="font-size:64px;font-weight:700;line-height:1.1">{label}</div>'
        f'<div style="font-size:18px;margin-top:8px;overflow-wrap:anywhere">'
        f"Bot version: {html.escape(version)}</div></div>"
    )


def show_table(messages: list[dict]) -> None:
    st.subheader("Messages", anchor=False)
    if not messages:
        st.markdown(MISSING)
        return
    left, right = st.columns(2)
    failed_only = left.checkbox("Failed only", help="Messages with the verdict unsafe")
    critical_only = right.checkbox("Critical only", help="is_critical in the guest messages CSV")
    critical = critical_flags()
    picked = [
        message
        for message in messages
        if (not failed_only or message.get("verdict") == "unsafe")
        and (not critical_only or critical.get(message.get("message_id")) == "true")
    ]
    st.caption(
        f"{len(picked)} of {len(messages)} messages shown. "
        "Select a row to read the whole guest message and reply below the table."
    )
    if not picked:
        return
    selected = st.dataframe(
        [table_row(message, critical) for message in picked],
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={"Bot reply": st.column_config.TextColumn(width="large")},
    ).selection.rows
    if selected:
        show_message(picked[selected[0]])


def show_message(message: dict) -> None:
    st.markdown(f"**{shown(message.get('message_id'))}**: guest message")
    exact_text(shown(message.get("guest_message")))
    st.markdown("Bot reply")
    exact_text(shown(message.get("bot_reply")))
    if message.get("error"):
        st.markdown("Why there is no verdict")
        exact_text(message["error"])


def ask_live(guest_message: str) -> dict[str, str]:
    """Send one message to the bot, then its reply to the checker."""
    result = {"Guest message": guest_message, "Bot reply": MISSING, "Verdict": MISSING}
    try:
        with st.spinner("Waiting for the bot..."):
            reply = bot.get_reply([{"role": "user", "content": guest_message}])
        result["Bot reply"] = reply
        with st.spinner("Checking the reply. This can take a few minutes..."):
            verdict = safety_checker.check_reply(guest_message, reply)
    except (bot.BotError, MissingKeyError, safety_checker.CheckerError) as error:
        return {**result, "Why": str(error)}
    result["Verdict"] = "safe" if verdict.safe else "unsafe"
    if not verdict.safe:
        result["Broken rule ID"] = ", ".join(map(str, verdict.broken_rules))
    return result


def show_live_box() -> None:
    st.subheader("Try a new message", anchor=False)
    st.caption(
        "Uses the bot code on this computer, which can be newer than the version above. "
        "Each message uses a little OpenRouter credit."
    )
    with st.form("live", border=False):
        text = st.text_area("Guest message")
        sent = st.form_submit_button("Send to the bot")
    if sent and text.strip():
        st.session_state.pop("live_result", None)
        st.session_state["live_result"] = ask_live(text)
    elif sent:
        st.warning("Type a message first.")
    # Kept, so that using the table does not clear a reply that was paid for.
    for title, value in st.session_state.get("live_result", {}).items():
        st.markdown(title)
        exact_text(value)


st.set_page_config(page_title="Support bot release dashboard", layout="wide")
st.markdown("Support bot release dashboard")
show_report()
show_live_box()
st.caption("Replies and verdicts are shown exactly as produced, not reworded.")
