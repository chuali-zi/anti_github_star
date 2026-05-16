# antistar eval — 快速验收脚本

基于 StarScout 250101 数据集的快速验收流水线。

参考设计：[docs/quick-acceptance.md](../docs/quick-acceptance.md)

---

## 前置条件

### 1. Python 3.10+

```powershell
python --version   # 需要 3.10 或以上
```

### 2. 安装依赖

```powershell
pip install -r D:\projects2\antistar\eval\requirements.txt
```

### 3. 配置 GitHub Token（Test B 必须）

```powershell
Copy-Item D:\projects2\antistar\eval\.env.example D:\projects2\antistar\eval\.env
# 然后用文本编辑器打开 .env，填写 GITHUB_TOKEN
```

Token 需要 `public_repo` + `read:user` 权限。Test A 无需 Token。

### 4. 克隆 StarScout 数据

```powershell
git clone https://github.com/hehao98/StarScout.git D:\projects2\antistar\test\StarScout
```

确认目录存在：`D:\projects2\antistar\test\StarScout\data\250101\`

---

## 运行

```powershell
cd D:\projects2\antistar

# 跑 Test A + B（默认）
python eval\quick_check.py

# 只跑 Test A（无 API，约 5 秒）
python eval\quick_check.py --tests A

# 只跑 Test B（需要 GITHUB_TOKEN，约 10 分钟）
python eval\quick_check.py --tests B

# 指定随机种子
python eval\quick_check.py --seed 123

# 强制重抓（忽略 SQLite 缓存）
python eval\quick_check.py --no-cache

# 指定报告输出路径
python eval\quick_check.py --output D:\tmp\my_report.md
```

退出码：`0` = PASS，`1` = FAIL 或出错。

---

## 文件结构

```
eval\
├── README.md                    # 本文件
├── SCHEMA_NOTES.md              # StarScout CSV 字段笔记
├── requirements.txt             # Python 依赖
├── .env.example                 # 环境变量模板
├── quick_check.py               # 主入口
├── cache.sqlite                 # GitHub API 缓存（自动生成）
├── quick_check_reports\         # 历史报告归档（自动生成）
│   └── YYYY-MM-DD-HHMM.md
├── loaders\
│   ├── __init__.py
│   └── starscout.py             # 读 StarScout CSV，正负样本抽样
├── scrapers\
│   ├── __init__.py
│   └── github_stargazers.py     # GraphQL 抓取 + SQLite 缓存
├── tools\
│   ├── __init__.py
│   ├── layer1.py                # V0.1 账号级评分（9 维特征）
│   └── layer2.py                # V0.1 项目级聚合（PELT TODO W2）
└── reporters\
    ├── __init__.py
    └── quick_report.py          # Markdown 报告生成
```

---

## 测试通过门槛

| 测试 | 指标 | 门槛 |
|------|------|------|
| A（账号级）| AUC | >= 0.75 |
| A | Precision @ 0.5 | >= 0.80 |
| A | Recall @ 0.5 | >= 0.60 |
| B（项目级）| AUC | >= 0.70 |
| B | fake/clean 中位数差 | >= 0.20 |
| B | Mann-Whitney U p | < 0.05 |

门槛故意定得松（StarScout 标签本身有 ~10% 假阳性）。详见 docs/quick-acceptance.md § 9。

---

## 已知 TODO

- **W1**：`tools/layer1.py` 权重调优（逻辑回归替换手工权重）
- **W2**：`tools/layer2.py` PELT 时间序列检测（`star_anomaly_score` 当前为 0.0）
- **克隆后**：用实际字段核实 `SCHEMA_NOTES.md` 中"已知不确定字段"一节

---

## 注意

- **不依赖 LLM**（无 openai/anthropic/langchain）
- GitHub 抓取缓存在 `eval/cache.sqlite`，重跑时零 API 成本
- `.env` 文件不要提交到 git（已在 .gitignore 中）
