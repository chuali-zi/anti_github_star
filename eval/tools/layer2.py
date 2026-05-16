"""eval/tools/layer2.py — thin wrapper for antistar.scoring.layer2"""
from __future__ import annotations
import sys
from pathlib import Path
_SRC = Path(__file__).parent.parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from antistar.scoring.layer2 import analyze_repo
__all__ = ["analyze_repo"]
