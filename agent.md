# antistar — Agent 工作手册

> 本文件由 AI agent 动态维护。  
> 验收方案：[`docs/quick-acceptance.md`](./docs/quick-acceptance.md)（快速验收）+ [`docs/test-plan.md`](./docs/test-plan.md)（完整验收）。

---

## 0. 最高优先级目标（用户原话）

> **"我想要做的是一个 antigithub star，我要做的是 通过 github 提供 api，分析星星异常和账号异常，从而判断这个仓库是不是一个虚假的仓库（即星星是通过黑产刷的而不是真正的开发者认可）给出评分，可以量化的评分"**

**此句具有最高最高最高优先级。任何后续讨论、决策、文档冲突时，以此为准则。**

任何 agent 实施工作前必须先读这一节。任何改动若违背此句目标，必须停下来询问用户而不是自行修改。

---

## 1. 执行契约（项目唯一交付物）

### 1.1 输入

- `github_url` 或 `owner/repo` 字符串
- 例：`https://github.com/facebook/react` 或 `facebook/react`

### 1.2 输出

```json
{
  "repo": "owner/name",
  "fake_rate": 0.34,                    // [0, 1] 量化评分（核心字段）
  "verdict": "suspicious",              // "clean" | "suspicious" | "fake"
  "scores": {
    "account_anomaly_score": 0.42,      // 账号异常维度
    "star_anomaly_score":    0.28       // 星星异常维度
  },
  "evidence": {
    "suspicious_accounts": [...],       // Top-N 可疑 starrer + 各自打分理由
    "suspicious_windows":  [...],       // 星星时间序列异常窗口
    "summary": "..."                    // 自然语言总结
  }
}
```

### 1.3 核心分析维度（对应原话"星星异常 + 账号异常"）

| 维度 | 方法（前期，不训练模型） |
|---|---|
| **星星异常** | 时间序列突变检测（PELT）、月度增量爆发模式、与代码活动的脱节程度 |
| **账号异常** | 低活跃度特征（注册时间、followers、bio、头像、活动模式）、only-star 行为、协同（lockstep） |

**抓取策略：分层混合抽样（每 repo 固定 200 个 starrer）**

| 层 | N | 顺序 | 目的 |
|---|---|---|---|
| 早期 | 100 | ASC by starred_at | 检测黑产第一波刷星（Astronomer 经验） |
| 最新 | 50 | DESC by starred_at | 检测近期突刺 |
| 随机 | 50 | RANDOM OFFSET | 代表整体分布，避免端点偏差 |
| 合计 | 200 | | API ~3 points/repo |

小项目 fallback：if total_stars < 300 → 抓全量

### 1.4 数据来源

- **主**：GitHub GraphQL + REST API（对应原话"github 提供 api"）
- **辅（可选）**：GHArchive 离线数据 —— 仅用于离线特征构建/批量分析，主路径不依赖

### 1.5 形态（次要——壳的选择）

- **MVP**：纯静态分析的 CLI / Python 库 —— `antistar analyze owner/repo`
- 后续可包装：Claude Code skill、Web UI、浏览器扩展
- **运行时不需要 LLM/agent**：核心检测是确定性代码，给定输入永远给定输出

### 1.6 性能预期

- 单仓端到端 ≤ 10 秒（不算冷启动 API 配额）
- **完全确定性**：同一 repo 同一时间跑两次结果必须一致
- API cost ~3 points/repo（分层抽样总和）

---

## 2. 开发方式与职责分离

| 维度 | 选择 |
|---|---|
| **开发期** | Agent-native（Claude Code agent 完成所有编码工作） |
| **运行期** | 确定性代码（不依赖 LLM 推理，可复现） |
| **验收期职责分离**（用户 Q8 决定） | **脚本**负责抓取数据 + 汇总指标 + 生成报告；**Agent** 仅在完整验收 T2 阶段读仓库 + 打分 |

---

## 3. 主线决策（不可漂移）

### 3.1 已确认

| 维度 | 决策 |
|---|---|
| **项目焦点** | 反作弊检测器，只判定"是否被黑产刷过 star" |
| **判定单位** | 双层联动：账号级 fake 概率 → 项目级 fake_rate |
| **核心算法** | 规则 + 统计 + 图（不训练 ML 模型，前期） |
| **数据源** | GitHub API 为主，GHArchive 为辅 |

### 3.2 已禁止的方向

- ❌ 不做综合质量评分作为输出（与 § 0 原话冲突）
- ❌ 不输出"项目好不好用"的主观打分
- ❌ 不依赖 star 总数本身，只看异常信号
- ❌ 前期不做监督学习
- ❌ 不公开点名具体账号/仓库（伦理红线，StarScout 作者原则）
- ❌ 不依赖 StarScout 标签作为唯一"标准答案"（会陷入算法验证算法循环）

---

## 4. 验收（两层）

