# antistar

> **判断 GitHub 仓库的 star 是不是黑产刷的——给出可量化评分**。

通过 GitHub API 分析"星星异常"+ "账号异常"两个维度，输出 `fake_rate ∈ [0,1]`、可疑 starrer 清单、突变时间窗口。
完全确定性（同输入永远同输出），不依赖 LLM 推理，单仓 ≤ 13 秒（10w star 项目实测）。

---

## 用法（3 选 1）

### 方式 1 · Web UI（最直观）

```bash
python start.py
# 自动打开浏览器 → http://localhost:8000
# 输入 owner/repo → 看 Trust Score / Real Stars / Fake Ratio 三维可视化
```

### 方式 2 · Claude Code Skill（最方便，含 LLM 综合判断）

适合 Claude Code 用户。Skill 自动启动 server，调用 antistar + GitHub API + OSSF Scorecard，按 **MERIT 框架**（动态权重 antistar 占 20-50%）+ 5 层反端水技术给出 **Overrated / Fairly Rated / Underrated** verdict。

**项目内使用**（最简单）：
```
# 在 antistar 仓库目录中打开 Claude Code，然后：
/repo-trust facebook/react
/repo-trust ibagroup-eu/Visual-Flow
```

**全局安装**（在任何项目里都能用 `/repo-trust`）：

把这句话发给 Claude Code agent（它会自动按 INSTALL.md 执行）：
> 请按照 `<antistar>/.claude/skills/repo-trust/INSTALL.md` 把 repo-trust skill 全局安装。

或手动一行：
```bash
# Unix / Git Bash
cp -r .claude/skills/repo-trust "$HOME/.claude/skills/" && export ANTISTAR_ROOT="$PWD"
# 重启 Claude Code 后即可在任何目录用
```

文档：
- [skill 使用文档](./.claude/skills/repo-trust/README.md)
- [全局安装指南（agent-readable）](./.claude/skills/repo-trust/INSTALL.md)

### 方式 3 · CLI / Python 库（程序集成）

```python
import sys
sys.path.insert(0, 'src')
from antistar import analyze

result = analyze("facebook/react")
print(result["fake_rate"])          # 0.13
print(result["verdict"])            # "clean"
print(result["evidence"]["fork_star_ratio"])  # 0.21
```

或 curl HTTP API（先 `python start.py --no-browser` 启动 server）：

```bash
curl -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"repo": "facebook/react"}'
```

---

## 安装

```bash
# 1. 克隆
git clone <repo-url> && cd antistar

# 2. 安装 Python 依赖
pip install -r eval/requirements.txt

# 3. 配置 GITHUB_TOKEN（需 public_repo + read:user 权限）
cp eval/.env.example eval/.env
# 然后编辑 eval/.env 填入你的 GitHub PAT

# 4. （可选）克隆 StarScout 数据集做快速验收
git clone --depth 1 https://github.com/hehao98/StarScout.git test/StarScout
```

**前置**：Python 3.10+，GitHub Personal Access Token（`gh auth login` 也行），可选 `gh` CLI。

---

## 输出 schema

```json
{
  "repo": "facebook/react",
  "fake_rate": 0.13,                  // 0-1，核心评分
  "verdict": "clean",                  // "clean" | "suspicious" | "fake"
  "scores": {
    "account_anomaly_score": 0.13,    // 账号维度（Layer 1 平均）
    "star_anomaly_score": 0.99,       // 时间序列突变（PELT）
    "ratio_signal": 0.0               // fork/star + watcher/star 比率异常度
  },
  "evidence": {
    "suspicious_accounts": [...],     // Top-N 可疑 starrer + 理由
    "suspicious_windows": [...],      // 异常时间窗口
    "fork_star_ratio": 0.21,          // 真实 viral 标志（健康 >0.05）
    "watcher_star_ratio": 0.03,
    "summary": "Analyzed 200 starrers..."
  }
}
```

verdict 阈值：`fake_rate < 0.20` clean / `< 0.50` suspicious / `≥ 0.50` fake。

---

## 工作原理

### 双层检测

```
Input: GitHub repo URL
  ↓
Scrapers: fetch 200 starrer (early 100 ASC + recent 100 DESC) + repo metadata
  ↓
Layer 1 (账号级): score_account(user) → fake_probability ∈ [0,1]
  - 17+ 维特征（账号年龄、followers、only-star、协同、entropy 等）
  - log-odds 加权 + sigmoid（从 StarScout N=10000 训练硬编码）
  ↓
Layer 2 (项目级): analyze_repo(starrers, metadata)
  - fake_rate = 1 - effective_stars / total
  - PELT 时间序列突变检测
  - ratio_signal gate（健康 fork/star 时 star_anomaly 不 boost fake_rate）
  ↓
API output (§ 1.2 schema)
```

### 关键设计决策

