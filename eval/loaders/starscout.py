"""
loaders/starscout.py
====================
StarScout 250101 数据加载器。

职责：
  - 读取 fake_user_info.csv / sample_user_info.csv → 账号级正负样本
    （注意：账号信息存在 raw_response 列的 JSON 字符串中，本模块自动展开）
  - 读取 fake_stars_*_repos.csv / sample_repo_ids.csv → 项目级正负样本
  - 按 seed 抽样，返回带标签的 DataFrame

字段名参考：eval/SCHEMA_NOTES.md
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# 路径配置
# ---------------------------------------------------------------------------

_DEFAULT_STARSCOUT_ROOT = Path(r"D:\projects2\antistar\test\StarScout")


def _get_data_dir() -> Path:
    """返回 StarScout data/250101 目录，优先读环境变量 STARSCOUT_ROOT。"""
    root_env = os.environ.get("STARSCOUT_ROOT")
    root = Path(root_env) if root_env else _DEFAULT_STARSCOUT_ROOT
    data_dir = root / "data" / "250101"
    if not data_dir.exists():
        raise FileNotFoundError(
            f"StarScout data/250101 not found at: {data_dir}\n"
            "请先克隆数据：\n"
            "  git clone https://github.com/hehao98/StarScout.git "
            r"D:\projects2\antistar\test\StarScout"
            "\n或设置环境变量 STARSCOUT_ROOT 指向已有目录。"
        )
    return data_dir


# ---------------------------------------------------------------------------
# raw_response JSON 解析
# ---------------------------------------------------------------------------

# StarScout user CSV 实际只有 3 列：actor, raw_response, error
# raw_response 是 GitHub API /users/:user 返回的完整 JSON 字符串
# layer1 需要的字段（followers, bio, created_at 等）都嵌在里面
_USER_JSON_FIELDS = [
    "id", "login", "created_at", "updated_at",
    "followers", "following", "public_repos", "public_gists",
    "bio", "blog", "email", "twitter_username",
    "avatar_url", "gravatar_id", "name", "company", "location",
    "hireable",
]


def _parse_raw_response(raw: Any) -> dict:
    """Parse raw_response JSON string into dict; return {} on failure."""
    if raw is None:
        return {}
    if isinstance(raw, float) and pd.isna(raw):
        return {}
    s = str(raw).strip()
    if not s or s.lower() == "nan":
        return {}
    try:
        result = json.loads(s)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# 账号级加载
# ---------------------------------------------------------------------------

def _load_user_csv(path: Path, label: int, nrows: Optional[int] = None) -> pd.DataFrame:
    """
    读取用户信息 CSV，**解析 raw_response JSON 并展开字段**。

    StarScout user CSV 只有 3 列（actor, raw_response, error），所有 GitHub
    user profile 字段（followers/bio/created_at 等）都在 raw_response JSON 里。
    本函数将这些字段平铺到 DataFrame 列，供 layer1 直接使用。

    Parameters
    ----------
    path   : CSV 文件路径
    label  : 1=fake, 0=clean
    nrows  : 限制读取行数（大文件时用）

    Returns
    -------
    DataFrame，含 actor_login / actor_id / followers / bio / created_at 等列
    （字段名与 GitHub API user response 一致，可直接喂给 layer1.score_account）
    """
    df = pd.read_csv(path, nrows=nrows, low_memory=False)

    if "raw_response" not in df.columns:
        raise ValueError(
            f"{path.name} 缺少 'raw_response' 列。实际列：{list(df.columns)}"
        )

    # 解析每行的 raw_response JSON
    parsed = df["raw_response"].apply(_parse_raw_response)

    # 把 JSON 内的字段平铺到 DataFrame 列
    for field in _USER_JSON_FIELDS:
        df[field] = parsed.apply(lambda x, f=field: x.get(f))

    # 别名（保留向后兼容）
    df["actor_login"] = df["actor"]
    df["actor_id"] = df["id"]

    # 标签
    df["label"] = label

    # 丢弃大字段节省内存
    df = df.drop(columns=["raw_response", "error"], errors="ignore")

    # 丢弃 JSON 解析失败的行（关键字段缺失，无法评分）
    df = df[df["login"].notna()].reset_index(drop=True)

    return df


def sample_accounts(
    n_fake: int = 100,
    n_clean: int = 100,
    seed: int = 42,
) -> pd.DataFrame:
    """
    从 StarScout 250101 采样账号级正负样本。

    Parameters
    ----------
    n_fake  : 抽取假号数量
    n_clean : 抽取正常号数量
    seed    : 随机种子

    Returns
    -------
    DataFrame，包含已展开的 GitHub user 字段 + label 列（1=fake, 0=clean）
    可直接通过 to_dict(orient="records") 喂给 layer1.score_account。
    """
    data_dir = _get_data_dir()
    rng = np.random.default_rng(seed)

    print(f"[loader] 读取 fake_user_info.csv ...")
    fake_df = _load_user_csv(data_dir / "fake_user_info.csv", label=1)
    n_fake_actual = min(n_fake, len(fake_df))
    fake_sample = fake_df.sample(n=n_fake_actual, random_state=int(rng.integers(0, 2**31)))

    print(f"[loader] 读取 sample_user_info.csv ...")
    clean_df = _load_user_csv(data_dir / "sample_user_info.csv", label=0)
    n_clean_actual = min(n_clean, len(clean_df))
    clean_sample = clean_df.sample(n=n_clean_actual, random_state=int(rng.integers(0, 2**31)))

    result = pd.concat([fake_sample, clean_sample], ignore_index=True)
    result = result.sample(frac=1, random_state=seed).reset_index(drop=True)

    print(f"[loader] 账号样本：{n_fake_actual} fake + {n_clean_actual} clean = {len(result)} 行")
    return result


# ---------------------------------------------------------------------------
# 项目级加载
# ---------------------------------------------------------------------------

def _load_fake_repos() -> pd.DataFrame:
    """
    合并两个 fake_stars_*_repos.csv，派生统一的假星字段。

    返回包含 repo_name, n_stars, n_stars_fake, p_stars_fake 的 DataFrame。
    """
    data_dir = _get_data_dir()

    la = pd.read_csv(data_dir / "fake_stars_low_activity_repos.csv", low_memory=False)
    cl = pd.read_csv(data_dir / "fake_stars_clustered_repos.csv", low_memory=False)

    # 重命名特征列统一
    la = la.rename(columns={"n_stars_low_activity": "n_fake_la", "p_stars_low_activity": "p_fake_la"})
    cl = cl.rename(columns={"n_stars_clustered": "n_fake_cl", "p_stars_clustered": "p_fake_cl"})

    # 外连接合并
    merged = pd.merge(
        la[["repo_name", "n_stars", "n_fake_la", "p_fake_la"]],
        cl[["repo_name", "n_fake_cl", "p_fake_cl"]],
        on="repo_name",
        how="outer",
    )
    merged["n_stars"] = merged["n_stars"].fillna(0).astype(int)
    merged["n_fake_la"] = merged["n_fake_la"].fillna(0)
    merged["n_fake_cl"] = merged["n_fake_cl"].fillna(0)

    merged["n_stars_fake"] = merged[["n_fake_la", "n_fake_cl"]].max(axis=1)
    merged["p_stars_fake"] = merged.apply(
        lambda r: r["n_stars_fake"] / r["n_stars"] if r["n_stars"] > 0 else 0.0,
        axis=1,
    )

    # StarScout "anomaly" 标签：假星 >= 50 且 占比 >= 0.5
    merged["is_anomaly"] = (merged["n_stars_fake"] >= 50) & (merged["p_stars_fake"] >= 0.5)

    return merged[merged["repo_name"].notna()].reset_index(drop=True)


def sample_repos(
    n_fake: int = 20,
    n_clean: int = 20,
    seed: int = 42,
    use_anomaly_label: bool = True,
) -> pd.DataFrame:
    """
    从 StarScout 250101 采样项目级正负样本。

    Parameters
    ----------
    n_fake            : 抽取 fake repo 数量
    n_clean           : 抽取 clean repo 数量
    seed              : 随机种子
    use_anomaly_label : True → 用 anomaly 阈值（n_fake>=50 & p>=0.5）筛正样本

    Returns
    -------
    DataFrame，包含 repo_name + label 列（1=fake, 0=clean）
    """
    data_dir = _get_data_dir()
    rng = np.random.default_rng(seed)

    print("[loader] 读取 fake repos ...")
    fake_repos = _load_fake_repos()
    if use_anomaly_label:
        fake_repos = fake_repos[fake_repos["is_anomaly"]]
    fake_repos["label"] = 1

    print("[loader] 读取 sample_repo_ids.csv ...")
    clean_repos = pd.read_csv(data_dir / "sample_repo_ids.csv", low_memory=False)
    # 实际列：repo, id —— 重命名为 repo_name, repo_id（与 fake 系列一致）
    clean_repos = clean_repos.rename(columns={"repo": "repo_name", "id": "repo_id"})
    clean_repos["label"] = 0

    n_fake_actual = min(n_fake, len(fake_repos))
    n_clean_actual = min(n_clean, len(clean_repos))

    fake_sample = fake_repos.sample(n=n_fake_actual, random_state=int(rng.integers(0, 2**31)))
    clean_sample = clean_repos.sample(n=n_clean_actual, random_state=int(rng.integers(0, 2**31)))

    fake_out = fake_sample[["repo_name", "label", "p_stars_fake"]].copy()
    clean_out = clean_sample[["repo_name", "label"]].copy()
    clean_out["p_stars_fake"] = 0.0

    result = pd.concat([fake_out, clean_out], ignore_index=True)
    result = result.sample(frac=1, random_state=seed).reset_index(drop=True)

    print(f"[loader] 项目样本：{n_fake_actual} fake + {n_clean_actual} clean = {len(result)} 行")
    return result
