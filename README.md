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
