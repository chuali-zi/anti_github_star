# StarScout 250101 字段笔记（校正版）

**来源**: `D:\projects2\antistar\test\StarScout\data\250101`  
**校正日期**: 2026-05-14（基于 git clone 后实际 `head -1` 验证）  
**用途**: eval/ 代码引用真实字段名时的单一参考  
**状态**: ✅ 与实际 CSV 一致

---

## ⚠️ 重大字段事实（必读）

**user_info CSV 不是平铺字段表，而是 raw API 响应转储**：

- `fake_user_info.csv` 和 `sample_user_info.csv` **只有 3 列**：
  - `actor`：GitHub 用户名（字符串）
  - `raw_response`：GitHub API `/users/:user` 返回的完整 JSON 字符串
  - `error`：抓取过程中的错误信息（null 表示成功）

- `layer1` 需要的 9 维特征字段（followers / bio / created_at / public_repos 等）**全部嵌在 raw_response JSON 里**。

- **`loaders/starscout.py` 已自动展开 raw_response JSON** —— 调用 `sample_accounts()` 拿到的 DataFrame 已包含 `followers`、`bio`、`created_at` 等列，可直接 `to_dict(orient="records")` 喂给 `layer1.score_account`。

---

## fake_user_info.csv / sample_user_info.csv（实际只有 3 列）

| 字段名 | 类型 | 说明 |
|---|---|---|
| `actor` | str | GitHub 用户名 |
| `raw_response` | str (JSON) | GitHub API `/users/:user` 完整 JSON |
| `error` | str/null | 抓取错误信息 |

### raw_response JSON 内含的字段（loaders 自动展开为列）

| 字段名 | 类型 | layer1 是否使用 |
|---|---|---|
| `id` | int | ✓ (作为 actor_id 别名) |
| `login` | str | ✓ |
| `created_at` | str ISO8601 | ✓ 账号年龄 |
| `updated_at` | str ISO8601 | - |
| `followers` | int | ✓ 粉丝数 |
| `following` | int | ✓ 关注数 |
| `public_repos` | int | ✓ 公开仓库数 |
| `public_gists` | int | ✓ 公开 gist 数 |
| `bio` | str/null | ✓ 资料完整度 |
| `blog` | str/null | ✓ 资料完整度 |
| `email` | str/null | ✓ 资料完整度 |
| `twitter_username` | str/null | ✓ 资料完整度 |
| `avatar_url` | str | ✓ 默认头像判断 |
| `gravatar_id` | str | - |
| `name` | str/null | - |
| `company` | str/null | - |
| `location` | str/null | - |

> **关于 `starred_at`**：`raw_response` 中**没有** `starred_at` 字段（GitHub `/users/:user` API 本身不返回 star 时间）。layer1 的"注册即 star"特征在快速验收中默认为 0.0（不加分）。如要启用此特征，需另外抓取 `/users/:user/starred` 端点。

---

## fake_stars_low_activity_repos.csv

| 字段名 | 类型 | 说明 |
|---|---|---|
| `repo_id` | str/null | GitHub 仓库 node ID（多为空） |
| `repo_name` | str | `owner/repo` 格式 |
| `n_stars` | int | 总星数 |
| `n_stars_low_activity` | int | 低活跃度启发式判定的假星数 |
| `n_stars_latest` | int/null | 近期星数（多为空） |
| `p_stars_low_activity` | float | 假星占比 (0~1) |

---

## fake_stars_clustered_repos.csv

| 字段名 | 类型 | 说明 |
|---|---|---|
| `repo_id` | str/null | GitHub 仓库 node ID |
| `repo_name` | str | `owner/repo` 格式 |
| `n_stars` | int | 总星数 |
| `n_stars_clustered` | int | LockStep 聚类判定的假星数 |
| `n_stars_latest` | int/null | 近期星数 |
| `p_stars_clustered` | float | 假星占比 (0~1) |

---

## sample_repo_ids.csv（⚠️ 列名与 fake 系列不一致）

| 字段名 | 类型 | 说明 |
|---|---|---|
| `repo` | str | `owner/repo` 格式（**不是 `repo_name`**） |
| `id` | str | GraphQL node ID（部分为空） |

> ⚠️ **`loaders/starscout.py` 已自动 rename**：`repo` → `repo_name`、`id` → `repo_id`。下游代码只看到统一的 `repo_name` 字段。

---

## 其他文件（暂未在快速验收中使用）

| 文件 | 大小 | 用途（W2/W3 可能用到） |
|---|---|---|
| `fake_actor_events.csv` | 723 KB | fake 账号的事件特征（15 列计数） |
| `fake_repo_events.csv` | 2.4 MB | fake repo 的事件特征 |
| `fake_stars_low_activity_stars_by_month.csv` | 7.1 MB | 月粒度时序（PELT 数据源） |
| `fake_stars_clustered_stars_by_month.csv` | 3.2 MB | 月粒度时序（PELT 数据源） |
| `sample_actor_events.csv` | 738 KB | 对照账号事件特征 |
| `sample_repo_events.csv` | 922 KB | 对照 repo 事件特征 |
| `sample_repo_stars_by_month.csv` | 10.9 MB | 对照月时序 |

---

## 标签构造规则

### 账号级
- `fake_user_info.csv` 中的账号 → `label=1`
- `sample_user_info.csv` 中的账号 → `label=0`

### 项目级
- 合并两个 `fake_stars_*_repos.csv`（loaders 已实现）
- **anomaly 阈值**：`n_stars_fake >= 50 AND p_stars_fake >= 0.5`（快速验收默认用此）
- **campaign 阈值**（宽松）：`p_stars_fake >= 0.1`

---

## 路径常量（供 loaders/starscout.py 使用）

```python
STARSCOUT_ROOT = Path(r"D:\projects2\antistar\test\StarScout")
DATA_DIR = STARSCOUT_ROOT / "data" / "250101"

FAKE_USER_INFO     = DATA_DIR / "fake_user_info.csv"
SAMPLE_USER_INFO   = DATA_DIR / "sample_user_info.csv"
FAKE_REPOS_LA      = DATA_DIR / "fake_stars_low_activity_repos.csv"
FAKE_REPOS_CL      = DATA_DIR / "fake_stars_clustered_repos.csv"
SAMPLE_REPO_IDS    = DATA_DIR / "sample_repo_ids.csv"
```

---

## 变更日志

| 日期 | 修改 |
|---|---|
| 2026-05-13 | 子 agent 基于历史 STARSCOUT_REPORT.md 创建（**假设字段错误**） |
| 2026-05-14 | 实际 clone 后核对，**重写**：user_info 实为 3 列 + raw_response JSON，sample_repo_ids 列名是 `repo` 不是 `repo_name` |
