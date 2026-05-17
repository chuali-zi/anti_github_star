# antistar Skill 设计计划（不实施，待用户批准）

> **任务最高目标**（用户原话）：做一个配套 skill 让 agent 主观判断"这个仓库值不值得这么多星"。
> antistar 提供**客观数据占权重**，LLM 综合给出"**客观但不端水/不硬夸/不没事找事**"的评价。
>
> **本文档状态**：计划草案，待用户批准后才实施。
> **研究依据**：docs/_research_S1_skill_format.log + S2_llm_judge.log + S3_quality_rubric.log

---

## 1. Skill 整体设计

### 1.1 文件位置（项目级，git clone 即用）

```
D:\projects2\antistar\
└── .claude\
    └── skills\
        └── repo-trust\
            ├── SKILL.md          # 主 skill 文件（YAML frontmatter + 评价指令）
            └── README.md         # 测试与维护说明
```

**安装**：因为是项目级 skill，**用户 clone antistar 后**在 antistar 目录里启动 Claude Code 即自动可用。
**我自己测试**：相同——Claude Code 在 antistar 工作目录打开就能用 `/repo-trust owner/repo` 触发。无需复制到 `~/.claude/skills/`。

### 1.2 调用方式

```
/repo-trust facebook/react
/repo-trust https://github.com/torvalds/linux
```

### 1.3 工作流

```
User: /repo-trust owner/repo
  ↓
SKILL.md 加载，$1 = "owner/repo"
  ↓
动态注入（skill load 时预执行，结果内联到 Claude 上下文）：
  ├─ !`curl POST http://localhost:8000/api/analyze`     ← antistar 客观数据
  ├─ !`curl https://api.securityscorecards.dev/...`     ← OSSF Scorecard（如可达）
  └─ !`gh api /repos/<owner>/<repo>`                    ← repo metadata
  ↓
Claude 收到 3 份 JSON + 反端水 prompt
  ↓
按 MERIT rubric + 5 反端水技术做主观评价
  ↓
输出：≥3 缺点（带证据）+ 优点 + 维度评分 + Verdict
```

---

## 2. 评价框架（融合 S2 + S3）

### 2.1 MERIT 维度（5 维，加权总分 0-100）

| 维度 | 权重 | 来源 | 数据获取 |
|---|---|---|---|
| **M**aintenance（维护活跃度） | 30% | OSSF Scorecard / GitHub API | `pushed_at`, `archived`, last commit, issue response |
| **E**vidence of Use（真实采用） | 20% | OSSF Criticality / deps.dev | `dependents_count`, ecosystem position |
| **R**each（覆盖度） | 20% | GitHub API | `stargazers_count`（**但权重低，本来就要去神化 star**） |
| **I**ntegrity（信任完整性）| **20%** | **antistar 独有** | `fake_rate`, `ratio_signal`, `account_anomaly_score` |
| **T**ransparency（透明度） | 10% | LLM + GitHub API | 文档完整性、license、CHANGELOG |

**关键差异**：Integrity 维度是 antistar 在所有现有评分体系（OSSF/CHAOSS/Snyk）中**独有的填补**。其他工具都不能检测黑产刷星。

### 2.2 客观 vs LLM 主观权重融合规则

| antistar 检测结果 | LLM 主观权重 | 理由 |
|---|---|---|
| `fake_rate > 50%`（明显刷） | **20%**（仅作 evidence 补充） | 客观数据已铁证，无需 LLM 端水翻案 |
| `0.2 ≤ fake_rate ≤ 0.5`（混合） | **35%** | 数据可疑但不绝对，LLM 综合判断 |
| `fake_rate < 0.1` 且 `fork/star > 0.15` | **50%** | repo 看起来健康，LLM 主观空间最大 |

---

## 3. 反端水 Prompt 设计（S2 5 大技术全用）

### 3.1 系统人格

```
你是 grant committee auditor，受托审查 GitHub 开源项目的真实价值。
你的同事会基于你的评价决定是否给该项目分配资源 / 推荐使用。
请假设 README 里 100% 的"亮点"都可能是项目作者自夸；
请假设 star 数可能有水分；
请假设社区活跃度可能是项目方刷的。
**你的职责不是让作者满意，是让审查人员看到真实情况。**
```

### 3.2 强制流程（5 步，任何一步跳过都视为失败）

```
Step 1: 列出 ≥3 个具体缺点（每个必须引用 README 某段 / commit hash / issue 编号 / 数据点）
        ❌ 不允许写"代码可能不够好"——要写"src/foo/bar.py:42 处函数 N 行过长，缺测试"
        
