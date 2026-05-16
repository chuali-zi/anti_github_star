# antistar 验收方案讨论稿

> **状态**：草案 - 用户尚未敲定。所有阈值、协议、流程都待讨论。  
> **优先级声明**：本文档完全服从 [`../agent.md`](../agent.md) § 0 的用户原话。  
> **作用**：本文档是验收方案的**单一讨论场**。任何关于"怎么验证我们的工具对不对"的讨论都在这里发生；定稿后才回填 `../eval/spec.yaml` 作为机器可读契约。

---

## 0. 被验收对象

完整执行契约见 `../agent.md` § 1。简要回顾：

```
输入：GitHub repo URL 或 owner/repo
输出：fake_rate ∈ [0, 1] + verdict + 可疑账号清单 + 时间异常窗口 + 自然语言总结
```

**验收要回答**："这个 fake_rate 算得对不对？"

---

## 1. 根本难题（必须正视）

GitHub fake star 检测是一个**没有官方裁判**的领域：

- GitHub 不公开 Trust & Safety 团队的下架原因和完整列表
- 学术论文（StarScout 等）的"fake 标签"都是**算法自生成**，不是人工标注的事实
- 不存在像 ImageNet / GLUE 这种"权威人工标注集"
- 找人工标也不可靠——一个普通 GitHub 用户也很难判断某个 starrer 是不是黑产

所以"我们的工具评分对不对"这个问题**没有现成答案**，需要我们自己造一个验证流程。这是整个项目的**结构性挑战**，不绕。

---

## 2. 候选验证方案

### 2.1 候选 A：GitHub 实际删除事件（独立外部裁判）

**思路**：账号或 repo 是否被 GitHub 删除是**客观事实**。如果我们标 fake 的账号在 6-12 个月后大量被 GitHub 实际删除，证明我们标得对（或至少和 GitHub 风控对齐）。

**具体做法**：
1. 取 StarScout 2024-07 快照（已经按算法标了 ~30 万账号 + ~1.8 万 repo）
2. 我们的工具独立跑一遍（不参考 StarScout 标签，只用相同输入）
3. 查 2025-01 时这些账号/repo 是否还存在（用 GitHub API）
4. 计算：我们标 fake 的 → 实际被删的比例

**优点**：
- ✅ 客观事实，无主观判断
- ✅ 用现成的 StarScout 时间快照差，**不用等 6 个月**
- ✅ 跟 StarScout 自己的精度估计方式一致（他们也用删除率代理）

**缺点**：
- ⚠️ 仅评估"我们的标记是否被 GitHub 后来认可"，**不评估漏抓**（没删的不一定是真实账号，可能 GitHub 还没发现）
- ⚠️ 依赖 GitHub 删除策略的稳定性
- ⚠️ API 配额成本：30 万账号查存活需要 60+ 小时 → 必须抽样（Wilson CI 推断）

### 2.2 候选 B：多 Agent 投票标注（半客观共识）

**思路**：既然没有人工标注，用 3 个独立的 LLM agent 投票模拟"专家共识"。

**具体做法**：
- 3 个独立 agent，**不同 LLM**（Claude / GPT / Gemini）、**不同 prompt 角度**：
  - Agent α：只看 starrer 的 9 维 profile 特征（账号年龄、followers、bio、活动）
  - Agent β：只看 star 时间序列 + commit/issue 时序关联
  - Agent γ：只看 repo 内容（README / 代码质量 / 商业属性）
- 每个 agent 输入：repo URL + 抽样 starrer 的 profile + star 时间序列
- 每个 agent 输出：`{label: fake/real, confidence: 0-1, structured_reasoning}`
- **投票规则**：
  - 3 票一致且 confidence ≥ 0.7 → 进入标注集
  - 2:1 → boundary case（单独保留，不进主集）
  - 全部低 confidence → 丢弃

**优点**：
- ✅ 可扩展（无需找人）
- ✅ 推理过程结构化、可审计
- ✅ 符合用户"全 agent 工作流"理念
- ✅ 后续可独立模块化为 `agents/labeling/`

**缺点**：
- ⚠️ 多个 LLM 仍可能共谋（都基于类似训练数据 + 类似 RLHF）
- ⚠️ 标注成本：200 个样本 × 3 agent ≈ 600 次 LLM 调用
- ⚠️ 需要二次验证（用候选 A 来反过来验 agent 标注质量——和候选 A 互为闭环）

> **抽样一致性要求**：3 个 agent 看的 starrer 必须与工具实际看到的一致（同一分层抽样）。工具默认 200 starrer 时，每个 agent 看 20 个抽样 = 分层 10 ASC + 5 DESC + 5 random。

### 2.3 候选 C：纯启发式自验证（无 GT 路线）

**思路**：完全不要"标准答案"。设计指标看分布而不看分类：

- **公认高质量项目**（React、PyTorch、Linux 子模块等）的 fake_rate 应该 ≤ 5%
- **StarScout 标的 anomaly 项目**（n=18,617）的 fake_rate 中位数应该 ≥ 40%
- 不要求二分类边界，只要求**分布显著分离**（Mann-Whitney U test）

