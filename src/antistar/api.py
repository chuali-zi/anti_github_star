"""
antistar.api
=============
主公开 API：analyze(repo) → 项目级刷星检测结果。

用法示例：
    from antistar import analyze
    result = analyze("facebook/react")
    # 或
    result = analyze("https://github.com/facebook/react")
"""

from __future__ import annotations

import os
import re

from antistar.scrapers import github as _github_scraper
from antistar.scrapers.github import fetch_stratified as _fetch_stratified, fetch_repo_metadata as _fetch_repo_metadata
from antistar.scoring import layer2 as _layer2


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _parse_repo(repo: str) -> tuple[str, str]:
    """
    解析 repo 字符串为 (owner, name)。

    支持格式：
      - "owner/name"
      - "https://github.com/owner/name"
      - "github.com/owner/name"
      - "https://github.com/owner/name/"（尾部斜杠）
    """
    repo = repo.strip().rstrip("/")

    # 去除协议前缀
    repo = re.sub(r"^https?://", "", repo)
    # 去除 github.com/ 前缀
    repo = re.sub(r"^github\.com/", "", repo)

    # 现在应该是 "owner/name" 格式
    parts = repo.split("/", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(
            f"无法解析 repo：{repo!r}。"
            "请使用 'owner/name' 或 'https://github.com/owner/name' 格式。"
        )
    owner = parts[0]
    # 去除 name 中可能的路径后缀（如 /tree/main）
    name = parts[1].split("/")[0]
    return owner, name


# ---------------------------------------------------------------------------
# 主 API
# ---------------------------------------------------------------------------

def analyze(
    repo: str,
    github_token: str | None = None,
    starrer_limit: int = 200,
    sampling: str = "stratified",
    n_early: int = 100,
    n_recent: int = 100,  # was 50, now 100 (compensate dropped random layer)
    n_random: int = 0,    # was 50, now 0 (default skip; cursor blowup risk)
) -> dict:
    """
    分析一个 GitHub 仓库的刷星情况。

    Parameters
    ----------
    repo          : 'owner/name' 或 'https://github.com/owner/name'
    github_token  : GitHub PAT；None → 读取 GITHUB_TOKEN 环境变量
    starrer_limit : 抓取 stargazer 数量上限（默认 200）。
                    当 sampling="stratified" 时，默认按 100+100+0=200 分层；
                    若传入非默认值则按比例缩放 n_early/n_recent（n_random 仍为 0）。
    sampling      : "stratified"（默认）| "recent"
                    - "stratified"：调用 fetch_stratified，兼顾早期/近期样本
                    - "recent"：调用旧 fetch（向后兼容）
    n_early       : 分层抽样中最早期 stargazers 数量（仅 sampling="stratified" 时生效）
    n_recent      : 分层抽样中最近期 stargazers 数量（仅 sampling="stratified" 时生效）
    n_random      : 分层抽样中随机 stargazers 数量（仅 sampling="stratified" 时生效）
                    默认 0（废弃）；若设 > 0，_cursor_for_offset max_pages=50 保护，
                    大项目 offset > 5000 时自动跳过，不抛错。

    Returns
    -------
    dict with keys:
        repo       str
        fake_rate  float ∈ [0, 1]
        verdict    "clean" | "suspicious" | "fake"
        scores     {account_anomaly_score, star_anomaly_score}
        evidence   {suspicious_accounts, suspicious_windows, summary}

    Raises
    ------
    RuntimeError  — 未设置 GITHUB_TOKEN
    ValueError    — repo 格式无效 / sampling 值不合法
    """
    # a. 解析 repo
    owner, name = _parse_repo(repo)
    repo_full = f"{owner}/{name}"

    # b. 获取 token
    token = github_token or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError(
            "GITHUB_TOKEN 未设置。请设置环境变量 GITHUB_TOKEN，"
            "或通过参数 github_token= 传入。"
        )

    # c. 抓取 repo metadata（比率信号：fork/star, watcher/star）
    #    单次 GraphQL 请求，失败时 graceful 降级（不中断主流程）
    repo_metadata: dict | None = None
    try:
        repo_metadata = _fetch_repo_metadata(repo_full, token=token)
    except Exception:
        repo_metadata = None  # graceful fallback: ratio_signal=0

    # d. 抓取 stargazers
    _DEFAULT_TOTAL = 200  # n_early + n_recent (+ n_random if enabled) 默认合计
    if sampling == "stratified":
        # 当 starrer_limit 被用户调整时，按比例缩放 early/recent；
        # n_random 保持用户传入值不缩放（默认 0，不参与合计计算）
        if starrer_limit != _DEFAULT_TOTAL:
            # scale relative to non-random portion only
            _base = n_early + n_recent  # excludes random (default 0)
            if _base > 0:
                scale = starrer_limit / _base
                _n_early = round(n_early * scale)
                _n_recent = round(n_recent * scale)
            else:
                _n_early, _n_recent = n_early, n_recent
            _n_random = n_random  # keep as-is; 0 by default
        else:
            _n_early, _n_recent, _n_random = n_early, n_recent, n_random
        starrers = _fetch_stratified(
            repo_full,
            n_early=_n_early,
            n_recent=_n_recent,
            n_random=_n_random,
            token=token,
        )
    elif sampling == "recent":
        starrers = _github_scraper.fetch(
            repo_full,
            limit=starrer_limit,
            token=token,
        )
    else:
        raise ValueError(
            f"sampling 参数值 {sampling!r} 不合法，"
            "请使用 'stratified'（默认）或 'recent'。"
        )

    # e. 提取 timestamps
    timestamps = [s.get("starred_at") for s in starrers]

    # f. Layer 2 分析（传入 repo_metadata 启用比率信号）
    result = _layer2.analyze_repo(starrers, timestamps, repo_metadata=repo_metadata)

    # g. verdict
    fr = result["fake_rate"]
    if fr < 0.20:
        verdict = "clean"
    elif fr < 0.50:
        verdict = "suspicious"
    else:
        verdict = "fake"

    # h. summary
    n_sampled = result["total_stars_sampled"]
    n_windows = len(result["suspicious_windows"])
    top_accounts = result["suspicious_accounts"]
    top_login = top_accounts[0]["login"] if top_accounts else "N/A"

    summary = (
        f"Analyzed {n_sampled} starrers. "
        f"Estimated {fr * 100:.1f}% fake stars (verdict: {verdict}). "
        f"Top suspicious account: {top_login}. "
        f"{n_windows} anomalous time window(s) detected."
    )

    # i. 组装返回（§ 1.2 schema）
    _l2_scores = result.get("scores", {})
    _l2_evidence = result.get("evidence", {})
    return {
        "repo": repo_full,
        "fake_rate": result["fake_rate"],
        "verdict": verdict,
        "scores": {
            "account_anomaly_score": result["account_anomaly_score"],
            "star_anomaly_score": result["star_anomaly_score"],
            "ratio_signal": _l2_scores.get("ratio_signal", 0.0),
        },
        "evidence": {
            "suspicious_accounts": result["suspicious_accounts"],
            "suspicious_windows": result["suspicious_windows"],
            "fork_star_ratio": _l2_evidence.get("fork_star_ratio"),
            "watcher_star_ratio": _l2_evidence.get("watcher_star_ratio"),
            "summary": summary,
        },
    }
