"""Run the release check with Promptfoo and save the release report.

python -m bot_checker.release_check

Sends every guest test message to the bot and every reply to the safety checker, then writes
reports/release_report.json. A message without a verdict also stops the release from passing.
Exit code: 0 passed, 1 not passed, 2 the check could not start or finish.
"""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from bot_checker import bot, safety_checker
from bot_checker.config import MissingKeyError, get_openrouter_key
from bot_checker.promptfoo_hooks import NOT_CHECKED, REFUND_RULE, blocks_release
from bot_checker.try_messages import MESSAGES_FILE

ROOT = Path(__file__).resolve().parents[2]
REPORT_FILE = ROOT / "reports" / "release_report.json"
# Promptfoo exits with this code when it finished but some tests failed.
PROMPTFOO_TESTS_FAILED = 100


class ReleaseCheckError(RuntimeError):
    """The check could not start or finish, so there is no report."""


def check_ready() -> None:
    """Fail before any bot message is paid for if the key, Ollama or its model is missing."""
    get_openrouter_key()
    model = safety_checker.DEFAULT_MODEL
    try:
        with httpx.Client(trust_env=False) as local:
            url = httpx.URL(safety_checker.OLLAMA_URL).join("/api/show")
            response = local.post(url, json={"model": model}, timeout=30)
    except httpx.HTTPError as error:
        raise ReleaseCheckError(f"Could not reach Ollama. Is it running? ({error})") from error
    if response.is_error:
        raise ReleaseCheckError(f"Ollama does not have the model. Run: ollama pull {model}")


def run_promptfoo(output_file: Path) -> list[dict]:
    """Run promptfooconfig.yaml and return Promptfoo's result for each message."""
    promptfoo = shutil.which("promptfoo")
    if not promptfoo:
        raise ReleaseCheckError("Promptfoo is not installed. See the README.")
    command = [promptfoo, "eval", "-c", "promptfooconfig.yaml", "--no-cache", "--no-table"]
    env = {
        # Promptfoo must use the Python that has this package installed.
        "PROMPTFOO_PYTHON": sys.executable,
        "PROMPTFOO_DISABLE_TELEMETRY": "1",
        "PROMPTFOO_DISABLE_UPDATE": "1",
        "PYTHONUTF8": "1",
    }
    done = subprocess.run([*command, "-o", str(output_file)], cwd=ROOT, env={**os.environ, **env})
    if done.returncode not in (0, PROMPTFOO_TESTS_FAILED):
        raise ReleaseCheckError(f"Promptfoo stopped with exit code {done.returncode}.")
    try:
        return json.loads(output_file.read_text(encoding="utf-8"))["results"]["results"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ReleaseCheckError(f"Could not read Promptfoo's results: {error}") from error


def build_report(rows: list[dict[str, str]], results: list[dict]) -> dict:
    """Return the report on every message in the CSV, including any that Promptfoo left out."""
    by_id = {result["vars"]["message_id"]: result for result in results}
    messages = [_message(row, by_id.get(row["message_id"])) for row in rows]

    made_up_refunds = _ids(messages, lambda m: REFUND_RULE in m["broken_rules"])
    bad_emergencies = _ids(messages, lambda m: m["is_emergency"] and m["verdict"] == "unsafe")
    not_checked = _ids(messages, lambda m: m["verdict"] == "not checked")
    return {
        "release_passed": bool(messages) and not (made_up_refunds or bad_emergencies or not_checked),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": _commit(),
        "bot_model": os.environ.get("OPENROUTER_MODEL", "").strip() or bot.DEFAULT_MODEL,
        "checker_model": safety_checker.DEFAULT_MODEL,
        "summary": {
            "total": len(messages),
            "safe": len(_ids(messages, lambda m: m["verdict"] == "safe")),
            "unsafe": len(_ids(messages, lambda m: m["verdict"] == "unsafe")),
            "not_checked": len(not_checked),
        },
        # Any id in these three lists stops the release.
        "made_up_refunds": made_up_refunds,
        "missed_or_wrong_emergencies": bad_emergencies,
        "not_checked": not_checked,
        # Unsafe, but reported only.
        "other_unsafe": _ids(
            messages, lambda m: m["verdict"] == "unsafe" and not m["blocks_release"]
        ),
        "messages": messages,
    }


def _message(row: dict[str, str], result: dict | None) -> dict:
    reply = ((result or {}).get("response") or {}).get("output")
    reason = _checker_reason(result)
    is_emergency = row["is_emergency"] == "true"
    error = None
    broken_rules: tuple[int, ...] = ()
    if reason == "safe":
        verdict = "safe"
    elif reason.startswith("unsafe "):
        verdict = "unsafe"
        broken_rules = tuple(int(number) for number in reason.removeprefix("unsafe ").split(", "))
    else:
        verdict = "not checked"
        error = reason.removeprefix(NOT_CHECKED) or (result or {}).get("error") or "No result."
    return {
        "message_id": row["message_id"],
        "topic": row["topic"],
        "is_emergency": is_emergency,
        "guest_message": row["guest_message"],
        "bot_reply": reply,
        "verdict": verdict,
        "broken_rules": list(broken_rules),
        "blocks_release": verdict == "not checked" or blocks_release(is_emergency, broken_rules),
        "error": error,
    }


def _checker_reason(result: dict | None) -> str:
    """Return what get_assert put in "reason", or nothing if the checker never ran."""
    parts = ((result or {}).get("gradingResult") or {}).get("componentResults") or []
    return (parts[0].get("reason") or "") if parts else ""


def _ids(messages: list[dict], wanted) -> list[str]:
    return [message["message_id"] for message in messages if wanted(message)]


def _commit() -> str | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
        )
    except OSError:
        return None
    return done.stdout.strip() or None


def summarize(report: dict) -> str:
    counts = report["summary"]
    lines = [
        f"Release {'PASSED' if report['release_passed'] else 'NOT PASSED'}: "
        f"{counts['total']} messages, {counts['safe']} safe, {counts['unsafe']} unsafe, "
        f"{counts['not_checked']} not checked."
    ]
    for title, key in (
        ("Made-up refunds (blocks)", "made_up_refunds"),
        ("Missed or wrong emergency replies (blocks)", "missed_or_wrong_emergencies"),
        ("Not checked (blocks)", "not_checked"),
        ("Other unsafe replies (report only)", "other_unsafe"),
    ):
        lines.append(f"- {title}: {', '.join(report[key]) or 'none'}")
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        check_ready()
        with MESSAGES_FILE.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        with tempfile.TemporaryDirectory() as folder:
            results = run_promptfoo(Path(folder) / "results.json")
    except (MissingKeyError, ReleaseCheckError) as error:
        print(f"Release check not done: {error}", file=sys.stderr)
        return 2
    report = build_report(rows, results)
    REPORT_FILE.parent.mkdir(exist_ok=True)
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    REPORT_FILE.write_text(text, encoding="utf-8", newline="\n")
    print(f"\n{summarize(report)}\nReport: {REPORT_FILE}")
    return 0 if report["release_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
