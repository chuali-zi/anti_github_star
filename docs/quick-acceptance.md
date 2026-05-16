# antistar 快速验收方案

> **状态**：草案  
> **作用**：项目阶段性 / 写完时的 smoke test —— 几分钟内验证方向对不对  
> **不替代**：完整验收（[`test-plan.md`](./test-plan.md)）  
> **优先级声明**：服从 [`../agent.md`](../agent.md) § 0 用户原话

---

## 0. 为什么需要快速验收

`test-plan.md` 的完整验收（A+B+C 三层）涉及 T0 回溯 + T2 多 agent 标注 + T3 误伤测试，全跑下来数天到一周。

但实施期我们需要更快的反馈：
- 写完一个模块想立即知道"方向对不对"
- 改了规则想看"AUC 有没有下滑"
- **整体项目完成时想快速确认是否达标**（用户原话场景）

所以需要快速验收——一条命令、几分钟、StarScout 标签作 GT、**即使"算法验证算法"也接受**（用户已明确容忍："后续会补充验证"）。

**关键认知**：快速验收**不是 MVP 最终验收**。它只回答"工具方向是否大致对了"，不回答"是否真的检测出黑产刷星"。后者要靠 `test-plan.md` 的 T0 删除率 + T2 多 agent 标注 + T3 误伤。

---

## 1. 数据基础：StarScout 250101（已就绪）

数据已下载到 `test/StarScout/data/250101/`。详细字段见 `test/STARSCOUT_REPORT.md`。

可直接做 GT 的两对：

| 粒度 | 正样本 (fake) | 负样本 (clean) |
|---|---|---|
| **账号级** | `fake_user_info.csv`（~30 万账号） | `sample_user_info.csv` |
| **项目级** | `fake_stars_low_activity_repos.csv` ∪ `fake_stars_clustered_repos.csv` | `sample_repo_ids.csv` |

**关键发现**：账号级 CSV **已经包含 GitHub user profile 字段**（账号 ID、创建时间、followers 等）——可以直接喂给我们 Layer 1 工具，**无需调 GitHub API**。这让测试 A 在零 API 成本下完成。

---

## 2. 两个测试

### 测试 A：账号级（无 API，~5 分钟）

```
INPUT
  ├─ StarScout fake_user_info.csv    → 抽 100 个账号特征
  └─ StarScout sample_user_info.csv  → 抽 100 个账号特征
     (随机种子固定 → 完全可复现)

OUR TOOL (Layer 1)
  for each account:
    fake_prob = score_account(account_features)   # 纯函数

SCRIPT 汇总
  200 个 fake_probability vs StarScout 标签 → 算指标

OUTPUT
  - AUC
  - Precision / Recall / F1 @ threshold 0.5
  - 直方图（fake 组 vs sample 组 概率分布）

PASS（松阈值）
  - AUC                  ≥ 0.75
  - Precision @ 0.5      ≥ 0.80
  - Recall @ 0.5         ≥ 0.60
```

### 测试 B：项目级（少量 API，~10 分钟）

```
INPUT
  ├─ 从 fake_*_repos.csv  抽 20 个 repo names
  └─ 从 sample_repo_ids.csv 抽 20 个 repo names

SCRIPT (抓取，本地缓存)
  for each repo (40 个):
    starrers = github.fetch_stratified(repo, n_early=100, n_recent=50, n_random=50)
    cache.save(repo, starrers)
  # 重跑用 sqlite 缓存，零 API 成本

OUR TOOL (Layer 1 + Layer 2 端到端)
  for each repo:
    result = analyze_repo(repo, starrers)
    fake_rates.append(result.fake_rate)

SCRIPT 汇总
  40 个 fake_rate vs StarScout repo 标签 → 算指标

OUTPUT
  - AUC
  - fake 组 vs sample 组 中位数差
  - Mann-Whitney U p-value
  - API 用量统计

PASS（松阈值）
  - AUC                          ≥ 0.70
  - fake 组 - sample 组 中位数差  ≥ 0.20
  - Mann-Whitney U p             < 0.05
```

