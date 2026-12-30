"""Windowed entry point (no console). Launched by run.bat."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from layerist.app import main

main()
