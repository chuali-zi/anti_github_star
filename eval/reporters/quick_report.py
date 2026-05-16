"""
reporters/quick_report.py
==========================
生成快速验收 Markdown 报告，格式参考 docs/quick-acceptance.md § 4。

职责：
  - 接收 Test A / Test B 的指标 dict
  - 读取 quick_check_reports/ 历史报告（最近 3 次）
  - 生成格式化报告字符串
  - 归档到 eval/quick_check_reports/YYYY-MM-DD-HHMM.md

不依赖 LLM，纯字符串拼接。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

# 报告归档目录（相对于 eval/）
REPORTS_DIR = Path(__file__).parent.parent / "quick_check_reports"


# ---------------------------------------------------------------------------
# 指标格式化
# ---------------------------------------------------------------------------

def _pass_fail(value: float, threshold: float, op: str = ">=") -> str:
    """返回 '✓' 或 '✗'，并附通过条件。"""
    if op == ">=":
        ok = value >= threshold
        cond = f">= {threshold}"
    elif op == "<":
        ok = value < threshold
        cond = f"< {threshold}"
    else:
        ok = False
        cond = f"{op} {threshold}"
    mark = "PASS" if ok else "FAIL"
    return f"{mark} ({cond})"


def _fmt(value: float, decimals: int = 4) -> str:
    return f"{value:.{decimals}f}"


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def build_report(
    test_a: Optional[dict],
    test_b: Optional[dict],
    seed: int,
    elapsed_a: float = 0.0,
    elapsed_b: float = 0.0,
) -> str:
    """
    生成完整报告字符串。

    Parameters
    ----------
    test_a : Test A 指标 dict（None = 未运行）
        keys: auc, precision, recall, f1, median_fake, median_clean, n_fake, n_clean
    test_b : Test B 指标 dict（None = 未运行）
        keys: auc, median_fake, median_clean, median_diff, mwu_pvalue, n_fake, n_clean,
              api_calls, cache_hit_rate
    seed   : 随机种子
    elapsed_a, elapsed_b : 耗时（秒）
    """
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines: list[str] = []

    lines.append("=" * 60)
    lines.append("ANTISTAR 快速验收 v0.1")
    lines.append(f"日期：{now_str}")
    lines.append("基于 StarScout 250101 数据集")
    lines.append(f"随机种子：{seed}")
    lines.append("=" * 60)
    lines.append("")

    # --- Test A ---
    if test_a is not None:
        lines.append("[A] Layer 1 账号级（纯本地，无 API）")
        n_fake = test_a.get("n_fake", "?")
        n_clean = test_a.get("n_clean", "?")
        lines.append(f"  样本：{n_fake} fake + {n_clean} clean")
        lines.append(f"  耗时：{elapsed_a:.1f}s")
        lines.append("")

        auc = test_a.get("auc", 0.0)
        prec = test_a.get("precision", 0.0)
        rec = test_a.get("recall", 0.0)
        f1 = test_a.get("f1", 0.0)
        med_fake = test_a.get("median_fake", 0.0)
        med_clean = test_a.get("median_clean", 0.0)

        a_auc_ok = auc >= 0.75
        a_prec_ok = prec >= 0.80
        a_rec_ok = rec >= 0.60
        a_pass = a_auc_ok and a_prec_ok and a_rec_ok

        lines.append("  结果：")
        lines.append(f"    AUC               = {_fmt(auc, 3)}   {_pass_fail(auc, 0.75)}")
        lines.append(f"    Precision @ 0.5   = {_fmt(prec, 2)}    {_pass_fail(prec, 0.80)}")
        lines.append(f"    Recall @ 0.5      = {_fmt(rec, 2)}    {_pass_fail(rec, 0.60)}")
        lines.append(f"    F1                = {_fmt(f1, 2)}")
        lines.append("")
        lines.append("  分布：")
        lines.append(f"    fake  组 fake_prob 中位数  = {_fmt(med_fake, 2)}")
        lines.append(f"    clean 组 fake_prob 中位数  = {_fmt(med_clean, 2)}")
        lines.append("")
        verdict_a = "PASS" if a_pass else "FAIL"
        lines.append(f"  判定：{'✓' if a_pass else '✗'} {verdict_a}")
        lines.append("")
    else:
        lines.append("[A] Layer 1 账号级  — 未运行")
        lines.append("")
        a_pass = None
        verdict_a = "SKIP"

    # --- Test B ---
    if test_b is not None:
        lines.append("[B] Layer 2 项目级（含 GitHub API）")
        n_fake = test_b.get("n_fake", "?")
        n_clean = test_b.get("n_clean", "?")
        api_calls = test_b.get("api_calls", "?")
        cache_hit = test_b.get("cache_hit_rate", 0.0)
        lines.append(f"  样本：{n_fake} fake_repos + {n_clean} sample_repos")
        lines.append(f"  耗时：{elapsed_b:.1f}s")
        lines.append(f"  API 用量：{api_calls} GraphQL calls")
        lines.append(f"  缓存命中率：{cache_hit:.0%}")
        lines.append("")

        auc = test_b.get("auc", 0.0)
        med_fake = test_b.get("median_fake", 0.0)
        med_clean = test_b.get("median_clean", 0.0)
        med_diff = test_b.get("median_diff", 0.0)
        p_val = test_b.get("mwu_pvalue", 1.0)

        b_auc_ok = auc >= 0.70
        b_diff_ok = med_diff >= 0.20
        b_pval_ok = p_val < 0.05
        b_pass = b_auc_ok and b_diff_ok and b_pval_ok

        lines.append("  结果：")
        lines.append(f"    AUC                          = {_fmt(auc, 3)}   {_pass_fail(auc, 0.70)}")
        lines.append(f"    fake 组 fake_rate 中位数      = {_fmt(med_fake, 2)}")
        lines.append(f"    clean 组 fake_rate 中位数     = {_fmt(med_clean, 2)}")
        lines.append(f"    中位数差                      = {_fmt(med_diff, 2)}    {_pass_fail(med_diff, 0.20)}")
        lines.append(f"    Mann-Whitney U p             = {p_val:.2e}  {_pass_fail(p_val, 0.05, '<')}")
        lines.append("")
        verdict_b = "PASS" if b_pass else "FAIL"
        lines.append(f"  判定：{'✓' if b_pass else '✗'} {verdict_b}")
        lines.append("")
    else:
        lines.append("[B] Layer 2 项目级  — 未运行（需要 GITHUB_TOKEN）")
        lines.append("")
        b_pass = None
        verdict_b = "SKIP"

    # --- 历史对比 ---
    history = _load_history(n=3)
    if history:
        lines.append("历史对比（前 3 次）：")
        for h in history:
            lines.append(f"  {h}")
        lines.append("")

    # --- 整体判定 ---
    lines.append("=" * 60)
    if a_pass is None and b_pass is None:
        overall = "SKIP"
        overall_mark = "-"
    elif (a_pass is False) or (b_pass is False):
        overall = "FAIL"
        overall_mark = "✗"
    else:
        overall = "PASS"
        overall_mark = "✓"

    lines.append(f"整体：{overall_mark} {overall}")
    if overall == "PASS":
        lines.append("建议：可进入完整验收流程（docs/test-plan.md）")
    elif overall == "FAIL":
        lines.append("建议：检查 FAIL 指标，调整 tools/layer1.py 权重后重跑")
    lines.append("=" * 60)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 历史报告读取
# ---------------------------------------------------------------------------

def _load_history(n: int = 3) -> list[str]:
    """
    扫描 quick_check_reports/ 目录，读最近 n 份报告的摘要行。

    摘要格式（从报告中解析）：
      YYYY-MM-DD HH:MM: A AUC=X.XX / B AUC=X.XX
    """
    if not REPORTS_DIR.exists():
        return []

    report_files = sorted(REPORTS_DIR.glob("*.md"), reverse=True)[:n]
    summaries: list[str] = []

    for path in report_files:
        try:
            text = path.read_text(encoding="utf-8")
            # 提取日期（从文件名 YYYY-MM-DD-HHMM.md）
            date_match = re.search(r"(\d{4}-\d{2}-\d{2}-\d{4})", path.name)
            date_str = date_match.group(1)[:10] if date_match else path.stem[:10]

            # 提取 AUC 值
            a_auc = _extract_auc(text, "A")
            b_auc = _extract_auc(text, "B")

            parts = [date_str]
            if a_auc is not None:
                parts.append(f"A AUC={a_auc:.2f}")
            if b_auc is not None:
                parts.append(f"B AUC={b_auc:.2f}")
            summaries.append(": ".join([date_str, " / ".join(parts[1:])]) if len(parts) > 1 else date_str)
        except Exception:
            continue

    return summaries


def _extract_auc(text: str, test: str) -> Optional[float]:
    """从报告文本中提取 Test A 或 B 的 AUC 值。"""
    # 匹配 "AUC               = 0.823" 或 "AUC = 0.823"
    pattern = rf"\[{test}\].*?AUC\s*=\s*([0-9.]+)"
    m = re.search(pattern, text, re.DOTALL)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return None


# ---------------------------------------------------------------------------
# 归档
# ---------------------------------------------------------------------------

def save_report(report_text: str) -> Path:
    """
    将报告写入 quick_check_reports/YYYY-MM-DD-HHMM.md。

    自动创建目录。返回写入路径。
    """
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    out_path = REPORTS_DIR / f"{timestamp}.md"
    out_path.write_text(report_text, encoding="utf-8")
    return out_path