| 类型 | 文档 | 用途 | 时长 | GT 来源 |
|---|---|---|---|---|
| **快速验收** | [`docs/quick-acceptance.md`](./docs/quick-acceptance.md) | smoke test + 项目完成时快速判定 | ~15 分钟 | StarScout 弱标签（算法验证算法，用户已接受） |
| **完整验收** | [`docs/test-plan.md`](./docs/test-plan.md) | MVP 正式判定 | 数天-一周 | A（GitHub 删除）+ B（多 agent 投票）+ C（分布分离）三层防御 |

**关系**：快速验收是完整验收的**充要前置**——快速过不了不用跑完整。

当前状态：
- ✅ 用户已答 Q1（三层全要）/ Q2（3×200）/ Q6（T2 不公开）/ Q8（脚本+agent 完全职责分离）
- ⏳ Q3 / Q4 / Q5 / Q7 待定
- ✅ `docs/quick-acceptance.md` 快速验收方案已起草
- ⏳ `docs/test-plan.md` 完整验收方案仍讨论中

**在两份文档锁定之前**：
- 禁止任何"已通过验收"宣告
- 禁止把 `eval/spec.yaml` 当作权威指标
- 任何评估代码必须明确标注"基于讨论稿"

---

## 5. 当前状态

- [x] pre_docs 调研完成（`pre_docs/`）
- [x] StarScout 数据集双重验证完成（`test/STARSCOUT_REPORT.md`）
- [x] agent.md 执行契约定稿（§ 0-3）
- [x] `docs/quick-acceptance.md` 快速验收草案完成
- [ ] **`docs/test-plan.md` 完整验收方案 Q3/Q4/Q5/Q7 待定** ← 当前阻塞项
- [ ] 两份验收文档锁定 → 回填 `eval/spec.yaml`
- [ ] 分层抽样实验（experimental/stratified-stargazer-sampling 分支）← 进行中
- [ ] 实施 W1-W4（见下方路线图）

---

## 6. 风险

| # | 风险 | 缓解 |
|---|---|---|
| R1 | 没有客观"标准答案" | 见 `docs/test-plan.md` 三层防御 |
| R2 | FTC 2024-10 禁令后 fake star 行为演化（"养号"） | 鲁棒性测试覆盖 |
| R3 | 公开点名个人/仓库的伦理风险 | 输出仅聚合 + 账号 ID 脱敏 |
| R4 | GitHub GraphQL 5000 点/小时配额 | 缓存 + 增量更新 + 抽样 |
| R5 | 小项目（100-500 stars）数据稀疏 | 单独验收维度 |
| R6 | 实施期目标漂移 | § 0 原话作为最高优先级 + spec.yaml 锁定后修改写 change_log |

---

## 7. 路线图

| 周 | 阶段 | 关键交付 |
|---|---|---|
| W0 | 两份验收方案定稿 | `quick-acceptance.md` + `test-plan.md` approved → 回填 `eval/spec.yaml` |
| W1 | 账号异常检测（§ 1.3 "账号异常"） | Layer 1（低活跃度规则 + 9 维特征评分）+ 快速验收 A 跑通 |
| W2 | 星星异常检测（§ 1.3 "星星异常"） | Layer 2（PELT 突变检测 + 项目级聚合）+ 快速验收 B 跑通 |
| W3 | 标准答案构造 | 按 `docs/test-plan.md` 选定方案构造 T0/T2 |
| W4 | 基线对比 + 报告 | 对照基线 + 完整评估报告 |

---

## 8. 文件结构

```
D:\projects2\antistar\
├── agent.md                       # 本文件（动态维护，执行契约权威）
├── pre_docs\                      # 早期调研（已完成）
│   ├── deep-research-report.md
│   └── star.md
├── docs\
│   ├── test-plan.md               # 完整验收方案讨论稿（当前阻塞项）
│   └── quick-acceptance.md        # 快速验收方案（smoke test）
├── eval\
│   └── spec.yaml                  # 验收契约 placeholder（待 docs 定稿后回填）
├── test\
│   ├── StarScout\                 # 参考资料 (Apache-2.0)
│   └── STARSCOUT_REPORT.md
└── src\                           # 主代码（V0.1 起，暂未创建）
```

---

## 9. 维护规则

1. **§ 0 原话不可修改**——用户原话锁死，任何变更需用户显式重新表态
2. **执行契约变更（§ 1）** → 同步更新 docs/test-plan.md 中的"被验收对象"段
3. **验收方案变更** → 在对应的 docs/ 文件中讨论；定稿后再回填 `eval/spec.yaml`
4. **阶段进度变化** → 更新 § 5 checkbox
5. **新增风险** → 追加到 § 6
6. **任何文件冲突** → 以 § 0 原话为最高准则

---

**最后更新**：2026-05-14  
**版本**：v3.2-experimental  
**状态**：执行契约已定 + 快速验收已起草，完整验收 Q3/Q4/Q5/Q7 待定 | 实验中：分层抽样
