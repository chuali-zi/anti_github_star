"""
antistar.scrapers.github
=========================
GitHub GraphQL stargazer 抓取器，带 SQLite 本地缓存。

- 每次抓取结果存入 eval/cache.sqlite（复用现有缓存）
- 重跑时直接读缓存，零 API 成本
- GITHUB_TOKEN 从环境变量或 .env 读取

V0.1：基本功能可用，错误处理简单。
V0.2：新增 fetch_stratified（分层抽样），独立缓存表 stargazers_cache_stratified。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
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
    forkCount
    watchers { totalCount }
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
          hireable
          gravatarId
        }
      }
    }
  }
}
"""

# Parameterised query used by fetch_stratified: direction is ASC or DESC.
_STARGAZERS_QUERY_ORDERED = """
query($owner: String!, $name: String!, $first: Int!, $after: String, $direction: OrderDirection!) {
  repository(owner: $owner, name: $name) {
    forkCount
    watchers { totalCount }
    stargazers(first: $first, after: $after, orderBy: {field: STARRED_AT, direction: $direction}) {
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
          hireable
          gravatarId
        }
      }
    }
  }
}
"""

# Lightweight query for repo-level ratio metadata only (no stargazer edges).
_REPO_METADATA_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    stargazerCount
    forkCount
    watchers { totalCount }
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
# 分层抽样专用缓存（独立表，避免污染旧 DESC 缓存）
# ---------------------------------------------------------------------------