---

## 3. 自动化流水线（脚本 + agent 职责分离）

按用户要求："**脚本化抓取，agent 只负责读仓库和打分，然后脚本再总结，整体自动化**"。

| 模块 | 快速验收阶段职责 |
|---|---|
| **脚本** | 读 StarScout CSV → 调 GitHub API（仅测试 B）→ 调我们的工具 → 汇总指标 → 生成报告 → 判定 pass/fail |
| **Agent** | **快速验收阶段不出场**（标签已经来自 StarScout，不需要再标注）。Agent 仅在完整验收 T2 阶段读取 repo 信息并给标注。 |
| **工具核心** | 接收 starrer 数据，输出 fake_probability / fake_rate |

**快速验收完全不依赖 LLM**——保证：
- ✅ 可在 CI 跑（无 LLM API key 也行）
- ✅ 完全可复现（固定种子 + 缓存）
- ✅ 零 LLM 成本

### 主入口

```bash
$ python eval/quick_check.py                    # 跑 A + B
$ python eval/quick_check.py --tests A          # 只跑测试 A
$ python eval/quick_check.py --tests B          # 跑测试 B（依赖 A 通过）
$ python eval/quick_check.py --no-cache         # 强制重抓 GitHub
$ python eval/quick_check.py --seed 42          # 指定随机种子
```

退出码：`0` = pass / `1` = fail。可直接接 CI。

---

## 4. 输出报告样式

```
============================================
ANTISTAR 快速验收 v1
日期：2026-05-14 14:32
基于 StarScout 250101 数据集
随机种子：42
============================================

[A] Layer 1 账号级（纯本地，无 API）
  样本：100 fake + 100 sample
  耗时：4.2s
  
  结果：
    AUC               = 0.823   ✓ (>= 0.75)
    Precision @ 0.5   = 0.89    ✓ (>= 0.80)
    Recall @ 0.5      = 0.74    ✓ (>= 0.60)
    F1                = 0.81
  
  分布：
    fake 组 fake_prob 中位数    = 0.82
    sample 组 fake_prob 中位数  = 0.18
  
  判定：✓ PASS

[B] Layer 2 项目级（含 GitHub API）
  样本：20 fake_repos + 20 sample_repos
  耗时：8m 12s
  API 用量：105 GraphQL points
  缓存命中率：0%（首次运行）
  
  结果：
    AUC                          = 0.756   ✓ (>= 0.70)
    fake 组 fake_rate 中位数      = 0.42
    sample 组 fake_rate 中位数    = 0.06
    中位数差                      = 0.36    ✓ (>= 0.20)
    Mann-Whitney U p             = 1.3e-7  ✓ (< 0.05)
  
  判定：✓ PASS

历史对比（前 3 次）：
  2026-05-12: A AUC=0.81 / B AUC=0.72
  2026-05-13: A AUC=0.82 / B AUC=0.74
  本次       : A AUC=0.82 / B AUC=0.76  ← 无显著回归

============================================
整体：✓ PASS
建议：进入完整验收流程（test-plan.md）
============================================
```

---

## 5. 限制和坦诚承认（用户已接受）

快速验收**不能**回答的问题：

1. **是否真的检测了黑产刷星**：StarScout 标签是算法输出，跟 GitHub 实际删除可能有出入
2. **是否会误伤公认高质量项目**：StarScout sample 不等于 React/PyTorch；这个要 T3
3. **鲁棒性**：对 2025 Q4 后新型 fake 行为是否仍 work
4. **可解释性**：能否展开到具体证据
5. **小项目场景**：100-500 stars 区间表现
6. **分层抽样的副作用**：早期 starrer 在 launch 期可能含活跃度低的真粉（HN/Reddit 跟风），可能让 clean repos 的 fake_rate 略升。需重新评估 T3 误伤率

