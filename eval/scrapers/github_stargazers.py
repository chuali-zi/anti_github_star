"""eval/scrapers/github_stargazers.py — thin wrapper for antistar.scrapers.github"""
from __future__ import annotations
import sys
from pathlib import Path
_SRC = Path(__file__).parent.parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from antistar.scrapers.github import fetch, _cache_get, _cache_put, fetch_stratified, fetch_repo_metadata
__all__ = ["fetch", "_cache_get", "_cache_put", "fetch_stratified", "fetch_repo_metadata"]