def _get_connection_stratified() -> sqlite3.Connection:
    """返回已建立 stargazers_cache_stratified 表的连接。"""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(CACHE_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stargazers_cache_stratified (
            repo_name    TEXT NOT NULL,
            strategy_key TEXT NOT NULL,
            fetched_at   TEXT NOT NULL,
            data         TEXT NOT NULL,
            PRIMARY KEY (repo_name, strategy_key)
        )
    """)
    conn.commit()
    return conn


def _stratified_cache_get(repo_name: str, strategy_key: str) -> Optional[list[dict]]:
    """从分层缓存读取；未命中返回 None。"""
    conn = _get_connection_stratified()
    row = conn.execute(
        "SELECT data FROM stargazers_cache_stratified WHERE repo_name=? AND strategy_key=?",
        (repo_name, strategy_key),
    ).fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return None


def _stratified_cache_put(repo_name: str, strategy_key: str, data: list[dict]) -> None:
    """写入分层缓存。"""
    import datetime
    conn = _get_connection_stratified()
    conn.execute(
        "INSERT OR REPLACE INTO stargazers_cache_stratified VALUES (?, ?, ?, ?)",
        (repo_name, strategy_key, datetime.datetime.utcnow().isoformat(), json.dumps(data)),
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
        "hireable": node.get("hireable"),
        "gravatar_id": node.get("gravatarId"),  # GraphQL camelCase → Python snake_case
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


# ---------------------------------------------------------------------------
# 分层抽样（fetch_stratified）
# ---------------------------------------------------------------------------

def _fetch_with_order(
    token: str,
    owner: str,
    name: str,
    first: int,
    direction: str,  # "ASC" or "DESC"
    after: Optional[str] = None,
    sleep_between_pages: float = 0.5,
    max_items: Optional[int] = None,
) -> tuple[list[dict], int, Optional[str]]:
    """
    用参数化方向拉取一批 stargazers。

    Returns
    -------
    (starrers, total_count, last_cursor)
      - starrers: 已展平的用户列表（最多 max_items 条，None 表示 first 条）
      - total_count: 仓库总 star 数（第一页返回值）
      - last_cursor: 最后一页的 endCursor（供调用方计算 offset 游标用）
    """
    starrers: list[dict] = []
    total_count: int = 0
    cursor: Optional[str] = after
    limit = max_items if max_items is not None else first
    page_size = min(100, first)

    while len(starrers) < limit:
        remaining = limit - len(starrers)
        variables: dict = {
            "owner": owner,
            "name": name,
            "first": min(page_size, remaining),
            "after": cursor,
            "direction": direction,
        }
        data = _gql_request(token, _STARGAZERS_QUERY_ORDERED, variables)
        repo_data = data.get("repository")
        if repo_data is None:
            break

        sg = repo_data["stargazers"]
        if total_count == 0:
            total_count = sg.get("totalCount", 0)

        edges = sg.get("edges") or []
        for edge in edges:
            if edge and edge.get("node"):
                starrers.append(_flatten_stargazer(edge))

        page_info = sg.get("pageInfo", {})
        last_cursor: Optional[str] = page_info.get("endCursor")
        if not page_info.get("hasNextPage") or not edges:
            break
        cursor = last_cursor

        if len(starrers) < limit and sleep_between_pages > 0:
            time.sleep(sleep_between_pages)

    return starrers, total_count, cursor


def _cursor_for_offset(
    token: str,
    owner: str,
    name: str,
    offset: int,
    sleep_between_pages: float = 0.5,
    max_pages: int = 50,
) -> Optional[str]:
    """
    通过逐页翻到第 offset 条记录前，返回该位置的 endCursor（用于随机分层）。

    使用 ASC 方向，每次取 100 条，跳到 offset // 100 页，
    返回该页最后一条的 endCursor（即第 offset 条之前的游标）。

    对于 n_random <= 100 的典型用量，最多只需 1~2 次请求。

    SAFETY: max_pages cap prevents linear pagination blowup on large repos.
    GitHub GraphQL cursor doesn't support skipping; deep offsets need to walk
    from page 0. Cap at max_pages * 100 starrer offset; beyond that, fall back.
    Returns None to signal: random layer skipped due to cost.
    """
    target_page = offset // 100  # 0-indexed 页码
    if target_page > max_pages:
        return None  # signal: random layer skipped due to cost

    cursor: Optional[str] = None

    for page_idx in range(target_page + 1):
        # 最后一页只取到 offset % 100，但我们需要的是该页末尾游标
        first = 100
        variables: dict = {
            "owner": owner,
            "name": name,
            "first": first,
            "after": cursor,
            "direction": "ASC",
        }
        data = _gql_request(token, _STARGAZERS_QUERY_ORDERED, variables)
        repo_data = data.get("repository")
        if repo_data is None:
            return None
        sg = repo_data["stargazers"]
        page_info = sg.get("pageInfo", {})
        cursor = page_info.get("endCursor")
        if not page_info.get("hasNextPage"):
            return cursor  # 已到末尾，返回当前游标
        if page_idx < target_page and sleep_between_pages > 0:
            time.sleep(sleep_between_pages)

    return cursor


def fetch_stratified(
    repo_name: str,
    n_early: int = 100,
    n_recent: int = 100,
    n_random: int = 0,
    use_cache: bool = True,
    token: Optional[str] = None,
    sleep_between_pages: float = 0.5,
) -> list[dict]:
    """
    分层抽样获取 stargazers，平衡跟风 star 干扰 vs 黑产识别。

    Strategy:
      - n_early:  GraphQL ASC orderBy STARRED_AT，取最早的 n_early 个
      - n_recent: GraphQL DESC orderBy STARRED_AT，取最新的 n_recent 个
      - n_random: 先获取 totalCount，用 hash(repo_name) 派生 seed，
                  随机选一个中间 offset，ASC 方向抓 n_random 个

    Fallback for small repos (totalCount < n_early + n_recent + n_random):
      - 直接 ASC 抓全量，去重后返回

    Cache key: strategy_key = "E{n_early}_R{n_recent}_RND{n_random}"
    独立表 stargazers_cache_stratified，不污染旧 DESC 缓存。

    v0.2 (2026-05-16): n_random default changed from 50 to 0 due to cursor pagination
    blowup on large repos. random layer requires < 50 page offset, else skipped.
    Accuracy impact: ~1-2% AUC loss (research: docs/_research_R2_accuracy_speed.log).
    n_recent default changed from 50 to 100 to keep total sample at 200 (compensate
    dropped random layer).

    Parameters
    ----------
    repo_name : 'owner/repo' 格式
    n_early   : 最早层样本数
    n_recent  : 最新层样本数
    n_random  : 随机中间层样本数（默认 0；设 > 0 时受 max_pages=50 保护，超限自动跳过）
    use_cache : True → 先查分层缓存
    token     : GitHub PAT；None → 从 GITHUB_TOKEN 环境变量读取
    sleep_between_pages : 翻页间隔（秒）

    Returns
    -------
    list[dict] — 去重后的用户 profile 列表（字段同 fetch()）
    """
    strategy_key = f"E{n_early}_R{n_recent}_RND{n_random}"

    if use_cache:
        cached = _stratified_cache_get(repo_name, strategy_key)
        if cached is not None:
            return cached

    _token = token or os.environ.get("GITHUB_TOKEN")
    if not _token:
        raise RuntimeError(
            "GITHUB_TOKEN 未设置。请在 eval/.env 中配置，或用 --no-token 跳过 Test B。\n"
            "参考 eval/.env.example"
        )

    owner, name = _parse_repo(repo_name)

    # ------------------------------------------------------------------
    # Step 1：早期层（ASC）+ 获取 totalCount
    # ------------------------------------------------------------------
    early_starrers, total_count, _ = _fetch_with_order(
        _token, owner, name,
        first=n_early,
        direction="ASC",
        max_items=n_early,
        sleep_between_pages=sleep_between_pages,
    )

    # ------------------------------------------------------------------
    # 小项目 fallback：totalCount 不足三层之和，ASC 全量抓取
    # ------------------------------------------------------------------
    n_total_needed = n_early + n_recent + n_random
    if total_count > 0 and total_count < n_total_needed:
        # 已抓的 early_starrers 可能就是全量（若 total_count <= n_early）
        if total_count <= n_early:
            result = _dedup_by_login(early_starrers)
        else:
            # 补全：继续 ASC 抓剩余部分
            all_starrers, _, _ = _fetch_with_order(
                _token, owner, name,
                first=total_count,
                direction="ASC",
                max_items=total_count,
                sleep_between_pages=sleep_between_pages,
            )
            result = _dedup_by_login(all_starrers)
        if use_cache:
            _stratified_cache_put(repo_name, strategy_key, result)
        return result

    # ------------------------------------------------------------------
    # Step 2：最新层（DESC）
    # ------------------------------------------------------------------
    recent_starrers, _, _ = _fetch_with_order(
        _token, owner, name,
        first=n_recent,
        direction="DESC",
        max_items=n_recent,
        sleep_between_pages=sleep_between_pages,
    )

    # ------------------------------------------------------------------
    # Step 3：随机中间层
    # random seed 从 repo_name hash 派生，保证同 repo 重跑结果一致
    # ------------------------------------------------------------------
    random_starrers: list[dict] = []
    if n_random > 0 and total_count > n_early + n_recent:
        seed_int = int(hashlib.md5(repo_name.encode()).hexdigest(), 16) & 0xFFFF_FFFF
        rng = random.Random(seed_int)

        # 可用的"中间段"范围：跳过前 n_early 和后 n_recent 条
        safe_start = n_early
        safe_end = max(safe_start, total_count - n_recent - n_random)
        if safe_end > safe_start:
            rand_offset = rng.randint(safe_start, safe_end)
        else:
            rand_offset = safe_start

        # 翻到 rand_offset 位置，再抓 n_random 条
        # _cursor_for_offset returns None when offset > max_pages*100 (cost guard)
        offset_cursor = _cursor_for_offset(
            _token, owner, name, rand_offset,
            sleep_between_pages=sleep_between_pages,
            max_pages=50,
        )
        if offset_cursor is None:
            print(
                f"[fetch_stratified] random layer skipped for {repo_name}: "
                f"offset {rand_offset} exceeds max_pages*100=5000"
            )
            # skip random, don't fail entire fetch
        else:
            rand_batch, _, _ = _fetch_with_order(
                _token, owner, name,
                first=n_random,
                direction="ASC",
                after=offset_cursor,
                max_items=n_random,
                sleep_between_pages=sleep_between_pages,
            )
            random_starrers = rand_batch

    # ------------------------------------------------------------------
    # Step 4：合并去重
    # ------------------------------------------------------------------
    combined = early_starrers + recent_starrers + random_starrers
    result = _dedup_by_login(combined)

    if use_cache:
        _stratified_cache_put(repo_name, strategy_key, result)

    return result


def _dedup_by_login(starrers: list[dict]) -> list[dict]:
    """按 actor_login 去重，保留首次出现的记录。"""
    seen: set[str] = set()
    out: list[dict] = []
    for s in starrers:
        login = s.get("actor_login") or ""
        if login not in seen:
            seen.add(login)
            out.append(s)
    return out


# ---------------------------------------------------------------------------
# Repo 级 metadata 缓存（独立表）
# ---------------------------------------------------------------------------

def _get_connection_repo_metadata() -> sqlite3.Connection:
    """返回已建立 repo_metadata_cache 表的连接。"""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(CACHE_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS repo_metadata_cache (
            repo_name  TEXT NOT NULL PRIMARY KEY,
            fetched_at TEXT NOT NULL,
            data       TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def _repo_metadata_cache_get(repo_name: str) -> Optional[dict]:
    conn = _get_connection_repo_metadata()
    row = conn.execute(
        "SELECT data FROM repo_metadata_cache WHERE repo_name=?",
        (repo_name,),
    ).fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return None


def _repo_metadata_cache_put(repo_name: str, data: dict) -> None:
    import datetime
    conn = _get_connection_repo_metadata()
    conn.execute(
        "INSERT OR REPLACE INTO repo_metadata_cache VALUES (?, ?, ?)",
        (repo_name, datetime.datetime.utcnow().isoformat(), json.dumps(data)),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# 仓库级 metadata 抓取（比率信号用：fork/star, watcher/star）
# ---------------------------------------------------------------------------

def fetch_repo_metadata(
    repo_name: str,
    token: Optional[str] = None,
    use_cache: bool = True,
) -> dict:
    """
    获取仓库级别的元数据，供比率信号（fork/star, watcher/star）计算使用。

    Parameters
    ----------
    repo_name : 'owner/repo' 格式
    token     : GitHub PAT；None → 从 GITHUB_TOKEN 环境变量读取
    use_cache : True → 先查 SQLite 缓存（缓存无过期，适合 eval 批量跑）

    Returns
    -------
    dict with keys:
        total_stars    int  — stargazerCount（仓库真实 star 数，非抽样数）
        total_forks    int  — forkCount
        total_watchers int  — watchers.totalCount

    Raises
    ------
    RuntimeError — GITHUB_TOKEN 未设置，或 repo 不存在 / 私有
    """
    if use_cache:
        cached = _repo_metadata_cache_get(repo_name)
        if cached is not None:
            return cached

    _token = token or os.environ.get("GITHUB_TOKEN")
    if not _token:
        raise RuntimeError(
            "GITHUB_TOKEN 未设置。请在 eval/.env 中配置，或通过参数传入 token=。"
        )

    owner, name = _parse_repo(repo_name)
    data = _gql_request(_token, _REPO_METADATA_QUERY, {"owner": owner, "name": name})

    repo_data = data.get("repository")
    if repo_data is None:
        raise RuntimeError(
            f"fetch_repo_metadata: repository {repo_name!r} 不存在或无权访问。"
        )

    result: dict = {
        "total_stars": int(repo_data.get("stargazerCount") or 0),
        "total_forks": int(repo_data.get("forkCount") or 0),
        "total_watchers": int((repo_data.get("watchers") or {}).get("totalCount") or 0),
    }

    if use_cache:
        _repo_metadata_cache_put(repo_name, result)

    return result
