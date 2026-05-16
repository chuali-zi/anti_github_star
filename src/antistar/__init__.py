"""antistar — 反 GitHub 刷星检测器

主公开 API:
    from antistar import analyze
    result = analyze("facebook/react")
"""
from __future__ import annotations
__version__ = "0.1.0-draft"
from antistar.api import analyze
__all__ = ["analyze", "__version__"]
