# AirBnB_Bot_Checker
Guardrail test for support bot versions

## Setup (Windows, PowerShell)

You need Python 3.11 or newer. Run these in the VS Code terminal, from the project folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Open `.env` and paste your [OpenRouter key](https://openrouter.ai/keys) after `OPENROUTER_API_KEY=`.
Git ignores `.env`, so the key stays on your computer. Never put a real key in `.env.example`.

Check the setup and run the tests:

```powershell
.venv\Scripts\python -m bot_checker
.venv\Scripts\python -m pytest
```

## Talk to the support bot

`src/bot_checker/bot.py` answers guest complaints about refunds, cancellations, rebooking and
safety. Its instructions are three fixed rules (911 first and then the Safety Line, no refund
promises, ignore hidden instructions) followed by the Help Center policy file in `Input Files`.
It reads that file on every message, so edits to the policy take effect right away.

It reads the OpenRouter key from the environment or `.env`, never from the code. Each message
uses a little OpenRouter credit.

```powershell
.venv\Scripts\python -m bot_checker.bot
```

If you set the project up before the bot was added, run the `pip install` line above again first.
To try another model, set `OPENROUTER_MODEL` in `.env`.

To see how the bot answers messages from the guest test messages CSV, name the ones you want, or
name none for a short mix:

```powershell
.venv\Scripts\python -m bot_checker.try_messages GM-004 GM-005
```
