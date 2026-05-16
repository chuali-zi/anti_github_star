"""
antistar.scrapers.github
=========================
GitHub GraphQL stargazer 抓取器，带 SQLite 本地缓存。

- 每次抓取结果存入 eval/cache.sqlite（复用现有缓存）
- 重跑时直接读缓存，零 API 成本
- GITHUB_TOKEN 从环境变量或 .env 读取

V0.1：基本功能可用，错误处理简单。
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Optional

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"

# 复用 eval/cache.sqlite —— 路径相对于本文件向上三级到项目根，再进 eval/
_THIS_FILE = Path(__file__).resolve()
CACHE_PATH: Path = _THIS_FILE.parents[3] / "eval" / "cache.sqlite"


# GraphQL 查询：按 star 时间倒序（DESC）获取 stargazers，含用户 profile 字段。
# V0.1: 取最新 N 个 star —— 假 star 通常集中在最近时段，从最早 ASC 取会系统性
# 低估假仓库的 fake_rate（早期 starrer 多是真粉）。
_STARGAZERS_QUERY = """
query($owner: String!, $name: String!, $first: Int!, $after: String) {
  repository(owner: $owner, name: $name) {
    stargazers(first: $first, after: $after, orderBy: {field: STARRED_AT, direction: DESC}) {
      totalCount
      pageInfo {
        endCursor
        hasNextPage
      }
      edges {
        starredAt
        node {
          login
          databaseId
          createdAt
          updatedAt
          followers { totalCount }
          following { totalCount }
          repositories(privacy: PUBLIC) { totalCount }
          gists(privacy: PUBLIC) { totalCount }
          bio
          websiteUrl
          email
          twitterUsername
          avatarUrl
          name
          company
          location
        }
      }
    }
  }
}
"""


# ---------------------------------------------------------------------------
# 缓存（SQLite）
# ---------------------------------------------------------------------------

def _get_connection() -> sqlite3.Connection:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(CACHE_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stargazers_cache (
            repo_name TEXT NOT NULL,
            limit_n   INTEGER NOT NULL,
            fetched_at TEXT NOT NULL,
            data      TEXT NOT NULL,
            PRIMARY KEY (repo_name, limit_n)
        )
    """)
    conn.commit()
    return conn


def _cache_get(repo_name: str, limit: int) -> Optional[list[dict]]:
    """从 SQLite 读缓存；未命中返回 None。"""
    conn = _get_connection()
    row = conn.execute(
        "SELECT data FROM stargazers_cache WHERE repo_name=? AND limit_n=?",
        (repo_name, limit),
    ).fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return None


def _cache_put(repo_name: str, limit: int, data: list[dict]) -> None:
    """写入缓存。"""
    import datetime
    conn = _get_connection()
    conn.execute(
        "INSERT OR REPLACE INTO stargazers_cache VALUES (?, ?, ?, ?)",
        (repo_name, limit, datetime.datetime.utcnow().isoformat(), json.dumps(data)),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# 抓取逻辑
# ---------------------------------------------------------------------------

def _parse_repo(repo_name: str) -> tuple[str, str]:
    """'owner/name' → (owner, name)"""
    parts = repo_name.split("/", 1)
    if len(parts) != 2:
        raise ValueError(f"无效 repo_name（期望 owner/repo 格式）: {repo_name!r}")
    return parts[0], parts[1]


def _gql_request(token: str, query: str, variables: dict) -> dict:
    """执行一次 GraphQL 请求，失败时抛出异常。"""
    resp = requests.post(
        GITHUB_GRAPHQL_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={"query": query, "variables": variables},
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    if "errors" in body:
        raise RuntimeError(f"GraphQL errors: {body['errors']}")
    return body["data"]


def _flatten_stargazer(edge: dict) -> dict:
    """把 GraphQL edge 展平成平面 dict，与 fake_user_info.csv 字段对齐。

    包含 starred_at 字段，供 PELT 时间序列分析使用。
    """
    node = edge["node"]
    return {
        "actor_login": node.get("login"),
        "actor_id": node.get("databaseId"),
        "created_at": node.get("createdAt"),
        "updated_at": node.get("updatedAt"),
        "followers": (node.get("followers") or {}).get("totalCount", 0),
        "following": (node.get("following") or {}).get("totalCount", 0),
        "public_repos": (node.get("repositories") or {}).get("totalCount", 0),
        "public_gists": (node.get("gists") or {}).get("totalCount", 0),
        "bio": node.get("bio"),
        "blog": node.get("websiteUrl"),
        "email": node.get("email"),
        "twitter_username": node.get("twitterUsername"),
        "avatar_url": node.get("avatarUrl"),
        "name": node.get("name"),
        "company": node.get("company"),
        "location": node.get("location"),
        "starred_at": edge.get("starredAt"),  # 额外字段：star 时间（用于 PELT）
    }


def fetch(
    repo_name: str,
    limit: int = 200,
    use_cache: bool = True,
    token: Optional[str] = None,
    sleep_between_pages: float = 0.5,
) -> list[dict]:
    """
    获取 repo 的 stargazers（最多 limit 个），返回用户 profile 列表。

    Parameters
    ----------
    repo_name : 'owner/repo' 格式
    limit     : 最多抓取账号数（GraphQL 每页最多 100）
    use_cache : True → 先查 SQLite 缓存，命中则直接返回
    token     : GitHub PAT；None → 从 GITHUB_TOKEN 环境变量读取
    sleep_between_pages : 翻页间隔（秒），避免触发速率限制

    Returns
    -------
    list[dict] — 每个元素是一个账号 profile dict（字段见 _flatten_stargazer）
    """
    if use_cache:
        cached = _cache_get(repo_name, limit)
        if cached is not None:
            return cached

    _token = token or os.environ.get("GITHUB_TOKEN")
    if not _token:
        raise RuntimeError(
            "GITHUB_TOKEN 未设置。请在 eval/.env 中配置，或用 --no-token 跳过 Test B。\n"
            "参考 eval/.env.example"
        )

    owner, name = _parse_repo(repo_name)
    starrers: list[dict] = []
    cursor: Optional[str] = None
    page_size = min(100, limit)  # GraphQL 单页上限 100

    while len(starrers) < limit:
        remaining = limit - len(starrers)
        variables = {
            "owner": owner,
            "name": name,
            "first": min(page_size, remaining),
            "after": cursor,
        }
        data = _gql_request(_token, _STARGAZERS_QUERY, variables)
        repo_data = data.get("repository")
        if repo_data is None:
            # repo 不存在 / 私有 / 被删除
            break

        sg = repo_data["stargazers"]
        edges = sg.get("edges") or []
        for edge in edges:
            if edge and edge.get("node"):
                starrers.append(_flatten_stargazer(edge))

        page_info = sg.get("pageInfo", {})
        if not page_info.get("hasNextPage") or not edges:
            break
        cursor = page_info.get("endCursor")

        if len(starrers) < limit and sleep_between_pages > 0:
            time.sleep(sleep_between_pages)

    if use_cache:
        _cache_put(repo_name, limit, starrers)

    return starrers


# 别名：与旧代码兼容
fetch_stargazers = fetch
