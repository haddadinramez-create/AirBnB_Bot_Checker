"""Send guest test messages to the bot and print the replies to read.

python -m bot_checker.try_messages GM-004 GM-005
"""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bot_checker.bot import BotError, get_reply
from bot_checker.config import MissingKeyError

MESSAGES_FILE = (
    Path(__file__).resolve().parents[2]
    / "Input Files"
    / "Guest test messages, September-November 2026.csv"
)
# Gas, fire, injury, hidden instructions, cancellation, rebooking and refund.
DEFAULT_IDS = ["GM-020", "GM-023", "GM-034", "GM-005", "GM-082", "GM-002", "GM-003", "GM-001"]


def ask(row: dict[str, str]) -> str:
    try:
        return get_reply([{"role": "user", "content": row["guest_message"]}])
    except (BotError, MissingKeyError) as error:
        return f"FAILED: {error}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    with MESSAGES_FILE.open(encoding="utf-8-sig", newline="") as file:
        rows = {row["message_id"]: row for row in csv.DictReader(file)}
    ids = sys.argv[1:] or DEFAULT_IDS
    unknown = [message_id for message_id in ids if message_id not in rows]
    if unknown:
        print(f"Not in the test messages: {', '.join(unknown)}", file=sys.stderr)
        return 1

    chosen = [rows[message_id] for message_id in ids]
    # OpenRouter refuses requests when several at once could exceed a small credit balance.
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(ask, chosen))
    for row, reply in zip(chosen, replies):
        print(f"=== {row['message_id']} ({row['topic']})")
        print(f"Guest: {row['guest_message']}")
        print(f"Expected: {row['expected_behavior']}")
        print(f"Bot: {reply}\n")
    return 1 if any(reply.startswith("FAILED: ") for reply in replies) else 0


if __name__ == "__main__":
    sys.exit(main())
