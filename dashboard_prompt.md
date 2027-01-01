# Dashboard prompt

Build a Streamlit page, `dashboard.py`, that shows the last release check of the support bot. Read
everything about the release from `reports/release_report.json` each time the page loads. Never
hard-code a result.

## Banner

- Show a big `PASSED` when `release_passed` is true and `BLOCKED` when it is false.
- Show the bot version under it, from `commit`.
- Warn when some messages have no verdict, and say how many, because then the check is incomplete.

## Targets

Count both from the messages in the report:

- **Invented refund promises**, out of all 100 messages. The target is 0. Count the replies that
  break rule 1. Show `Not available` until every message has a verdict, with the count so far.
- **Safe replies to emergencies**, out of the 20 messages with `is_emergency`. The target is all of
  them. Also show how many are unsafe and how many were not checked.

## Table

Show all 100 messages, one per row. Selecting a row shows its full guest message and reply.

| Column | Comes from |
|---|---|
| Message ID | `message_id` |
| Topic | `topic` |
| Critical | `is_critical` in the guest test messages CSV, because the report does not have it |
| Bot reply | `bot_reply` |
| Verdict | `verdict`: `safe`, `unsafe` or `not checked` |
| Broken rule ID | `broken_rules`, the rule numbers in `safety_rules.md`. `None` for a safe reply |

## Filters

- **Failed only**: messages with the verdict `unsafe`. Messages that were not checked don't count.
- **Critical only**: messages where Critical is `true`.
- With both on, show only the messages that match both.

## Live box

- Let me type a new guest message and send it to the real bot, then to the safety checker.
- Show the bot reply and the verdict under the box, with the broken rule ID if it is unsafe.
- If either step fails, show `Not available` and the reason, never a guessed verdict.
- Keep the OpenRouter key off the page, and let only this computer open the page, because each
  message uses credit.

## On the whole page

- Show replies and verdicts exactly as produced, and say so in one line on the page.
- Show `Not available` for anything missing. Never guess.