**优点**：
- ✅ 不需要 ground truth
- ✅ 实现最简单
- ✅ 跑得快

**缺点**：
- ⚠️ 不能给精确的 P/R/F1（学术 / 答辩说服力弱）
- ⚠️ 仍间接依赖 StarScout 标签来定义"被刷"组
- ⚠️ 不能说服外人"你的具体某次判定是对的"

### 2.4 暂不采用

- ❌ **StarScout 标签作为唯一 GT**——会陷入"算法验证算法"循环，违背 agent.md § 0 的"判断仓库是否虚假"客观目标
- ❌ **人工标注**——用户已否决
- ❌ **全网爬取 + 人工抽检**——成本失控

---

## 3. 推荐组合：A + B + C 三层防御

每个候选单独都有缺陷，组合起来互相补足：

```
              ┌──────────────────────────────┐
              │  我们的工具输出 fake_rate     │
              └──────────────┬───────────────┘
                             │ 对照
       ┌─────────────────────┼─────────────────────┐
       │                     │                     │
       ▼                     ▼                     ▼
  候选 A（硬）           候选 B（中）           候选 C（软）
  GitHub 删除率         多 Agent 投票           分布分离度
       │                     │                     │
   外部独立裁判          半客观共识              自洽验证
   红线 #3-#4            红线 #1-#2            红线 #5
```

**循环互验**：候选 A 反过来评估候选 B 的 agent 标注质量——agent 标 fake 的账号，事后真被 GitHub 删除的比例如果高，证明 agent 投票可信。

---

## 4. 数据集分层（暂定）

| 层级 | 名称 | 来源 | 规模 | 用途 | 红线 |
|---|---|---|---|---|---|
| **T0** | GitHub 删除事件 | 240701 vs 250101 快照差 + API 存活查询 | 抽样 5000 账号 / 1000 repo | 候选 A 硬指标 | ✅ |
| **T1** | StarScout 弱标签 | StarScout 250101 全量 | ~1.8 万 repo / ~30 万账号 | 仅 sanity check | ❌ |
| **T2** | 多 agent 投票集 | 候选 B 协议产出 | 目标 200 标注样本（50 fake + 50 clean + 50 boundary + 50 adversarial） | 主验收 P/R/F1 | ✅ |
| **T3** | 公认高质量阴性 | OpenSSF Criticality top + 名单池（React/Vue/PyTorch/Django/Linux 等） | 50+ | 误伤防线 | ✅ |

**关键调整**：T1 从原 v2 的"agreement 验收"**降为 sanity check**——不进红线。StarScout 的角色彻底降级。T1 抽样需同步工具的分层策略（experimental 分支启用后）。

---

## 5. 各层指标（暂定）

### 5.1 Layer 1（账号异常检测）

| 指标 | 数据集 | 阈值 | 红线 |
|---|---|---|---|
| Precision | T2 (n=200) | ≥ 0.92 | ✅ |
| Recall | T2 (n=200) | ≥ 0.70 | ✅ |
| F1 | T2 (n=200) | ≥ 0.80 | ✅ |
| 回溯账号删除率 | T0 (n=5000) | ≥ 0.55 | ✅ |
| FPR on T3 contributors | n=500+ | ≤ 0.03 | ✅ |

### 5.2 Layer 2（星星异常检测 + 项目级聚合）

| 指标 | 数据集 | 阈值 | 红线 |
|---|---|---|---|
| fake_rate 中位数 | T1 fake (n≥500) | ≥ 0.40 | ✅ |
| fake_rate 中位数 | T3 (n≥50) | ≤ 0.05 | ✅ |
| Mann-Whitney U p-value | T1 vs T3 | < 0.001 | ✅ |
| ROC-AUC | T1 ∪ T3 | ≥ 0.85 | ✅ |
| 回溯 repo 删除率 | T0 (n=1000) | ≥ 0.70 | ✅ |
| PELT 突变窗口召回 | T1 月时序 | ≥ 0.75 | ✅ |
| **T3 误伤率**（fake_rate > 0.20 占比） | T3 (n≥50) | ≤ 0.05 | ✅✅ |

最后一条"误伤率"是 **agent.md § 0 原话"不误伤真实开发者认可"** 的直接落点，权重最高。

> **NOTE（experimental/stratified-stargazer-sampling）**：分层抽样下 fake_rate 中位数（T1/T3）和误伤率均需重新校准 baseline。当前阈值（fake 中位 ≥ 0.40 / clean 中位 ≤ 0.05 / 误伤率 ≤ 0.05）保留为目标，实验结果若不达标需用户决策调整或回滚。

### 5.3 鲁棒性（应对 FTC 2024-10 之后 fake 行为演化）

| 测试 | 通过条件 | 红线 |
|---|---|---|
| 对抗高伪装账号（有 followers/bio 但 80%+ 活动是 star） | Recall ≥ 0.30 | ✅ |
| 时间稳定性（2020-2022 校准，2024 测试） | F1 衰减 ≤ 15% | ✅ |
| 小项目（100-500 stars） | F1 ≥ 0.70 | ❌ |
| 小项目场景（<300 stars） | F1 ≥ 0.70 + 自动 fallback 抓全量 | ❌ |
| 2025 Q4 后新增 fake | F1 ≥ 0.65 | ❌ |