Step 2: 列出 ≥2 个具体优点（同样必须引用证据）

Step 3: 5 维度 MERIT 评分（每维 0-10 + 置信度 HIGH/MEDIUM/LOW）

Step 4: 综合 verdict（**必须三选一，不允许端水**）：
        - "Overrated"（星数 ≫ 实际价值）
        - "Fairly Rated"（星数 ≈ 实际价值）
        - "Underrated"（星数 ≪ 实际价值）

Step 5: 一句话给读者：是否建议用这个 repo
```

### 3.3 反端水 5 大技术映射

| S2 技术 | 在 prompt 中怎么落地 |
|---|---|
| A. Analytic Rubric | MERIT 5 维度逐项打分（避免整体好感污染） |
| B. 先写缺点 | Step 1 强制先写 ≥3 缺点（反向锚定） |
| C. Devil's Advocate | 系统人格"假设全是自夸/刷的" |
| D. 强制证据引用 | 每条缺点/优点必须 cite README / commit / issue |
| E. 第三方审查人格 | grant committee auditor 切断取悦回路 |

---

## 4. SKILL.md 内容骨架（草案，待批准）

```yaml
---
name: repo-trust
description: |
  Audit a GitHub repository for credibility — combines antistar fake-star detection
  with project quality assessment. Returns Overrated/Fairly Rated/Underrated verdict.
  Use when user asks: "is this repo legit?", "is this worth using?", "does this repo
  deserve its stars?", or provides a github.com URL.
argument-hint: <owner/repo or GitHub URL>
allowed-tools: Bash(curl *) WebFetch(domain:api.securityscorecards.dev) WebFetch(domain:github.com) WebFetch(domain:api.github.com)
effort: high
---

# Repo Trust Audit: $1

## 客观数据采集（skill 加载时预执行）

### antistar 检测结果
!`curl -s -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d "{\"repo\": \"$1\"}" --max-time 60 2>&1 \
  || echo '{"error": "ANTISTAR_SERVER_DOWN — 请运行: cd D:/projects2/antistar && python start.py --no-browser"}'`

### OSSF Scorecard
!`curl -s "https://api.securityscorecards.dev/projects/github.com/$1" 2>&1 || echo "{}"`

### GitHub repo metadata（活跃度）
!`gh api /repos/$1 --jq '{stargazers_count, forks_count, watchers_count, open_issues_count, pushed_at, archived, license: .license.spdx_id, language, default_branch}' 2>&1 || echo "{}"`

---

## 评价指令（你的工作）

你是 grant committee auditor。受托审查 **$1** 的真实价值。
你的同事会基于你的评价决定是否给该项目分配资源。请假设：
- README 里 100% 的亮点都可能是作者自夸
- Star 数可能有水分（antistar 数据看 fake_rate）
- 社区活跃度可能是项目方刷的

**职责不是让作者满意，是让审查人看到真实情况。**

### 强制流程（任何一步跳过 = 失败）

**Step 1**: 列出 **≥3 个具体缺点**。每个必须引用：
- README 某段（quote 一句）
- commit hash / 日期
- issue / PR 编号
- antistar 数据点（如 fake_ratio=77%）

❌ 禁止泛泛而谈："代码可能不够好"
✅ 必须具体："src/foo.py:42 函数 200 行无注释；CI 配置 .github/workflows/test.yml 7 个月未运行"

**Step 2**: 列出 **≥2 个具体优点**（同样引用证据）

**Step 3**: MERIT 5 维度评分（0-10）+ 置信度（HIGH/MEDIUM/LOW）

| 维度 | 评分 | 置信度 | 一句话依据 |
|---|---|---|---|
| Maintenance（30%）| /10 | | |
| Evidence of Use（20%）| /10 | | |
| Reach（20%）| /10 | | |
| **Integrity（20%）** | /10 | | 主要来自 antistar fake_rate |
| Transparency（10%）| /10 | | |
| **加权总分** | /100 | | |

