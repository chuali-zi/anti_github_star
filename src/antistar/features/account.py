"""
account.py
==========
账号级特征提取器。

从 GitHub user API 响应（已展开为 dict）中提取二值特征，供 layer1 评分使用。

所有特征均为 0.0 / 1.0（布尔型浮点），确保确定性、无随机性、无网络调用。
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# 时间锚（StarScout 快照日期，用于计算账号年龄）
# ---------------------------------------------------------------------------
#
# StarScout 数据 250101 = 2025-01-01 抓取。
# 必须用数据快照时间，否则在 2026+ 年运行时"新号"特征全部失效。
_SNAPSHOT_DATE_DEFAULT = datetime(2025, 1, 1, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 内部工具函数
# ---------------------------------------------------------------------------

def _parse_dt(val: Any) -> datetime | None:
    """解析 ISO 8601 字符串为 datetime（UTC）；失败返回 None。"""
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    if not s or s.lower() == "nan":
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _is_empty(val: Any) -> bool:
    """判断字符串字段是否为空（None / NaN / 空字符串 / 'nan'）。"""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == "" or str(val).lower() == "nan"


def _to_int(val: Any, default: int = 0) -> int:
    """安全转 int，失败返回 default。"""
    try:
        v = val if val is not None else default
        return int(float(str(v)))
    except (ValueError, TypeError):
        return default


def _shannon_entropy(s: str) -> float:
    """计算字符串 s 的 Shannon 熵（bits）。空字符串返回 0.0。"""
    if not s:
        return 0.0
    counts = Counter(s)
    length = len(s)
    entropy = 0.0
    for c in counts.values():
        p = c / length
        entropy -= p * math.log2(p)
    return entropy


# ---------------------------------------------------------------------------
# 主函数
# ---------------------------------------------------------------------------

def extract_features(
    user_data: dict,
    snapshot_date: datetime | None = None,
) -> dict[str, float]:
    """
    从 GitHub user API 响应 dict 中提取账号级二值特征。

    Parameters
    ----------
    user_data     : dict，字段名与 GitHub REST /users/:login 响应一致。
                    经 loaders/starscout.py 展开后可直接传入。
    snapshot_date : 用于计算账号年龄的时间锚点；
                    默认 datetime(2025, 1, 1, tzinfo=timezone.utc)（StarScout 快照日期）。

    Returns
    -------
    dict[str, float]：特征名 → 0.0 或 1.0

    特征清单（共 25 维，含 4 个 accuracy-boost-v1 新特征）
    -----------------------------------------------------------------------
    原始 9 维（V0.1 框架兼容）：
      new_account          : 账号年龄 < 180 天（相对 snapshot_date）
      few_followers        : followers < 2
      few_following        : following < 2
      few_repos            : public_repos <= 4
      no_gists             : public_gists == 0
      empty_profile        : bio/blog/email/twitter 全空
      default_avatar       : gravatar_id 为空字符串 → 1.0（v0.3 启用）
      register_then_star   : 固定 0.0（CSV 无 starred_at 字段）
      star_only            : public_repos==0 AND public_gists==0

    新增 14 维（提升 Precision）：
      followers_eq_zero    : followers == 0（更严格于 few_followers）
      repos_zero           : public_repos == 0
      no_name              : name 字段空
      no_location          : location 字段空
      account_very_new     : 账号年龄 < 30 天（比 new_account 更严格）
      bio_only_empty       : bio 单独为空
      has_repos            : public_repos >= 5（保护特征，负权重）
      has_following        : following >= 10（保护特征，负权重）
      has_followers        : followers >= 5（保护特征，负权重）
      has_bio              : bio 非空（保护特征，负权重）
      star_only_AND_no_name         : star_only AND no_name
      star_only_AND_empty_profile   : star_only AND empty_profile
      star_only_AND_no_following    : star_only AND following < 3
      zero_all_activity    : repos=0 gists=0 followers=0 following=0 bio空 name空（最强信号）
      very_low_activity    : followers=0 following<3 repos<=1 gists=0
      repos_zero_AND_no_name       : repos=0 AND name 空
      repos_zero_AND_bio_empty     : repos=0 AND bio 空
      repos_zero_AND_no_followers  : repos=0 AND followers=0
      very_active          : followers>=50 OR repos>=50 OR following>=50（强保护特征，负权重）

    accuracy-boost-v1 新增 4 维（W2 research）：
      username_entropy     : login 字符 Shannon 熵 H < 2.5 → 1.0（DeeProBot 论文 top-5 特征）
      hireable_false       : hireable is False or None → 1.0（Dagster fake-star-detector）
      aged_empty_mismatch  : age>365d AND repos=0 AND followers<2 AND gists=0 → 1.0（黑产养号）
      default_avatar       : gravatar_id="" → 1.0（修复原有固定 0.0 bug）
    """
    if snapshot_date is None:
        snapshot_date = _SNAPSHOT_DATE_DEFAULT

    # -----------------------------------------------------------------------
    # 解析基础字段
    # -----------------------------------------------------------------------
    followers = _to_int(user_data.get("followers"))
    following = _to_int(user_data.get("following"))
    repos     = _to_int(user_data.get("public_repos"))
    gists     = _to_int(user_data.get("public_gists"))

    # accuracy-boost-v1 新字段（graceful：旧缓存数据可能缺失）
    hireable    = user_data.get("hireable")          # may be None / False / True
    gravatar_id = user_data.get("gravatar_id", None) # may be None or ""
    login_str   = str(user_data.get("login") or "")  # username for entropy

    bio_e     = _is_empty(user_data.get("bio"))
    blog_e    = _is_empty(user_data.get("blog"))
    email_e   = _is_empty(user_data.get("email"))
    twitter_e = _is_empty(user_data.get("twitter_username"))
    name_e    = _is_empty(user_data.get("name"))
    loc_e     = _is_empty(user_data.get("location"))

    empty_prof = bio_e and blog_e and email_e and twitter_e
    star_only  = (repos == 0 and gists == 0)

    created_dt = _parse_dt(user_data.get("created_at"))
    starred_dt = _parse_dt(user_data.get("starred_at"))
    if created_dt is not None:
        age_days = (snapshot_date - created_dt).days
    else:
        age_days = 9999  # 无数据时视为老账号，不加分

    # -----------------------------------------------------------------------
    # 构建特征 dict
    # -----------------------------------------------------------------------
    f: dict[str, float] = {}

    # —— 原始 9 维 ——
    f["new_account"]         = 1.0 if age_days < 180 else 0.0
    f["few_followers"]       = 1.0 if followers < 2 else 0.0
    f["few_following"]       = 1.0 if following < 2 else 0.0
    f["few_repos"]           = 1.0 if repos <= 4 else 0.0
    f["no_gists"]            = 1.0 if gists == 0 else 0.0
    f["empty_profile"]       = 1.0 if empty_prof else 0.0
    # default_avatar: gravatar_id=="" → 用户未设置自定义头像（v0.3 启用）
    # graceful: 若字段不存在（旧缓存）则 gravatar_id=None → 不计分（返回 0.0）
    if gravatar_id is None:
        f["default_avatar"] = 0.0   # 字段缺失，旧缓存兼容
    else:
        f["default_avatar"] = 1.0 if str(gravatar_id).strip() == "" else 0.0
    f["register_then_star"]  = 0.0   # 数据缺少 starred_at 字段
    if created_dt is not None and starred_dt is not None:
        f["register_then_star"] = 1.0 if created_dt.date() == starred_dt.date() else 0.0
    f["star_only"]           = 1.0 if star_only else 0.0

    # —— 新增 14 维 ——
    f["followers_eq_zero"]   = 1.0 if followers == 0 else 0.0
    f["repos_zero"]          = 1.0 if repos == 0 else 0.0
    f["no_name"]             = 1.0 if name_e else 0.0
    f["no_location"]         = 1.0 if loc_e else 0.0
    f["account_very_new"]    = 1.0 if age_days < 30 else 0.0
    f["bio_only_empty"]      = 1.0 if bio_e else 0.0

    # 保护特征（clean 账号中频率高 → 负 log-odds → 负权重）
    f["has_repos"]           = 1.0 if repos >= 5 else 0.0
    f["has_following"]       = 1.0 if following >= 10 else 0.0
    f["has_followers"]       = 1.0 if followers >= 5 else 0.0
    f["has_bio"]             = 1.0 if not bio_e else 0.0

    # 交互特征（fake 账号中特别高 → 大正 log-odds）
    f["star_only_AND_no_name"]       = 1.0 if (star_only and name_e) else 0.0
    f["star_only_AND_empty_profile"] = 1.0 if (star_only and empty_prof) else 0.0
    f["star_only_AND_no_following"]  = 1.0 if (star_only and following < 3) else 0.0
    f["zero_all_activity"]           = 1.0 if (repos == 0 and gists == 0 and
                                               followers == 0 and following == 0 and
                                               bio_e and name_e) else 0.0
    f["very_low_activity"]           = 1.0 if (followers == 0 and following < 3 and
                                               repos <= 1 and gists == 0) else 0.0
    f["repos_zero_AND_no_name"]      = 1.0 if (repos == 0 and name_e) else 0.0
    f["repos_zero_AND_bio_empty"]    = 1.0 if (repos == 0 and bio_e) else 0.0
    f["repos_zero_AND_no_followers"] = 1.0 if (repos == 0 and followers == 0) else 0.0

    # 强保护特征（明显活跃账号）
    f["very_active"]         = 1.0 if (followers >= 50 or repos >= 50 or following >= 50) else 0.0

    # -----------------------------------------------------------------------
    # accuracy-boost-v1 新增 3 维（default_avatar 已在原始 9 维处更新）
    # -----------------------------------------------------------------------

    # username_entropy：login 字符 Shannon 熵 H < 2.5 → 疑似 bot 用户名
    # 来源：DeeProBot 论文 top-5 特征
    # 例："aaaaa123" H≈1.75, "user001" H≈1.95 → 1.0；"torvalds" H≈3.0 → 0.0
    login_entropy = _shannon_entropy(login_str)
    f["username_entropy"]    = 1.0 if login_entropy < 2.5 else 0.0

    # hireable_false：明确设置为 False（非 None）→ 仅在字段有效时区分
    # 注：大多数用户（fake 和 clean）hireable=None，故仅 explicitly False 才计分
    # 来源：Dagster fake-star-detector（原始设计针对 explicitly-false 账号）
    # graceful：字段缺失 / None → 0.0（不产生信号）
    f["hireable_false"]      = 1.0 if hireable is False else 0.0

    # aged_empty_mismatch：老号但完全空置 → 黑产养号新模式（1000+ 天）
    # 来源：W3 报告 - 黑产已演化到 1000+ 天老号
    f["aged_empty_mismatch"] = 1.0 if (
        age_days > 365
        and repos == 0
        and followers < 2
        and gists == 0
    ) else 0.0

    return f
