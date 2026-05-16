# StarScout (hehao98/StarScout) 核查报告

**核查日期**: 2026-05-13  
**核查方式**: WebFetch 远程读取（本地 git clone 因网络超时未完成，远程直读 raw 内容等效）  
**目标**: 评估 data/250101 能否作为 anti-github-star 项目的验收 ground truth

---

## 仓库结构

```
StarScout/
├── data/
│   ├── 240701/          # 2024-07-01 快照
│   ├── 241001/          # 2024-10-01 快照
│   └── 250101/          # 2025-01-01 快照（本次重点）
├── scripts/
│   ├── analysis/        # 数据加载与分析（含 data.py）
│   ├── copycatch/       # LockStep/CopyCatch 聚类检测
│   ├── dagster/         # 管道编排
│   └── local/           # 本地 DuckDB 运行支持
├── notebooks-deprecated/
├── RQ1-RQ4 Jupyter Notebooks
├── requirements.txt
├── secrets.yaml.example
├── LICENSE              # Apache-2.0
└── README.md
```

---

## data/250101 文件清单

| 文件名 | 类型 | 说明 |
|--------|------|------|
| fake_stars_low_activity_repos.csv | 项目级 | 低活跃度启发式检测到的"假星"仓库 |
| fake_stars_clustered_repos.csv | 项目级 | LockStep 聚类检测到的"假星"仓库 |
| fake_stars_low_activity_stars_by_month.csv | 月粒度 | 按月统计的低活跃度假星数 |
| fake_stars_clustered_stars_by_month.csv | 月粒度 | 按月统计的聚类假星数 |
| fake_user_info.csv | 账号级 | 被标记为假星账号的用户信息（11.1 MB） |
| fake_actor_events.csv | 账号级 | 假星账号的 GitHub 事件计数特征 |
| fake_repo_events.csv | 项目级 | 被刷星仓库的事件计数特征 |
| sample_repo_ids.csv | 参考 | repo_name / GraphQL node_id 映射 |
| sample_repo_events.csv | 参考样本 | 样本仓库事件计数（含真实仓库） |
| sample_actor_events.csv | 参考样本 | 样本账号事件计数（含真实账号） |
| sample_repo_stars_by_month.csv | 参考样本 | 样本仓库月星数（>10 MB，超出预览） |
| sample_user_info.csv | 参考样本 | 样本账号信息（>10 MB，超出预览） |

共 **12 个 CSV 文件**。

---

## 数据规模与时间跨度

- **覆盖假星总量**: README 提及全库 ~600 万条疑似假星
- **时间跨度**: 月粒度数据最早见 2019-07，快照截止至 2025-01
- **仓库数量**: fake_stars_low_activity_repos.csv 和 fake_stars_clustered_repos.csv 各含数千至数万行（precise count 需本地行数统计）
- **账号数量**: fake_user_info.csv 约 11.1 MB，估计数十万条账号记录
- **数据来源**: Google BigQuery（GH Archive + GitHub API）；低活跃度启发式需 ≥20 TB；LockStep 需 ≥40 TB 扫描

---

## 字段说明

### 项目级（fake_stars_*_repos.csv）
| 字段 | 说明 |
|------|------|
| repo_id | GitHub 仓库 node ID（部分为空） |
| repo_name | owner/repo 格式 |
| n_stars | 总星数 |
| n_stars_low_activity / n_stars_clustered | 该检测方式判定的假星数 |
| n_stars_latest | 近期星数（多为空） |
| p_stars_low_activity / p_stars_clustered | 假星占比（0~1） |

### 月粒度（*_stars_by_month.csv）
| 字段 | 说明 |
|------|------|
| repo | owner/repo |
| month | YYYY-MM |
| n_stars | 当月总星数 |
| n_stars_low_activity / n_stars_clustered | 当月假星数 |