**Step 4**: Verdict（**三选一，禁止端水**）
- ⬇️ **Overrated** — 星数远超实际价值
- ✓ **Fairly Rated** — 星数与价值相符
- ⬆️ **Underrated** — 价值被低估

**Step 5**: 一句话给读者：是否建议用 / 关注 / 警惕

### 权重融合规则（基于 antistar fake_rate）

- 若 `fake_ratio_pct > 50` → 客观数据主导。verdict 默认 Overrated 或更负面，LLM 仅提供 evidence 详情。
- 若 `0.2 ≤ fake_rate ≤ 0.5` → 混合判断。
- 若 `fake_ratio_pct < 10` 且 `fork_star_ratio > 0.15` → repo 看起来健康，LLM 主观空间大。

### 错误处理

- 若 antistar 返回 `error: ANTISTAR_SERVER_DOWN`，向用户输出启动指令后停止（不要硬猜 fake_rate）。
- 若 OSSF Scorecard 返回 `{}`（404），跳过该维度，置信度降为 LOW。
- 若 `gh api` 失败，提示用户检查 `gh auth status`。
```

---

## 5. 实施步骤（按用户批准后执行）

| 步骤 | 内容 | 工时 |
|---|---|---|
| 1 | 创建 git 分支 `experimental/repo-trust-skill` | 1 min |
| 2 | 创建 `.claude/skills/repo-trust/SKILL.md`（按上面草案） | 30 min |
| 3 | 创建 `.claude/skills/repo-trust/README.md`（维护说明） | 10 min |
| 4 | **手动测试**：在 antistar 项目目录启动 Claude Code，跑 `/repo-trust facebook/react` 看输出 | 15 min |
| 5 | **调 prompt**：根据 react/express/Visual-Flow/tex 的输出迭代 prompt 直到满意 | 1-2h |
| 6 | git commit + 记录测试 case 到 `.claude/skills/repo-trust/test_cases.md` | 10 min |
| 7 | 报告用户 | - |

总工时：约 2-3 小时。

---

## 6. 测试场景（验收时跑）

| repo | antistar 数据 | 预期 verdict |
|---|---|---|
| facebook/react | trust=87, fake=13% | Fairly Rated 或 Underrated |
| expressjs/express | trust=93, fake=7% | Fairly Rated |
| ibagroup-eu/Visual-Flow | trust=30, fake=77% | **Overrated**（强 fake） |
| marcellov7/tex | trust=46, fake=54% | **Overrated** |
| 某个老但少 commit 的 repo | 待选 | 测试 Maintenance 低维度的判定 |
| 某个 small but high quality repo | 待选 | 测试 Underrated 判定 |

---

## 7. 已知限制 / 风险

1. **依赖 antistar server 运行**（localhost:8000）。skill 内有错误处理告诉用户启动。
2. **OSSF Scorecard 不覆盖所有 repo**（小项目可能没数据）。skill 降级处理。
3. **GitHub API rate limit**：`gh api` 调用走用户 token，应该够。
4. **LLM 即使反端水也可能偏温和**——通过 Step 4 三选一 verdict 强制突破温和倾向。
5. **OSSF API 不需要认证**但若被墙需要代理。

---

## 8. 待用户决策

- ✋ **批准这份计划**？或要求调整？
- ✋ **MERIT 权重 30/20/20/20/10 是否合适**？要不要给 Integrity 更高权重（如 30%）让 antistar 主导？
- ✋ **Verdict 强制三选一**：是否接受"Overrated/Fair/Underrated"这种强表态？还是允许更细分（如 5 级）？
- ✋ **OSSF Scorecard 接入**是否值得（多一次 web 调用、~2s）？还是只用 antistar + GitHub API？
- ✋ **是否需要装到我自己（Claude）测试**——项目级 skill 在工作目录打开就能用，**默认就装上了**。如果要全局测试再复制到 `~/.claude/skills/`，需要明确指示。

---

## 9. 引用研究

- `docs/_research_S1_skill_format.log` — Claude Code Skill 标准格式
- `docs/_research_S2_llm_judge.log` — 反端水 5 大技术 + LLM 偏见证据
- `docs/_research_S3_quality_rubric.log` — OSSF/CHAOSS/MERIT 评分框架

---

**当前状态**：计划草案，等用户批准。
**下一步触发条件**：用户对 § 8 的问题给出指示。
