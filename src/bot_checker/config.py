"""Settings read from the environment or a local .env file."""

import os

from dotenv import find_dotenv, load_dotenv


class MissingKeyError(RuntimeError):
    """The OpenRouter key is not set."""


def get_openrouter_key() -> str:
    """Return the OpenRouter key. A real environment variable wins over .env."""
    # utf-8-sig also accepts files saved with a byte order mark by Windows editors.
    load_dotenv(find_dotenv(usecwd=True), encoding="utf-8-sig")
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise MissingKeyError(
            "OPENROUTER_API_KEY is not set. Copy .env.example to .env and add your key."
        )
    return key
