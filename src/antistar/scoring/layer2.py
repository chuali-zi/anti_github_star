"""
antistar.scoring.layer2
========================
项目级聚合分析器（Layer 2），含 PELT 时间序列突变检测。

接收一个 repo 的 stargazers 列表（由 scrapers.github.fetch 返回），
调用 Layer 1 对每个账号评分，聚合出项目级刷星指标。

PELT 实现（纯 numpy/scipy，不依赖 ruptures/sklearn）：
  1. 从 starred_at 字段解析日期，过滤无效值
  2. 按天聚合为日计数序列 daily_counts
  3. 计算 baseline = 中位数；MAD = median(|x - baseline|)
  4. 标记 daily_count > baseline + 3*MAD 的天为突变日
  5. 合并连续突变日为时间窗口，计算每窗口 severity
  6. star_anomaly_score = sum(stars_in_windows) / total_stars_sampled

输出 schema（严格）：
  fake_rate                float ∈ [0, 1]
  effective_stars          float
  total_stars_sampled      int
  account_anomaly_score    float ∈ [0, 1]
  star_anomaly_score       float ∈ [0, 1]
  suspicious_accounts      list[{"login", "fake_prob", "reasons"}]
  suspicious_windows       list[{"start", "end", "severity"}]
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timezone, date
from typing import Optional

import numpy as np


# ---------------------------------------------------------------------------
# Layer 1 imports（由 Agent A 提供，通过 eval/tools/layer1.py 路由）
# ---------------------------------------------------------------------------

def _get_layer1():
    """延迟导入 layer1，支持多路径查找（src 包 或 eval/tools 回退）。"""
    # 优先尝试 src 包路径
    try:
        from antistar.scoring import layer1 as _layer1  # type: ignore
        return _layer1
    except ImportError:
        pass
    # 回退：eval/tools/layer1.py（供开发期使用）
    import sys
    from pathlib import Path
    _eval_tools = Path(__file__).parents[3] / "eval" / "tools"
    if str(_eval_tools) not in sys.path:
        sys.path.insert(0, str(_eval_tools))
    import layer1 as _layer1  # type: ignore
    return _layer1


# ---------------------------------------------------------------------------
# 日期解析工具
# ---------------------------------------------------------------------------

def _parse_date(val: object) -> Optional[date]:
    """解析 ISO 8601 字符串为 date；失败返回 None。"""
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S+00:00",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19], fmt[:len(s[:19])]).date()
        except ValueError:
            continue
    # Try just the date prefix
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# PELT 时间序列突变检测（纯 numpy，无外部 ML 库）
# ---------------------------------------------------------------------------

def _pelt_detect(
    dates: list[date],
    total_stars: int,
) -> tuple[float, list[dict]]:
    """
    基于 MAD 阈值法的突变窗口检测（PELT 精神的轻量实现）。

    算法：
      1. 按天聚合 star 计数 → daily_counts（稀疏，无 star 的天补 0）
      2. baseline = median(daily_counts)
      3. MAD = median(|daily_counts - baseline|)
      4. threshold = baseline + 3 * MAD（至少为 baseline + 2）
      5. 标记超过 threshold 的天
      6. 合并相邻（间隔 ≤ 2 天）突变日为窗口
      7. severity_i = sum(stars in window_i) / total_stars
      8. star_anomaly_score = min(1.0, sum(severity_i))

    Parameters
    ----------
    dates       : starred_at 日期列表（已过滤 None）
    total_stars : 抽样总星数

    Returns
    -------
    (star_anomaly_score, suspicious_windows)
    """
    if not dates or total_stars == 0:
        return 0.0, []

    # 1. 按天聚合
    day_counts: Counter[date] = Counter(dates)
    if not day_counts:
        return 0.0, []

    # 建立完整日期序列（从最早到最晚）
    min_day = min(day_counts)
    max_day = max(day_counts)
    delta_days = (max_day - min_day).days + 1

    # 若时间跨度 < 3 天，无法做有意义的突变检测
    if delta_days < 3:
        # 仍然检查：如果全部 stars 集中在极短时间（< 3 天），本身是强信号
        total_in_range = sum(day_counts.values())
        if total_in_range >= max(3, 0.5 * total_stars):
            severity = total_in_range / total_stars
            from datetime import timedelta
            start_str = min_day.isoformat()
            end_str = max_day.isoformat()
            return min(1.0, severity), [{"start": start_str, "end": end_str, "severity": round(severity, 4)}]
        return 0.0, []

    from datetime import timedelta

    all_days = [min_day + timedelta(days=i) for i in range(delta_days)]
    counts = np.array([day_counts.get(d, 0) for d in all_days], dtype=float)

    # 2. baseline + MAD
    baseline = float(np.median(counts))
    mad = float(np.median(np.abs(counts - baseline)))

    # 3. 动态阈值：至少要超过 baseline + max(2, 3*MAD)
    # 若 MAD=0（大量相同值），用 baseline+2 或 均值+std 作为回退
    if mad < 0.5:
        mean_c = float(np.mean(counts))
        std_c = float(np.std(counts))
        threshold = max(baseline + 2.0, mean_c + 2.0 * std_c) if std_c > 0 else baseline + 3.0
    else:
        threshold = baseline + 3.0 * mad

    # 确保 threshold > 1（过滤只有 1 个 star 的"突变"天）
    threshold = max(threshold, 2.0)

    # 4. 标记突变天
    burst_mask = counts > threshold
    burst_days = [all_days[i] for i in range(delta_days) if burst_mask[i]]

    if not burst_days:
        return 0.0, []

    # 5. 合并间隔 ≤ 2 天的突变窗口
    windows: list[tuple[date, date]] = []
    win_start = burst_days[0]
    win_end = burst_days[0]
    for d in burst_days[1:]:
        if (d - win_end).days <= 2:
            win_end = d
        else:
            windows.append((win_start, win_end))
            win_start = d
            win_end = d
    windows.append((win_start, win_end))

    # 6. 计算每个窗口的 severity（窗口内 stars / total_stars_sampled）
    suspicious_windows: list[dict] = []
    total_burst_stars = 0

    for ws, we in windows:
        stars_in_window = sum(
            day_counts.get(ws + timedelta(days=i), 0)
            for i in range((we - ws).days + 1)
        )
        total_burst_stars += stars_in_window
        severity = stars_in_window / total_stars
        suspicious_windows.append({
            "start": ws.isoformat(),
            "end": we.isoformat(),
            "severity": round(severity, 4),
        })

    # 7. star_anomaly_score
    star_anomaly_score = min(1.0, total_burst_stars / total_stars)

    return round(star_anomaly_score, 4), suspicious_windows


# ---------------------------------------------------------------------------
# 主分析函数
# ---------------------------------------------------------------------------

def analyze_repo(
    starrers: list[dict],
    timestamps: list[str] | None = None,
    top_n_suspicious: int = 5,
    repo_metadata: dict | None = None,
) -> dict:
    """
    对一个 repo 的 stargazer 列表进行聚合分析。

    Parameters
    ----------
    starrers          : GitHub user dict 列表（含 login/followers/bio/created_at 等字段）
    timestamps        : 可选 starred_at ISO 字符串列表（与 starrers 同序）。
                        若 starrers 自身有 starred_at 字段，可忽略此参数。
    top_n_suspicious  : 返回 Top-N 可疑账号数
    repo_metadata     : 可选仓库级别元数据，用于比率信号计算。
                        期望 keys: total_stars (int), total_forks (int), total_watchers (int)。
                        缺失时降级为 ratio_signal=0（不影响 baseline 行为）。

    Returns
    -------
    dict with keys:
        fake_rate              float ∈ [0, 1]
        effective_stars        float
        total_stars_sampled    int
        account_anomaly_score  float ∈ [0, 1]
        star_anomaly_score     float ∈ [0, 1]
        suspicious_accounts    list[{login, fake_prob, reasons}]
        suspicious_windows     list[{start, end, severity}]
        scores                 dict — contains ratio_signal (float ∈ [0, 1])
        evidence               dict — contains fork_star_ratio, watcher_star_ratio
    """
    _empty = {
        "fake_rate": 0.0,
        "effective_stars": 0.0,
        "total_stars_sampled": 0,
        "account_anomaly_score": 0.0,
        "star_anomaly_score": 0.0,
        "suspicious_accounts": [],
        "suspicious_windows": [],
        "scores": {"ratio_signal": 0.0},
        "evidence": {"fork_star_ratio": None, "watcher_star_ratio": None},
    }
    if not starrers:
        return _empty

    layer1 = _get_layer1()

    n = len(starrers)

    # ------------------------------------------------------------------
    # a. Layer 1 批量评分
    # ------------------------------------------------------------------
    fake_probs: list[float] = layer1.score_accounts_batch(starrers)

    # ------------------------------------------------------------------
    # b. effective_stars + fake_rate（账号维度）
    # ------------------------------------------------------------------
    effective_stars = sum(1.0 - p for p in fake_probs)
    account_fake_rate = 1.0 - effective_stars / n

    # ------------------------------------------------------------------
    # c. account_anomaly_score = mean(fake_probs)
    # ------------------------------------------------------------------
    account_anomaly_score = sum(fake_probs) / n if n > 0 else 0.0

    # ------------------------------------------------------------------
    # d. PELT：时间序列突变检测
    # ------------------------------------------------------------------
    # 优先取参数 timestamps，否则从 starrers 自身取 starred_at
    ts_list: list[str | None]
    if timestamps is not None:
        ts_list = list(timestamps)
    else:
        ts_list = [s.get("starred_at") for s in starrers]

    parsed_dates: list[date] = []
    for ts in ts_list:
        d = _parse_date(ts)
        if d is not None:
            parsed_dates.append(d)

    star_anomaly_score, suspicious_windows = _pelt_detect(parsed_dates, n)

    # ------------------------------------------------------------------
    # e. 比率信号（repo_metadata 提供时）
    #    fork/star 真实仓库 15-25% vs 操控 <5%
    #    watcher/star 真实仓库 2-5%  vs 操控 <0.1%
    # ------------------------------------------------------------------
    fork_star_ratio: Optional[float] = None
    watcher_star_ratio: Optional[float] = None
    ratio_signal: float = 0.0

    if repo_metadata is not None and repo_metadata.get("total_stars", 0) > 0:
        total_stars_repo = repo_metadata["total_stars"]
        total_forks = repo_metadata.get("total_forks", 0)
        total_watchers = repo_metadata.get("total_watchers", 0)

        fork_star_ratio = total_forks / total_stars_repo
        watcher_star_ratio = total_watchers / total_stars_repo

        # 比率显著低于正常范围 → 加 fake 信号（各贡献 0-0.5，合计上限 1.0）
        _ratio_contrib = 0.0
        if fork_star_ratio < 0.05:
            _ratio_contrib += min(1.0, (0.05 - fork_star_ratio) / 0.05) * 0.5
        if watcher_star_ratio < 0.005:
            _ratio_contrib += min(1.0, (0.005 - watcher_star_ratio) / 0.005) * 0.5
        ratio_signal = min(1.0, _ratio_contrib)

    # ------------------------------------------------------------------
    # f. fake_rate 融合（v0.3 关键修复，参见 docs/_research_W3_blackmarket.log）
    #
    # ratio_signal 充当 "viral 真伪 gate"：
    #   - fork/star 与 watcher/star 健康 (ratio_signal ≈ 0) → 真实 viral，star
    #     时序突变 (star_anomaly) 不应 boost fake_rate（否则 facebook/react、
    #     expressjs/express 这类爆款会被误判为 fake）
    #   - fork/star 与 watcher/star 异常 (ratio_signal > 0.05) → 仓库可疑，
    #     account + star + ratio 三路加权得到更稳健的 fake_rate
    # ------------------------------------------------------------------
    GATE_THRESHOLD = 0.05  # ratio_signal 阈值：超过即视为结构性可疑
    if ratio_signal > GATE_THRESHOLD:
        # 异常仓库：三路加权融合
        fake_rate = (
            0.6 * account_fake_rate
            + 0.2 * star_anomaly_score
            + 0.2 * ratio_signal
        )
    else:
        # 健康仓库（fork/star、watcher/star 都在正常范围）：只信账号维度
        # star_anomaly 不再上调 fake_rate，避免误伤真 viral launch
        fake_rate = account_fake_rate
    fake_rate = max(0.0, min(1.0, fake_rate))

    # ------------------------------------------------------------------
    # g. suspicious_accounts：Top-N（按 fake_prob 倒序）+ reasons
    # ------------------------------------------------------------------
    indexed = sorted(
        enumerate(fake_probs), key=lambda x: x[1], reverse=True
    )[:top_n_suspicious]

    suspicious_accounts: list[dict] = []
    for idx, prob in indexed:
        acc = starrers[idx]
        # 取 explain_account 贡献最大的特征（contribution > 0，取前 3）
        try:
            explanation = layer1.explain_account(acc)
            features_info = explanation.get("features", {})
            reasons = [
                fname
                for fname, fdata in sorted(
                    features_info.items(),
                    key=lambda kv: kv[1].get("contribution", 0),
                    reverse=True,
                )
                if fdata.get("contribution", 0) > 0
            ][:3]
        except Exception:
            reasons = []

        login = acc.get("actor_login") or acc.get("login") or "unknown"
        suspicious_accounts.append({
            "login": login,
            "fake_prob": round(prob, 4),
            "reasons": reasons,
        })

    # ------------------------------------------------------------------
    # 组装输出
    # ------------------------------------------------------------------
    return {
        "fake_rate": round(fake_rate, 4),
        "effective_stars": round(effective_stars, 4),
        "total_stars_sampled": n,
        "account_anomaly_score": round(account_anomaly_score, 4),
        "star_anomaly_score": star_anomaly_score,
        "suspicious_accounts": suspicious_accounts,
        "suspicious_windows": suspicious_windows,
        "scores": {
            "ratio_signal": round(ratio_signal, 4),
        },
        "evidence": {
            "fork_star_ratio": round(fork_star_ratio, 4) if fork_star_ratio is not None else None,
            "watcher_star_ratio": round(watcher_star_ratio, 4) if watcher_star_ratio is not None else None,
        },
    }