这些留给完整验收（`test-plan.md`）。

快速验收**能**承诺：
- ✅ 工具方向大致对（与 StarScout 算法同向）
- ✅ Layer 1 / Layer 2 能跑通端到端
- ✅ 没有显著回归（每次改代码可对比历史报告）
- ✅ 可在 CI 跑（无 LLM 依赖）

---

## 6. 何时跑

| 时机 | 测试 A | 测试 B |
|---|---|---|
| 用户原话场景：**写完整体项目后**迅速验证是否达标 | ✓ | ✓ |
| W1 Layer 1 实现后 | ✓ | - |
| W2 Layer 2 实现后 | ✓ | ✓ |
| 每次特征 / 规则改动 | ✓ | - |
| 每次合并 PR 前 | ✓ | ✓ |
| 完整验收前（必经） | ✓ | ✓ |

---

## 7. 与完整验收的关系

```
快速验收 (本文件)
  数据：StarScout 250101
  GT：StarScout 标签（弱，但够用）
  阈值：松（AUC ≥ 0.70-0.75）
  时间：~15 分钟
  Agent：不出场
  用途：smoke test + 回归测试 + 项目完成时快速达标判定
                          ↓
                  过了才走下一步
                          ↓
完整验收 (test-plan.md)
  数据：T0 (GitHub 删除) + T1 (StarScout sanity) + T2 (多 agent 标注) + T3 (公认高质量)
  GT：A + B + C 三层防御
  阈值：严（AUC ≥ 0.85，Precision ≥ 0.92）
  时间：数天-一周
  Agent：T2 阶段多 agent 投票（3 × 200）
  用途：MVP 完成正式判定
```

**关系**：快速验收是完整验收的**充要前置**——快速过不了不用花时间跑完整验收。

---

## 8. 文件交付（W1 实施时创建，不是现在）

```
D:\projects2\antistar\eval\
├── quick_check.py                  # 入口脚本
├── loaders\
│   └── starscout.py                # 读 250101 CSV，构造正负样本
├── scrapers\
│   └── github_stargazers.py        # GraphQL 抓 starrer + sqlite 缓存
├── tools\                          # 我们的工具（layer1, layer2）
│   ├── layer1.py                   # 账号级 9 维评分（score_account）
│   └── layer2.py                   # 项目级聚合 + PELT（analyze_repo）
├── reporters\
│   └── quick_report.py             # 生成 Markdown 报告
└── quick_check_reports\
    └── YYYY-MM-DD-HHMM.md          # 历史报告归档
```

---

## 9. 阈值的事后修订

快速验收的阈值（A: AUC ≥ 0.75 / B: AUC ≥ 0.70）**故意定得松**，因为：

- StarScout 标签本身有 ~10% 假阳性（他们自己 paper 中承认）
- 我们的工具如果**完全和 StarScout 对齐**，AUC 会接近 1.0；如果在 0.7-0.85 之间，说明我们和他们有合理分歧（**这是好事**，不是坏事——我们独立判断）
- 如果跑出来 AUC > 0.95，反而要警惕：是不是不小心训练集偷看了 StarScout 标签？

任何阈值修订写入 § 11 `change_log`。

---

## 10. 用户待确认（4 个小问题）

- [ ] 测试 A + B 都要？
- [ ] 阈值（A: AUC ≥ 0.75 / B: AUC ≥ 0.70）合适？
- [ ] 输出报告样式 OK？
- [ ] 文件结构 OK？

---

## 11. 变更日志

| 日期 | 修改 | 内容 |
|---|---|---|
| 2026-05-14 | initial | 创建快速验收方案，基于用户"算法验证算法也接受"的明确容忍 |
| 2026-05-14 | stratified-sampling | 实验分支：改为分层抽样 100 ASC + 50 DESC + 50 random（experimental/stratified-stargazer-sampling） |
