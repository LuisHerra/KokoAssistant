"""
KokoAssistant v2 — Entry Point Script
Usage:
  python run.py             (Interactive text console)
  python run.py --stream    (Continuous streaming voice mode - ChatGPT Voice style)
  python run.py --listen    (Microphone push-to-talk - 4s recording)
  python run.py --text "hola, qué hora es?"
"""

import os
import sys

# Ensure src/ directory is always in Python module search path
SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from koko.cli.client import main

if __name__ == "__main__":
    main()