### 5.4 可解释性

- 任意 fake_rate ≥ 0.2 输出必须能展开到 **Top-5 可疑账号 + 每个账号特征评分 + 突变窗口起止时间**
- 任意 fake_probability ≥ 0.5 的账号必须能给出"为什么判 fake"的 9+ 维特征明细

### 5.5 性能

- 单仓端到端 ≤ 10s（不算 API 冷启动配额）
- 完全确定性

---

## 6. 整体红线（暂定，任何一条不满足 → MVP 不算完成）

```
1. Layer 1 Precision ≥ 0.92 on T2
2. Layer 2 ROC-AUC ≥ 0.85 on T1 ∪ T3
3. T0 删除率：账号 ≥ 0.55 / repo ≥ 0.70   ← 独立外部裁判
4. T3 误伤率 ≤ 0.05                       ← agent.md § 0 原话直接落点
5. 可解释性：能展开到具体证据
6. 性能：单仓 ≤ 10s
7. 优于 baseline（纯 star 排序 / 随机分类器）
```

---

## 7. 对照基线（必须实现并对比）

| ID | 基线 | 实现 | 用途 |
|---|---|---|---|
| B1 | 纯 star 数排序 | `GitHub API stargazers_count` 倒序 | 下限基线，证明我们超越"看 star 数" |
| B2 | StarScout 已发布标签 | 直接读 250101 CSV | 分布对比（**不复现他们算法**） |
| B3 | 随机分类器 | `np.random.binomial(1, p=prior)` | AUC ≈ 0.5 下限 |
| B4 | OpenSSF Criticality 反向 | `1 - criticality_score` 视为 risk | 看 criticality 和 fake star 反相关性 |

**比较要求**：至少在 ROC-AUC 或 T3 误伤率之一上**显著优于 B1 和 B3**。

---

## 8. 待用户决策的开放问题（→ 这里是用户要拍板的地方）

| Q | 问题 | 我的建议 | 状态 | 用户决定 |
|---|---|---|---|---|
| **Q1** | 采纳 A+B+C 三层组合，还是只选其一？ | 三层 | ✅ 已定 | **三层全要** |
| **Q2** | 多 agent 投票规模？ | 3 × 200 | ✅ 已定 | **3 agent × 200 sample** |
| **Q3** | T0 抽样规模？ | 5000+1000 | ⏳ 待定 | - |
| **Q4** | StarScout 角色？ | 样本来源 + sanity check（不进红线） | ⏳ 待定 | - |
| **Q5** | 多 agent 是否必须用不同 LLM 厂商？ | 至少 2 厂商（避免共谋） | ⏳ 待定 | - |
| **Q6** | T2 标注集是否公开？ | 不公开 | ✅ 已定 | **不公开** |
| **Q7** | 整体红线 7 条全过 = MVP 完成？ | 是 | ⏳ 待定 | - |
| **Q8** | **脚本与 agent 职责分离？** | 完全分离 | ✅ 已定 | **脚本负责抓取+汇总，agent 仅负责读仓库+打分** |
| **Q9** | 分层抽样（100 ASC + 50 DESC + 50 random）作为默认？ | 采纳（实验后定） | ⏳ 实验中 | - |

**关联文档**：用户对 Q8 的决定催生了 [`quick-acceptance.md`](./quick-acceptance.md) 快速验收方案——快速验收阶段 agent 完全不出场。

---

## 9. 暂不解决的次要问题

这些等主线定后再补：

- 评估代码用什么语言（默认 Python，最方便）
- 评估报告的具体可视化（confusion matrix / PR curve / ROC curve / score distribution）
- 复现包的打包形式（Docker / requirements.txt / Makefile）
- T2 标注的具体 UI / 数据库 schema

---

## 10. 下一步

等用户对 § 8 的 Q1-Q7 表态后：
1. 把验收方案定稿（修改本文件 § 4-7）
2. 把定稿内容回填到 `../eval/spec.yaml`（机器可读契约）
3. 把 `eval/spec.yaml.meta.status` 从 `placeholder` → `approved` → `locked`
4. 进入 W1 实施

---

## 11. 变更日志（任何修改在此追加）

| 日期 | 修改人 | 内容 |
|---|---|---|
| 2026-05-13 | initial brainstorm | 创建讨论稿，从 spec.yaml v2 拆分而来 |
| 2026-05-14 | user decisions | Q1 / Q2 / Q6 / Q8 表态：三层全要、3×200、T2 不公开、脚本+agent 完全分离 |
| 2026-05-14 | new doc | 新增 `quick-acceptance.md` 快速验收方案（基于用户"算法验证算法也接受"的明确容忍） |
| 2026-05-14 | experimental | 引入分层抽样讨论（experimental/stratified-stargazer-sampling）；T2 协议同步抽样要求；红线阈值待实验后校准 |
