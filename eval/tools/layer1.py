"""eval/tools/layer1.py — thin wrapper for antistar.scoring.layer1

实际实现在 D:\\projects2\\antistar\\src\\antistar\\scoring\\layer1.py
"""
from __future__ import annotations
import sys
from pathlib import Path
_SRC = Path(__file__).parent.parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from antistar.scoring.layer1 import (
    score_account,
    score_accounts_batch,
    explain_account,
)
__all__ = ["score_account", "score_accounts_batch", "explain_account"]