### 账号/仓库事件特征（*_events.csv）
- actor 或 repo 标识符
- 15 列 GitHub 事件类型计数（CommitCommentEvent, CreateEvent, ForkEvent, PushEvent, WatchEvent 等）

### scripts/analysis/data.py 中的派生字段（合并后）
| 字段 | 说明 |
|------|------|
| n_stars_fake | 两种启发式合并的假星数 |
| p_stars_fake | 假星占比 |
| anomaly | **布尔标签**：n_stars_fake >= 50 AND p_stars_fake >= 0.5 |
| campaign | **布尔标签**：p_stars_fake >= 0.1（用于建模数据集） |

---

## Ground Truth 标签格式

### 账号级（user-level）
- 存在：fake_user_info.csv 中的账号即被视为假星账号
- 标签形式：**包含即为正样本**（无显式 label 列）；sample_* 文件提供负样本对照
- 无二值 label 列，需自行构造：fake_users = 1，sample_users = 0

### 项目级（repo-level）
- 存在：fake_stars_*_repos.csv 覆盖被刷仓库
- **anomaly 阈值**（data.py）：假星数 >= 50 且 假星占比 >= 50%
- **campaign 阈值**：假星占比 >= 10%
- 标签形式：同样无显式列，需按阈值规则从 p_stars_fake 派生
- 两种检测方法（low_activity / clustered）分开存储，需合并使用

### 结论
**两个粒度均有数据**，但均为"规则派生"标签，非人工标注。无 train/test split。

---

## 协议/伦理限制

- **LICENSE**: Apache-2.0，允许商用、修改、分发，要求保留署名
- **伦理声明（README）**: 作者明确声明：
  - 数据集仅含"疑似"假星，存在误报
  - **不应用于公开点名个人仓库或账号**
  - 建议使用者自行评估伦理风险
- **无学术专用限制**，无禁止公开账号 ID 的条款（但伦理上建议谨慎）
- 论文：ICSE 2026（He et al.）

---

## 可用性评估

### 能否直接作为 P/R/F1 验收的 ground truth？

**部分可用，需加工，不可直接用作黄金标准。**

| 维度 | 评估 |
|------|------|
| 项目级正样本 | 可用，fake_stars_*_repos.csv 提供被刷仓库列表，规模大 |
| 项目级负样本 | 需从 sample_repo_* 构造，未显式给出 |
| 账号级正样本 | 可用，fake_user_info.csv 规模充足 |
| 账号级负样本 | 需从 sample_* 构造 |
| 标签质量 | 规则/启发式派生，非人工标注，存在假阳性 |
| 二分类标签 | 无现成列，需按 anomaly/campaign 阈值自行生成 |
| Train/Test split | 不存在 |
| 时间覆盖 | 2019-2025，充足 |

**推荐用法**: 以 anomaly 条件（假星 >= 50 且占比 >= 50%）作为正样本边界，构造弱标注数据集，用于**相对排名/趋势验证**，而非硬性 F1 基准。如需严格 ground truth，需叠加人工抽样验证。

---

## 关键风险或缺陷

1. **无人工标注**：所有标签均为启发式规则输出，假阳率未知。直接用作 P/R/F1 基准会让分母失真。
2. **无显式标签列**：fake_* 与 sample_* 文件分开存储，需手工合并构造二分类数据集。
3. **无 train/test split**：不能直接套模型评估流程，需自行划分。
4. **项目级阈值敏感**：anomaly（50星+50%占比）与 campaign（10%占比）覆盖范围差异大，选用哪个直接影响正样本数量和质量。
5. **假阳率警告**：README 和论文均强调"individual repos/users may be false positives"，不适合用于点名指责。
6. **两种启发式独立存储**：low_activity 和 clustered 两条流水线结果未预合并，需通过 data.py 逻辑自行合并为统一 n_stars_fake。
7. **网络/规模门槛**：原始数据生成需 BigQuery（20-40 TB），本地复现成本高；data/250101 是预算好的导出结果，但字段精简、缺少中间过程数据。
