"""antistar scrapers package"""

from antistar.scrapers.github import fetch, fetch_stargazers, fetch_stratified  # noqa: F401

__all__ = ["fetch", "fetch_stargazers", "fetch_stratified"]
