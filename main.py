#!/usr/bin/env python3
"""Entry point. Commands live in notifier/cli.py; `python main.py -h` lists them."""

import sys

from notifier.cli import main

if __name__ == "__main__":
    sys.exit(main())
