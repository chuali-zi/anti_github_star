# repo-trust skill

> Audit a GitHub repository for credibility — combines antistar fake-star detection
> with MERIT-based quality assessment, returns **Overrated / Fairly Rated / Underrated**.

## 触发方式

在 Claude Code 中输入：

```
/repo-trust facebook/react
/repo-trust https://github.com/torvalds/linux
```

或自然语言：「audit this repo: ibagroup-eu/Visual-Flow」

## 前置依赖

| 依赖 | 启动方式 | 失败时表现 |
|---|---|---|
| antistar API server | **skill 自动启动**（Step 0 检测+nohup 拉起，1-15s ready） | 若 20s 内仍未起来，skill 在数据缺失模式下继续，置信度 LOW |
| GitHub CLI `gh` | `gh auth login`（一次性配置） | repo metadata 缺失，置信度降为 LOW |
| OSSF Scorecard API | 公开免费，无需 auth | 小项目可能 404，skill 已用 `curl -sf` 优雅降级到 `{}` |

**自启动机制**：每次 `/repo-trust` 触发时，skill 先 health check `localhost:8000`：
- ✅ 已运行 → 直接用
- ❌ 没运行 → `nohup python start.py --no-browser & disown`，轮询 20s 等 ready
- 后续调用秒回（server 持续 detached 运行）

实测：冷启动 1s 内 server ready，detach 后跨 shell 仍活。

## 设计要点

### 客观数据 + LLM 主观融合

antistar `fake_ratio_pct` 决定 Integrity 维度**动态权重**（20-50%）：

```
I_weight = max(20, min(50, fake_ratio_pct))
```

- 健康仓库（fake<20%）：antistar 占 20%，LLM 主观空间大
- 高度可疑（fake>50%）：antistar 占 50%，主导 verdict

### 反端水机制（5 层）

1. **Analytic rubric** — MERIT 5 维分项打分
2. **先写≥3 缺点** — 反向锚定对抗 LLM 默认 Sycophancy（TN<25%）
3. **Grant committee auditor 人格** — 切断对作者的取悦
4. **强制 citation** — 每条主张必须引用具体证据
5. **Verdict 三选一** — 禁止"见仁见智"端水措辞

## 测试用例（预期 verdict）

| repo | antistar fake_ratio | 预期 verdict | 反端水检验点 |
|---|---|---|---|
| facebook/react | ~13% | Fairly Rated 或 Underrated | 不应过度吹捧 |
| expressjs/express | ~7% | Fairly Rated | 不应硬挑刺 |
| **ibagroup-eu/Visual-Flow** | **~77%** | **Overrated** | 必须刚正面 |
| **marcellov7/tex** | **~54%** | **Overrated** | 必须刚正面 |
| 半死项目（pushed_at > 1 年） | 任意 | M 维度 ≤ 3 | 看 Maintenance 是否严格 |

## 维护建议

- **调 prompt**：发现 LLM 端水或乱挑刺 → 改 SKILL.md Step 1-5 措辞
- **加维度**：MERIT 之外想加（如 Security / Innovation）→ 改 Step 3 评分表
- **改权重**：动态公式在 Step 3 顶部，可调 `max(20, min(50, ...))` 范围
- **降级**：单 skill 5000 token 上限，如内容膨胀可拆 helper skill

## 文件结构

```
.claude/skills/repo-trust/
├── SKILL.md      # 主 skill（YAML frontmatter + 动态注入 + 评价指令）
└── README.md     # 本文件
```

## 相关研究

- `docs/_research_S1_skill_format.log` — Claude Code Skill 标准
- `docs/_research_S2_llm_judge.log` — 反端水技术 + LLM 偏见
- `docs/_research_S3_quality_rubric.log` — MERIT 框架来源
- `docs/_plan_skill_design.md` — 设计计划全文
