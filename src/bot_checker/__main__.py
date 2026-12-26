"""Check the local setup: python -m bot_checker"""

import sys

from bot_checker.config import MissingKeyError, get_openrouter_key


def main() -> int:
    try:
        get_openrouter_key()
    except MissingKeyError as error:
        print(error, file=sys.stderr)
        return 1
    print("Setup OK: OpenRouter key found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
