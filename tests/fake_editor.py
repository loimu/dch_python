#!/usr/bin/env python3
"""Small fake editor used by the CLI tests through sensible-editor."""

import os
import re
import sys


def main():
    log_path = os.environ.get("DCH_TEST_EDITOR_LOG")
    if log_path:
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(" ".join(sys.argv[1:]) + "\n")

    mode = os.environ.get("DCH_TEST_EDITOR", "touch")
    if mode == "fail":
        return 1
    if mode == "noop":
        return 0

    path = None
    for argument in reversed(sys.argv[1:]):
        if not argument.startswith("+"):
            path = argument
            break
    if path is None:
        return 2

    if mode == "touch":
        os.utime(path, None)
    elif mode == "modify":
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n  * Editor addition.\n")
    elif mode == "version":
        version = os.environ.get("DCH_TEST_EDITOR_VERSION", "2.0-1")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        text = re.sub(r"\([^)]*\)", f"({version})", text, count=1)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        os.utime(path, None)
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
