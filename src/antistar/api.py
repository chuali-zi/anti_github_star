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
) -> dict:
    """
    分析一个 GitHub 仓库的刷星情况。

    Parameters
    ----------
    repo          : 'owner/name' 或 'https://github.com/owner/name'
    github_token  : GitHub PAT；None → 读取 GITHUB_TOKEN 环境变量
    starrer_limit : 抓取 stargazer 数量上限（默认 200）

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
    ValueError    — repo 格式无效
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

    # c. 抓取 stargazers
    starrers = _github_scraper.fetch(
        repo_full,
        limit=starrer_limit,
        token=token,
    )

    # d. 提取 timestamps
    timestamps = [s.get("starred_at") for s in starrers]

    # e. Layer 2 分析
    result = _layer2.analyze_repo(starrers, timestamps)

    # f. verdict
    fr = result["fake_rate"]
    if fr < 0.20:
        verdict = "clean"
    elif fr < 0.50:
        verdict = "suspicious"
    else:
        verdict = "fake"

    # g. summary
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

    # h. 组装返回（§ 1.2 schema）
    return {
        "repo": repo_full,
        "fake_rate": result["fake_rate"],
        "verdict": verdict,
        "scores": {
            "account_anomaly_score": result["account_anomaly_score"],
            "star_anomaly_score": result["star_anomaly_score"],
        },
        "evidence": {
            "suspicious_accounts": result["suspicious_accounts"],
            "suspicious_windows": result["suspicious_windows"],
            "summary": summary,
        },
    }
