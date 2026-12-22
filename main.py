#!/usr/bin/env python3
"""Sandbox entrypoint for predicted-crypto-race-01 (program/v1, Python 3.13).

Copies PREDICTED.json from the repository root (/bot) to
/output/PREDICTED.json. Live trading runs on the entrant's own machine via
bot.py; this sandbox runs with no network and env_secrets: false.
"""
import os
import shutil
import sys

BOT_DIR = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    try:
        shutil.copyfile(os.path.join(BOT_DIR, "PREDICTED.json"),
                        os.path.join(OUTPUT_DIR, "PREDICTED.json"))
    except OSError as err:
        print(f"PREDICTED.json could not be copied from {BOT_DIR}: {err}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
