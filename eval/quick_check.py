"""
quick_check.py
==============
antistar 快速验收主入口。

用法：
  python eval/quick_check.py                    # 跑 Test A + B
  python eval/quick_check.py --tests A          # 只跑 Test A（无 API）
  python eval/quick_check.py --tests B          # 只跑 Test B
  python eval/quick_check.py --no-cache         # 强制重抓 GitHub API
  python eval/quick_check.py --seed 42          # 指定随机种子
  python eval/quick_check.py --output report.md # 指定报告输出路径

退出码：
  0 = 所有运行的测试均 PASS
  1 = 任意测试 FAIL 或运行时出错

依赖：pandas, numpy, scipy, requests, python-dotenv
无 LLM 依赖（不 import openai / anthropic / langchain）
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
from dotenv import load_dotenv

# 修复 Windows 控制台 gbk 编码问题——让 ✓/✗ 等 Unicode 字符能正常打印到 stdout
# 报告归档写文件用 utf-8 没问题，只是 stdout 打印需要这个补丁
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass

# 确保 eval/ 目录在 sys.path 中（无论从哪里运行）
_EVAL_DIR = Path(__file__).parent
if str(_EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(_EVAL_DIR))

load_dotenv(dotenv_path=_EVAL_DIR / ".env")

# ---------------------------------------------------------------------------
# 内部导入（在 sys.path 修正后）
# ---------------------------------------------------------------------------

from loaders import starscout  # noqa: E402
from scrapers import github_stargazers  # noqa: E402
from tools import layer1, layer2  # noqa: E402
from reporters import quick_report  # noqa: E402


# ---------------------------------------------------------------------------
# 指标计算工具
# ---------------------------------------------------------------------------

def _roc_auc(labels: list[int], scores: list[float]) -> float:
    """简单 ROC AUC 计算（无 sklearn 依赖，O(n log n)）。"""
    n = len(labels)
    if n == 0:
        return 0.5
    pairs = sorted(zip(scores, labels), reverse=True)
    n_pos = sum(labels)
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5

    tp = 0
    fp = 0
    auc = 0.0
    prev_fp = 0
    prev_tp = 0
    prev_score = None

    for score, label in pairs:
        if prev_score is not None and score != prev_score:
            auc += (fp - prev_fp) * (tp + prev_tp) / 2
            prev_fp = fp
            prev_tp = tp
        if label == 1:
            tp += 1
        else:
            fp += 1
        prev_score = score

    auc += (fp - prev_fp) * (tp + prev_tp) / 2
    auc /= n_pos * n_neg
    return auc


def _precision_recall_f1(
    labels: list[int], scores: list[float], threshold: float = 0.5
) -> tuple[float, float, float]:
    """在给定阈值下计算 Precision / Recall / F1。"""
    tp = fp = fn = 0
    for label, score in zip(labels, scores):
        pred = 1 if score >= threshold else 0
        if pred == 1 and label == 1:
            tp += 1
        elif pred == 1 and label == 0:
            fp += 1
        elif pred == 0 and label == 1:
            fn += 1
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
    return prec, rec, f1


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    if n % 2 == 0:
        return (s[n // 2 - 1] + s[n // 2]) / 2
    return s[n // 2]


def _mann_whitney_u_pvalue(group_a: list[float], group_b: list[float]) -> float:
    """Mann-Whitney U 检验 p 值（双侧）。使用 scipy.stats.mannwhitneyu。"""
    try:
        from scipy import stats
        if len(group_a) < 2 or len(group_b) < 2:
            return 1.0
        _, p = stats.mannwhitneyu(group_a, group_b, alternative="two-sided")
        return float(p)
    except Exception:
        return 1.0


# ---------------------------------------------------------------------------
# Test A：账号级
# ---------------------------------------------------------------------------

def run_test_a(seed: int, n_fake: int = 100, n_clean: int = 100) -> dict:
    """
    Test A — Layer 1 账号级评分，无 API 调用。

    流程：
      1. sample_accounts(n_fake, n_clean, seed) → 200 个账号 + 标签
      2. 对每个账号调用 layer1.score_account → fake_prob
      3. 计算 AUC / P@0.5 / R@0.5 / F1

    通过门槛：AUC >= 0.75, Precision >= 0.80, Recall >= 0.60
    """
    print("\n[Test A] 开始：Layer 1 账号级评分")
    t0 = time.time()

    df = starscout.sample_accounts(n_fake=n_fake, n_clean=n_clean, seed=seed)
    accounts = df.to_dict(orient="records")
    labels = [int(row["label"]) for row in accounts]

    print(f"[Test A] 对 {len(accounts)} 个账号评分 ...")
    scores = layer1.score_accounts_batch(accounts)

    auc = _roc_auc(labels, scores)
    prec, rec, f1 = _precision_recall_f1(labels, scores, threshold=0.5)

    fake_scores = [s for s, l in zip(scores, labels) if l == 1]
    clean_scores = [s for s, l in zip(scores, labels) if l == 0]
    med_fake = _median(fake_scores)
    med_clean = _median(clean_scores)

    elapsed = time.time() - t0

    # 判定
    a_pass = (auc >= 0.75) and (prec >= 0.80) and (rec >= 0.60)

    metrics = {
        "auc": round(auc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "median_fake": round(med_fake, 4),
        "median_clean": round(med_clean, 4),
        "n_fake": sum(1 for l in labels if l == 1),
        "n_clean": sum(1 for l in labels if l == 0),
        "pass": a_pass,
        "elapsed": round(elapsed, 2),
    }

    status = "PASS" if a_pass else "FAIL"
    print(f"[Test A] {status}: AUC={auc:.3f}, P={prec:.2f}, R={rec:.2f}, F1={f1:.2f}  ({elapsed:.1f}s)")
    if auc > 0.95:
        print("[Test A] ⚠️  AUC > 0.95，可能在重审 StarScout 判决（算法循环风险）")
        print("           详见 docs/quick-acceptance.md § 9")
    return metrics


# ---------------------------------------------------------------------------
# Test B：项目级
# ---------------------------------------------------------------------------

def run_test_b(
    seed: int,
    n_fake: int = 20,
    n_clean: int = 20,
    use_cache: bool = True,
    starrers_limit: int = 200,
) -> dict:
    """
    Test B — Layer 1 + Layer 2 端到端，需要 GITHUB_TOKEN。

    流程：
      1. sample_repos(n_fake, n_clean, seed) → 40 个 repo + 标签
      2. 对每个 repo：fetch stargazers → layer2.analyze_repo → fake_rate
      3. 汇总 AUC / 中位数差 / MWU p-value

    通过门槛：AUC >= 0.70, 中位数差 >= 0.20, MWU p < 0.05
    """
    print("\n[Test B] 开始：Layer 2 项目级端到端")
    t0 = time.time()

    df = starscout.sample_repos(n_fake=n_fake, n_clean=n_clean, seed=seed)
    repos = df.to_dict(orient="records")

    fake_rates: list[float] = []
    labels: list[int] = []
    api_calls = 0
    cache_hits = 0
    total = len(repos)

    for i, repo in enumerate(repos, 1):
        repo_name = str(repo["repo_name"])
        label = int(repo["label"])
        labels.append(label)

        print(f"[Test B] ({i}/{total}) {repo_name} ...")

        # 分层抽样抓取（fetch_stratified 内部已含缓存逻辑）
        try:
            starrers = github_stargazers.fetch_stratified(
                repo_name,
                n_early=100,
                n_recent=100,   # was 50, now 100 (compensate dropped random layer)
                n_random=0,     # was 50, now 0 (default skip; cursor blowup risk)
                use_cache=use_cache,
            )
            api_calls += 1
        except RuntimeError as e:
            print(f"  [WARN] 跳过 {repo_name}: {e}")
            fake_rates.append(None)  # skipped repos 不计入指标
            continue
        except Exception as e:
            print(f"  [WARN] 抓取失败 {repo_name}: {e}")
            fake_rates.append(None)
            continue

        # v0.3: 抓 repo metadata（fork/star、watcher/star 比率），让 ratio_signal gate 生效
        # 否则 Test B 全走 else 分支只用 account_fake_rate（star_anomaly 不再 boost）
        try:
            repo_metadata = github_stargazers.fetch_repo_metadata(repo_name, use_cache=use_cache)
            api_calls += 1
        except Exception as e:
            print(f"  [WARN] 抓 metadata 失败 {repo_name}: {e}（继续，ratio_signal=0）")
            repo_metadata = None

        result = layer2.analyze_repo(starrers, repo_metadata=repo_metadata)
        fake_rates.append(result["fake_rate"])
        print(f"  fake_rate={result['fake_rate']:.3f}  (label={'fake' if label == 1 else 'clean'})")

    # 过滤被 skip 的 repos（NOT_FOUND / 抓取失败）—— 不计入 metric
    n_skipped = sum(1 for r in fake_rates if r is None)
    valid_pairs = [(r, l) for r, l in zip(fake_rates, labels) if r is not None]
    fake_rates_v = [r for r, _ in valid_pairs]
    labels_v = [l for _, l in valid_pairs]
    n_skipped_fake = sum(1 for r, l in zip(fake_rates, labels) if r is None and l == 1)
    n_skipped_clean = sum(1 for r, l in zip(fake_rates, labels) if r is None and l == 0)

    if n_skipped > 0:
        print(f"[Test B] 跳过 {n_skipped} 个 repos（{n_skipped_fake} fake + {n_skipped_clean} clean），不计入指标")
        print(f"[Test B] 有效样本：{sum(l for l in labels_v)} fake + {sum(1 for l in labels_v if l == 0)} clean")

    if len(fake_rates_v) < 4:
        print("[Test B] 有效样本不足（< 4），跳过指标计算")
        return {
            "auc": 0.0, "median_fake": 0.0, "median_clean": 0.0,
            "median_diff": 0.0, "mwu_pvalue": 1.0,
            "n_fake": 0, "n_clean": 0,
            "n_skipped_fake": n_skipped_fake, "n_skipped_clean": n_skipped_clean,
            "api_calls": api_calls, "cache_hit_rate": 0.0,
            "pass": False, "elapsed": round(time.time() - t0, 2),
        }

    # 用有效样本算 metric
    fake_rates = fake_rates_v
    labels = labels_v

    auc = _roc_auc(labels, fake_rates)

    fake_group = [r for r, l in zip(fake_rates, labels) if l == 1]
    clean_group = [r for r, l in zip(fake_rates, labels) if l == 0]
    med_fake = _median(fake_group)
    med_clean = _median(clean_group)
    med_diff = med_fake - med_clean
    p_val = _mann_whitney_u_pvalue(fake_group, clean_group)

    elapsed = time.time() - t0
    cache_hit_rate = cache_hits / total if total > 0 else 0.0

    b_pass = (auc >= 0.70) and (med_diff >= 0.20) and (p_val < 0.05)

    metrics = {
        "auc": round(auc, 4),
        "median_fake": round(med_fake, 4),
        "median_clean": round(med_clean, 4),
        "median_diff": round(med_diff, 4),
        "mwu_pvalue": round(p_val, 6),
        "n_fake": sum(1 for l in labels if l == 1),
        "n_clean": sum(1 for l in labels if l == 0),
        "api_calls": api_calls,
        "cache_hit_rate": cache_hit_rate,
        "pass": b_pass,
        "elapsed": round(elapsed, 2),
    }

    status = "PASS" if b_pass else "FAIL"
    print(
        f"[Test B] {status}: AUC={auc:.3f}, "
        f"median_diff={med_diff:.2f}, MWU_p={p_val:.2e}  ({elapsed:.1f}s)"
    )
    if auc > 0.95:
        print("[Test B] ⚠️  AUC > 0.95，可能在重审 StarScout 判决（算法循环风险）")
    return metrics


# ---------------------------------------------------------------------------
# 主函数
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="antistar 快速验收脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--tests",
        choices=["A", "B", "both"],
        default="both",
        help="运行哪些测试（默认 both）",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="随机种子（默认 42）",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="强制重新抓取 GitHub API（忽略 SQLite 缓存）",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="报告输出路径（默认自动归档到 eval/quick_check_reports/）",
    )
    parser.add_argument(
        "--n-fake-accounts",
        type=int,
        default=100,
        help="Test A 抽取假号数（默认 100）",
    )
    parser.add_argument(
        "--n-clean-accounts",
        type=int,
        default=100,
        help="Test A 抽取正常账号数（默认 100）",
    )
    parser.add_argument(
        "--n-fake-repos",
        type=int,
        default=60,
        help="Test B 抽取假 repo 数（默认 60，oversample 因 StarScout 标的 fake repos ~95%% 已被 GitHub 删除）",
    )
    parser.add_argument(
        "--n-clean-repos",
        type=int,
        default=20,
        help="Test B 抽取正常 repo 数（默认 20）",
    )

    args = parser.parse_args()

    run_a = args.tests in ("A", "both")
    run_b = args.tests in ("B", "both")
    use_cache = not args.no_cache

    print(f"\n{'=' * 60}")
    print(f"ANTISTAR 快速验收  seed={args.seed}  tests={args.tests}")
    print(f"{'=' * 60}")

    metrics_a: Optional[dict] = None
    metrics_b: Optional[dict] = None
    elapsed_a = 0.0
    elapsed_b = 0.0

    # --- Test A ---
    if run_a:
        try:
            metrics_a = run_test_a(
                seed=args.seed,
                n_fake=args.n_fake_accounts,
                n_clean=args.n_clean_accounts,
            )
            elapsed_a = metrics_a.get("elapsed", 0.0)
        except FileNotFoundError as e:
            print(f"\n[FATAL] StarScout 数据缺失：{e}")
            print("请先 clone StarScout 仓库，或检查 STARSCOUT_ROOT 环境变量。")
            return 1
        except Exception as e:
            print(f"\n[FATAL] Test A 失败：{e}")
            return 1

    # --- Test B ---
    if run_b:
        try:
            metrics_b = run_test_b(
                seed=args.seed,
                n_fake=args.n_fake_repos,
                n_clean=args.n_clean_repos,
                use_cache=use_cache,
            )
            elapsed_b = metrics_b.get("elapsed", 0.0)
        except FileNotFoundError as e:
            print(f"\n[FATAL] StarScout 数据缺失：{e}")
            return 1
        except RuntimeError as e:
            print(f"\n[SKIP-NOT-PASS] Test B 因配置缺失被跳过：{e}")
            print("[SKIP-NOT-PASS] 未配 GITHUB_TOKEN 不算 PASS；退出码 2 表示存在跳过项。")
            metrics_b = {
                "skipped": True,
                "pass": False,
                "skip_reason": str(e),
                "elapsed": 0.0,
            }
        except Exception as e:
            print(f"\n[FATAL] Test B 失败：{e}")
            return 1

    # --- 生成报告 ---
    report_text = quick_report.build_report(
        test_a=metrics_a,
        test_b=metrics_b,
        seed=args.seed,
        elapsed_a=elapsed_a,
        elapsed_b=elapsed_b,
    )

    print("\n" + report_text)

    # --- 归档 ---
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_text, encoding="utf-8")
        print(f"\n报告已保存：{out_path}")
    else:
        archived = quick_report.save_report(report_text)
        print(f"\n报告已归档：{archived}")

    # --- 退出码 ---
    # 0 = 全部 PASS
    # 1 = 任意 FAIL
    # 2 = 有测试被跳过（如 Token 缺失），不能视为真 PASS
    test_b_skipped = metrics_b is not None and metrics_b.get("skipped", False)
    a_failed = metrics_a is not None and not metrics_a.get("pass", False)
    b_failed = (
        metrics_b is not None
        and not test_b_skipped
        and not metrics_b.get("pass", False)
    )
    if a_failed or b_failed:
        return 1
    if test_b_skipped:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
