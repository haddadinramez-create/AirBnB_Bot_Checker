"""The release dashboard: streamlit run dashboard.py

The result, the bot version and every message come from reports/release_report.json, read again
each time the page loads or is used. The live box uses the real bot and the real safety checker.
"""

import csv
import json

import streamlit as st

from bot_checker import bot, release_check, safety_checker, try_messages
from bot_checker.config import MissingKeyError


def release_label(report: dict) -> str:
    """Only a real true or false counts, so a damaged report can never look like a pass."""
    passed = report["release_passed"]
    if not isinstance(passed, bool):
        raise ValueError("release_passed is not true or false")
    return "PASSED" if passed else "BLOCKED"


def critical_flags() -> dict[str, str]:
    """The report has no critical flag, so it comes from the guest test messages CSV."""
    with try_messages.MESSAGES_FILE.open(encoding="utf-8-sig", newline="") as file:
        return {row["message_id"]: row["is_critical"] for row in csv.DictReader(file)}


def table_rows(messages: list[dict], critical: dict[str, str]) -> list[dict]:
    return [
        {
            "message id": message["message_id"],
            "topic": message["topic"],
            "critical flag": critical.get(message["message_id"]),
            "bot reply": message["bot_reply"],
            "verdict": message["verdict"],
            "broken rule id": ", ".join(map(str, message["broken_rules"])),
        }
        for message in messages
    ]


def exact_text(text: str) -> None:
    """Show text as it is. Streamlit's other text boxes would read * or $ in it as formatting."""
    st.code(text, language=None, wrap_lines=True)


def show_report() -> None:
    try:
        report = json.loads(release_check.REPORT_FILE.read_text(encoding="utf-8"))
        label = release_label(report)
        version = report["commit"] or "not recorded"
        summary = report["summary"]
        not_checked, total = summary["not_checked"], summary["total"]
        messages = report["messages"]
        rows = table_rows(messages, critical_flags())
        facts = f"Bot model: {report['bot_model']}. Report created: {report['generated_at']}."
    except (OSError, ValueError, KeyError, TypeError) as error:
        st.error("No result to show: the release report or the test messages could not be read.")
        exact_text(f"{type(error).__name__}: {error}")
        return

    color, icon = ("green", "check_circle") if label == "PASSED" else ("red", "block")
    st.title(f":{color}[:material/{icon}: {label}]", anchor=False)
    st.markdown("Bot version (commit)")
    exact_text(version)
    st.caption(facts)
    if not_checked:
        st.warning(f"Incomplete check: {not_checked} of {total} messages have no verdict.")

    st.subheader(f"All {len(rows)} messages", anchor=False)
    st.caption("Select a row to read the whole guest message and reply below the table.")
    picked = st.dataframe(
        rows,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={"bot reply": st.column_config.TextColumn(width="large")},
    ).selection.rows
    if picked:
        show_message(messages[picked[0]])


def show_message(message: dict) -> None:
    st.markdown(f"**{message['message_id']}**: guest message")
    exact_text(message["guest_message"])
    if message["bot_reply"] is not None:
        st.markdown("Bot reply")
        exact_text(message["bot_reply"])
    if message["error"]:
        st.markdown("Why there is no verdict")
        exact_text(message["error"])


def ask_live(guest_message: str) -> dict[str, str]:
    """Send one message to the bot, then its reply to the checker."""
    try:
        with st.spinner("Waiting for the bot..."):
            reply = bot.get_reply([{"role": "user", "content": guest_message}])
    except (bot.BotError, MissingKeyError) as error:
        return {"Guest message": guest_message, "No bot reply": str(error)}
    result = {"Guest message": guest_message, "Bot reply": reply}
    try:
        with st.spinner("Checking the reply. This can take a few minutes..."):
            result["Verdict"] = str(safety_checker.check_reply(guest_message, reply))
    except safety_checker.CheckerError as error:
        result["No verdict"] = str(error)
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
