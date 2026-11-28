#!/usr/bin/env python3
"""Who is at the computer? Asks on the screen when more than one child uses it, and prints
that child's number ("" for the first). See chard/children.py.

  desktop/who.py            asks if there is anyone to choose between, and prints the answer
  desktop/who.py --list     the children, one "number<TAB>name" a line
  desktop/who.py --add      makes room for another child and prints their number
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chard.children import main  # noqa: E402

main()
