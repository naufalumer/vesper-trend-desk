"""Sandbox entrypoint: hand the bind receipt to the grader, nothing else.

The live bot (bot.py) runs on the entrant's own machine; this file only
copies PREDICTED.json from the repository root into the output folder.
"""

import os
import shutil
import sys


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", here)
    source = os.path.join(bot_dir, "PREDICTED.json")
    if not os.path.exists(source):
        source = os.path.join(here, "PREDICTED.json")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    shutil.copyfile(source, os.path.join(out_dir, "PREDICTED.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
