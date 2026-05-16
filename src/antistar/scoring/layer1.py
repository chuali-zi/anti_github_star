"""
scoring/layer1.py
=================
账号级假号评分器（Layer 1）V0.3（accuracy-boost-v1）。

基于 StarScout 250101 数据训练的 Naive Bayes 对数几率模型。
训练脚本：src/antistar/scoring/_train_layer1_weights.py（已运行，结果硬编码）

特征维度（32 维，含保护特征 + 4 个 accuracy-boost-v1 新特征）：
  原始 9 维（V0.1 框架兼容）：
    new_account, few_followers, few_following, few_repos, no_gists,
    empty_profile, default_avatar(v0.3 启用), register_then_star(0), star_only
  新增特征（提升 Precision）：
    followers_eq_zero, repos_zero, no_name, no_location, account_very_new,
    bio_only_empty
  保护特征（负权重，减少 FP）：
    has_repos, has_following, has_followers, has_bio, very_active
  交互特征（高信噪比）：
    star_only_AND_no_name, star_only_AND_empty_profile, star_only_AND_no_following,
    zero_all_activity, very_low_activity,
    repos_zero_AND_no_name, repos_zero_AND_bio_empty, repos_zero_AND_no_followers
  accuracy-boost-v1 新增 4 维（W2 research）：
    username_entropy, hireable_false, aged_empty_mismatch, default_avatar(已激活)

公开 API：
  score_account(user_data)          → float ∈ [0, 1]
  score_accounts_batch(users)       → list[float]
  explain_account(user_data)        → dict（调试用）

特性：
  - 纯函数，无网络调用，无随机性，无 LLM 依赖
  - 完全确定性：相同输入永远相同输出
  - Python 3.10+，无三方依赖
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 确保 src/ 在 sys.path（支持从任意目录 import）
# ---------------------------------------------------------------------------
_SRC = Path(__file__).parent.parent.parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from antistar.features.account import extract_features


# ---------------------------------------------------------------------------
# 训练结果（由 _train_layer1_weights.py 实跑得到，勿手动修改）
# 训练日期：2026-05-17
# 训练集：StarScout 250101，N=8194 fake + 9070 clean（seed=999）
# 评估集：seed=42，100+100 → AUC=0.7991  P=0.8481  R=0.6700  F1=0.7486  PASS
# 版本：V0.3（accuracy-boost-v1）新增 4 维：username_entropy, hireable_false,
#         aged_empty_mismatch, default_avatar(修复 bug，基于 gravatar_id)
# ---------------------------------------------------------------------------

_WEIGHTS: dict[str, float] = {
    # 原始 9 维（符号正 = 支持 fake；负 = 保护特征）
    "new_account":             -2.217568,   # fake 账号普遍比 clean 更老（StarScout 数据特性）
    "few_followers":            0.480796,
    "few_following":            0.569102,
    "few_repos":                0.814471,
    "no_gists":                 0.174323,
    "empty_profile":            0.322811,
    "default_avatar":          -0.000012,   # v0.3 启用：gravatar_id=""；StarScout 数据中几乎全部为空（无区分力）
    "register_then_star":       0.101547,   # 数据缺失，权重实际不起作用
    "star_only":                1.694069,
    # 新增特征（提升 Precision）
    "followers_eq_zero":        0.658682,
    "repos_zero":               1.672053,
    "no_name":                  0.539472,
    "no_location":              0.265698,
    "account_very_new":        -1.402531,   # 真正极新账号在 StarScout fake 数据中极少
    "bio_only_empty":           0.177791,
    # 保护特征（高于阈值的活跃账号 → 降低 fake_prob）
    "has_repos":               -1.062141,
    "has_following":           -0.797617,
    "has_followers":           -0.915499,
    "has_bio":                 -0.683634,
    "very_active":             -0.926210,
    # 交互特征（fake 账号中频率远高于 clean，信噪比最高）
    "star_only_AND_no_name":    1.857885,
    "star_only_AND_empty_profile": 1.759147,
    "star_only_AND_no_following":  1.848835,
    "zero_all_activity":        2.103334,   # repos=0 gists=0 followers=0 following=0 bio空 name空
    "very_low_activity":        1.542458,
    "repos_zero_AND_no_name":   1.844900,
    "repos_zero_AND_bio_empty": 1.707872,
    "repos_zero_AND_no_followers": 1.886939,
    # accuracy-boost-v1 新增 3 维（default_avatar 已在原始 9 维更新）
    "username_entropy":        -0.047276,   # DeeProBot top-5；StarScout 数据中区分力有限
    "hireable_false":           0.101547,   # Dagster fake-star-detector；explicitly False（稀少）
    "aged_empty_mismatch":      1.797681,   # 黑产养号：age>365d 且完全空置
}

# bias = log(n_fake/n_clean) + calibration_offset
# = -0.101570 + (-3.936400) = -4.037970
# 校准偏移使 sigmoid(raw + bias) = 0.5 对应 raw ≈ 3.9，
# 即只有多项强指标同时触发才超过 0.5 分类阈值，大幅提升 Precision。
_BIAS: float = -4.037970


# ---------------------------------------------------------------------------
# 内部评分逻辑
# ---------------------------------------------------------------------------

def _raw_score(features: dict[str, float]) -> float:
    """计算原始对数几率分数（未经 sigmoid）。"""
    return sum(_WEIGHTS.get(f, 0.0) * v for f, v in features.items()) + _BIAS


def _sigmoid(x: float) -> float:
    """标准 sigmoid 函数，数值稳定版本。"""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


# ---------------------------------------------------------------------------
# 公开 API
# ---------------------------------------------------------------------------

def score_account(user_data: dict) -> float:
    """
    对单个账号计算 fake_probability ∈ [0, 1]。

    Parameters
    ----------
    user_data : dict，字段名与 GitHub REST /users/:login 响应一致。
                经 loaders/starscout.py 展开后可直接传入。

    Returns
    -------
    float — 假号概率。越高越可疑。阈值 0.5 对应精度优先配置（P≥0.80）。
    """
    features = extract_features(user_data)
    raw = _raw_score(features)
    return round(_sigmoid(raw), 4)


def score_accounts_batch(users: list[dict]) -> list[float]:
    """
    批量评分（逐条调用 score_account）。

    Parameters
    ----------
    users : 账号 dict 列表

    Returns
    -------
    list[float] — 与输入列表等长的 fake_probability 列表
    """
    return [score_account(u) for u in users]


def explain_account(user_data: dict) -> dict:
    """
    返回账号评分的详细解释（调试用）。

    Returns
    -------
    dict，包含：
      features     : {特征名: {value, weight, contribution}}
      raw_score    : 未经 sigmoid 的原始分数
      fake_probability : sigmoid(raw_score)，∈ [0, 1]
    """
    features = extract_features(user_data)
    raw = _raw_score(features)
    fake_prob = round(_sigmoid(raw), 4)

    feature_details = {
        f: {
            "value":        v,
            "weight":       _WEIGHTS.get(f, 0.0),
            "contribution": _WEIGHTS.get(f, 0.0) * v,
        }
        for f, v in features.items()
    }

    return {
        "features":         feature_details,
        "raw_score":        round(raw, 4),
        "bias":             _BIAS,
        "fake_probability": fake_prob,
    }
