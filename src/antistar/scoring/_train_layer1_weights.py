"""
_train_layer1_weights.py
========================
离线训练脚本（开发期跑一次，得到权重硬编码到 layer1.py）。

用法：
  cd D:\\projects2\\antistar
  python src/antistar/scoring/_train_layer1_weights.py

输出：
  - 打印 _WEIGHTS dict 和 _BIAS，可复制到 layer1.py
  - 在训练样本上评估 Precision / Recall / AUC

依赖：pandas, numpy（无 sklearn / torch / tf）
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

# 确保 eval/ 和 src/ 都在 sys.path
_REPO_ROOT = Path(__file__).parent.parent.parent.parent
_EVAL_DIR = _REPO_ROOT / "eval"
_SRC_DIR = _REPO_ROOT / "src"
for _p in [str(_EVAL_DIR), str(_SRC_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np
import pandas as pd

from loaders.starscout import sample_accounts
from antistar.features.account import extract_features


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
N_TRAIN = 10_000        # 每类训练样本数
TRAIN_SEED = 999        # 训练集随机种子（与 quick_check 默认 seed=42 不重叠）
EVAL_SEED = 42          # 评估集随机种子（与 quick_check 默认一致）
N_EVAL = 100            # 评估集每类样本数
THRESHOLD = 0.5         # 分类阈值
# 校准偏移：使 sigmoid 在阈值 0.5 处对应的原始分数
# 与 P>=0.80, R>=0.60 对齐（在 N=2000+2000 大样本上校准得到）
CALIBRATION_OFFSET = -3.9364


# ---------------------------------------------------------------------------
# Laplace 平滑 log-odds 训练
# ---------------------------------------------------------------------------

def train(n_fake: int = N_TRAIN, n_clean: int = N_TRAIN, seed: int = TRAIN_SEED) -> tuple[dict[str, float], float]:
    """
    从 StarScout 250101 训练 Naive Bayes log-odds 权重。

    算法：
      对每个特征 f：
        p_fake  = (count(f=1 | fake)  + 1) / (n_fake  + 2)   # Laplace 平滑
        p_clean = (count(f=1 | clean) + 1) / (n_clean + 2)
        weight[f] = log(p_fake / p_clean)
      bias = log(n_fake / n_clean) + calibration_offset

    Parameters
    ----------
    n_fake  : 假号训练样本数（实际数量受数据集大小限制）
    n_clean : 真号训练样本数
    seed    : 随机种子

    Returns
    -------
    (weights, bias)
    """
    print(f"[train] 加载训练数据 (n_fake={n_fake}, n_clean={n_clean}, seed={seed})...")
    df = sample_accounts(n_fake=n_fake, n_clean=n_clean, seed=seed)
    fake_df  = df[df["label"] == 1]
    clean_df = df[df["label"] == 0]
    n_f = len(fake_df)
    n_c = len(clean_df)
    print(f"[train] 实际训练样本：fake={n_f}, clean={n_c}")

    fake_records  = fake_df.to_dict(orient="records")
    clean_records = clean_df.to_dict(orient="records")

    fake_feats  = [extract_features(r) for r in fake_records]
    clean_feats = [extract_features(r) for r in clean_records]

    feature_names = list(fake_feats[0].keys())

    weights: dict[str, float] = {}
    print()
    print(f"{'Feature':<35} {'p_fake':>8} {'p_clean':>8} {'log-odds':>10}")
    print("-" * 65)
    for fname in feature_names:
        fake_sum  = sum(1 for f in fake_feats  if f[fname] == 1.0)
        clean_sum = sum(1 for f in clean_feats if f[fname] == 1.0)
        p_fake  = (fake_sum  + 1) / (n_f + 2)
        p_clean = (clean_sum + 1) / (n_c + 2)
        lo = math.log(p_fake / p_clean)
        weights[fname] = lo
        print(f"  {fname:<33} {p_fake:>8.4f} {p_clean:>8.4f} {lo:>+10.4f}")

    # bias = log prior + calibration offset
    bias_raw = math.log(n_f / n_c)
    bias = bias_raw + CALIBRATION_OFFSET
    print()
    print(f"[train] bias_raw (log n_fake/n_clean) = {bias_raw:.6f}")
    print(f"[train] calibration_offset            = {CALIBRATION_OFFSET:.6f}")
    print(f"[train] _BIAS (final)                 = {bias:.6f}")

    return weights, bias


# ---------------------------------------------------------------------------
# 评估
# ---------------------------------------------------------------------------

def evaluate(
    weights: dict[str, float],
    bias: float,
    n_fake: int = N_EVAL,
    n_clean: int = N_EVAL,
    seed: int = EVAL_SEED,
    threshold: float = THRESHOLD,
) -> dict:
    """
    在评估集上计算 AUC / Precision / Recall / F1。

    使用与 quick_check.py Test A 完全相同的 seed/n 默认值，
    确保跑出来的数字和 quick_check 一致。
    """
    print(f"\n[eval] 加载评估数据 (n_fake={n_fake}, n_clean={n_clean}, seed={seed})...")
    df = sample_accounts(n_fake=n_fake, n_clean=n_clean, seed=seed)
    records = df.to_dict(orient="records")
    labels  = [int(r["label"]) for r in records]

    scores: list[float] = []
    for row in records:
        feat = extract_features(row)
        raw = sum(weights.get(f, 0.0) * v for f, v in feat.items()) + bias
        scores.append(1.0 / (1.0 + math.exp(-raw)))

    # AUC (O(n log n), 无 sklearn)
    pairs = sorted(zip(scores, labels), reverse=True)
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    tp = fp = auc = prev_fp = prev_tp = 0
    prev_s = None
    for s, l in pairs:
        if prev_s is not None and s != prev_s:
            auc += (fp - prev_fp) * (tp + prev_tp) / 2
            prev_fp, prev_tp = fp, tp
        if l == 1:
            tp += 1
        else:
            fp += 1
        prev_s = s
    auc += (fp - prev_fp) * (tp + prev_tp) / 2
    auc /= n_pos * n_neg

    # Precision / Recall / F1 at threshold
    tp2 = fp2 = fn2 = 0
    for l, s in zip(labels, scores):
        pred = 1 if s >= threshold else 0
        if pred == 1 and l == 1:
            tp2 += 1
        elif pred == 1 and l == 0:
            fp2 += 1
        elif pred == 0 and l == 1:
            fn2 += 1
    prec = tp2 / (tp2 + fp2) if (tp2 + fp2) > 0 else 0.0
    rec  = tp2 / (tp2 + fn2) if (tp2 + fn2) > 0 else 0.0
    f1   = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0

    a_pass = auc >= 0.75 and prec >= 0.80 and rec >= 0.60
    status = "PASS" if a_pass else "FAIL"

    print(f"[eval] AUC={auc:.4f}  P={prec:.4f}  R={rec:.4f}  F1={f1:.4f}  → {status}")
    print(f"       tp={tp2}  fp={fp2}  fn={fn2}  n_fake={n_pos}  n_clean={n_neg}")

    return {
        "auc": round(auc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp2, "fp": fp2, "fn": fn2,
        "pass": a_pass,
    }


# ---------------------------------------------------------------------------
# 输出可复制的代码片段
# ---------------------------------------------------------------------------

def print_code(weights: dict[str, float], bias: float) -> None:
    """打印可直接复制到 layer1.py 的 _WEIGHTS / _BIAS 定义。"""
    print()
    print("=" * 70)
    print("# 复制以下内容到 src/antistar/scoring/layer1.py")
    print("=" * 70)
    print()
    print("_WEIGHTS: dict[str, float] = {")
    for k, v in weights.items():
        print(f"    {k!r}: {v:.6f},")
    print("}")
    print(f"_BIAS: float = {bias:.6f}")
    print()


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 70)
    print("Layer 1 权重训练脚本")
    print(f"训练集：N={N_TRAIN}+{N_TRAIN}，seed={TRAIN_SEED}")
    print(f"评估集：N={N_EVAL}+{N_EVAL}，seed={EVAL_SEED}")
    print("=" * 70)

    weights, bias = train()
    metrics = evaluate(weights, bias)
    print_code(weights, bias)

    print()
    print("=" * 70)
    print("训练完成。将上方 _WEIGHTS / _BIAS 复制到 layer1.py 后重跑 quick_check.py")
    print("=" * 70)

    sys.exit(0 if metrics["pass"] else 1)