| 决策 | 理由 |
|---|---|
| **分层抽样 100 ASC + 100 DESC**（v0.2） | 早期捕黑产第一波刷星；最新检测近期突刺；废弃 random 层避免 GraphQL cursor 翻 1000+ 页（74min→13s） |
| **ratio_signal gate**（v0.3） | fork/star、watcher/star 是黑产**难规避**的结构性信号；健康比率时 LLM star_anomaly 不算 fake（修复 react/express viral 被误判） |
| **完全确定性运行时** | 不依赖 LLM 推理。同输入永远同输出。 |
| **不训练 ML 模型**（V1） | 用 log-odds 统计加权代替（解释性强 + 零新依赖） |

---

## 实测性能

| repo | star 数 | 耗时 | trust | fake_rate |
|---|---|---|---|---|
| facebook/react | 230K | 13s | 87 | 13% |
| expressjs/express | 65K | 9.7s | 93 | 7% |
| ibagroup-eu/Visual-Flow | 453 | 8s | 30 | 70% ⚠️ |
| marcellov7/tex | ~200 | ~9s | 46 | 54% ⚠️ |

历史回归（快速验收，StarScout 标签作 GT）：
- Test A (账号级 Layer 1): AUC=0.79 / P=0.85 / R=0.67
- Test B (项目级 Layer 2): AUC=0.81-0.95（取决于版本）

---

## 文件结构

```
antistar/
├── README.md                # 本文件
├── agent.md                 # AI agent 工作手册（§ 0 用户原话最高优先级）
├── start.py                 # Web server 启动脚本
├── desgin/index.html        # UI 设计参考（不动）
├── frontend/index.html      # 接入 API 的实际前端
├── src/antistar/            # 核心业务逻辑
│   ├── api.py               # analyze() 主公开 API
│   ├── server.py            # FastAPI server
│   ├── features/account.py  # 17+ 维账号特征提取
│   ├── scoring/
│   │   ├── layer1.py        # 账号级评分
│   │   └── layer2.py        # 项目级聚合 + PELT
│   └── scrapers/github.py   # GraphQL stargazers + repo metadata
├── eval/                    # 验收/测试代码（thin wrapper → src/）
│   ├── quick_check.py       # 快速验收主入口
│   ├── loaders/starscout.py # 读 StarScout CSV
│   └── ...
├── .claude/skills/
│   └── repo-trust/          # Claude Code Skill
│       ├── SKILL.md
│       └── README.md
├── docs/                    # 设计文档、研究报告、投票记录
│   ├── test-plan.md         # 完整验收方案（A+B+C 三层防御）
│   ├── quick-acceptance.md  # 快速验收方案
│   └── _research_*.log      # 各阶段调研报告
├── pre_docs/                # 早期调研
└── test/                    # 参考数据（test/StarScout/ 不入 git）
```

---

## 与现有工作的关系

| 工具 | antistar 相对差异 |
|---|---|
| [StarScout (He et al., ICSE 2026)](https://arxiv.org/abs/2412.13459) | StarScout 是离线全量 GHArchive 分析；antistar 是 **online per-repo** 工具（输入 URL 秒回） |
| [Astronomer (Ullaakut)](https://github.com/Ullaakut/astronomer) | 类似目标，但单维度规则；antistar 双层 + ratio_signal + 分层抽样 |
| [OSSF Scorecard](https://github.com/ossf/scorecard) | 关注**安全卫生**，不检测刷星；antistar 与之**互补** |
| [CHAOSS Metrics](https://chaoss.community/) | 社区健康度量；不检测黑产 |

antistar 的差异化核心是 **Integrity 维度**（fake_rate / ratio_signal）—— 在所有现有评分体系中**独占**。

---

## 项目状态

**当前**：V0.3 实验性（experimental/* 分支）

| 阶段 | 状态 |
|---|---|
| W0 调研 + 验收方案设计 | ✅ |
| W1 Layer 1 账号级评分 | ✅ |
| W2 Layer 2 项目级 + PELT | ✅ |
| W3 完整验收 (T0 删除率 + T2 多 agent 标注 + T3 误伤) | ⏳ 计划中 |
| W4 对照基线 (B1/B2/B3/B4) + 评估报告 | ⏳ |

详见 `docs/test-plan.md`。

---

## License + Acknowledgement

- 本项目代码：(license 待定)
- 数据集 StarScout：Apache 2.0（[He et al., 2026](https://github.com/hehao98/StarScout)）
- UI 设计参考保留在 `desgin/index.html` 不动

---

## 引用

如果这个工具帮到你，欢迎引用：

```
antistar: anti-GitHub-Star fake star detector
https://github.com/<your-org>/antistar
```

StarScout 论文：

```
He, H., et al. (2026). "Six Million (Suspected) Fake Stars in GitHub:
A Large-Scale Analysis of Fake Star Activities."
ICSE 2026. arXiv:2412.13459
```
