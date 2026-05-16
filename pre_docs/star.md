# AntiGitHubStar:重新定义 GitHub 仓库真实质量的评估体系

## TL;DR

- **GitHub star 已经从一个噪声信号退化为被产业化操纵的对抗指标**:CMU/Socket/NCSU 在 ICSE'26 上的 StarScout 研究(arXiv:2412.13459)在 2019–2024 全量 GHArchive 数据中检测出约 600 万次可疑虚假 star、涉及 22,915–26,254 个仓库;2024 年 7 月单月就有 **16.66% 的 ≥50 star 仓库** 卷入虚假 star 活动,Dagster 的实测显示一枚 star 售价低至 ¥0.06,中国某宝级供应商提供"40 star + 8 fork + 6 follower / ¥100"等套餐;Check Point 披露的 Stargazer Goblin / Stargazers Ghost Network 用 3,000+ 幽灵账号专门为恶意仓库刷 star,把 star 滥用从"虚荣"升级为软件供应链攻击向量。
- **真实质量不能用单一标量来衡量,必须重建为多维信号的加权融合**:可以借鉴并组合 OpenSSF Scorecard(18 项安全启发式)、OpenSSF Criticality Score(Rob Pike 公式 ∑aᵢlog(1+Sᵢ)/log(1+max(Sᵢ,Tᵢ)) /∑aᵢ)、CHAOSS 四大类指标(D&I / Evolution / Risk / Value)、libraries.io SourceRank(~30 分,依赖被引数为主)、PingCAP OSS Insight、Google deps.dev、ecosyste.ms 等已有体系;AntiGitHubStar 的差异化定位是**把"反作弊后的星权"折算回质量分**——用 StarScout 的 low-activity / lockstep 启发式 + Astronomer 风格的 stargazer credibility 给 star 打折,再叠加代码、维护、社区、依赖、安全五个维度。
- **对一名大一信息安全方向学生而言,最现实的产品形态是"CLI/API + 浏览器扩展覆盖层"双形态,V0.1 在 1–2 个月内可完成**:用 GH Archive(ClickHouse Playground 免费查询 / BigQuery 每月 1 TiB 免费)做反作弊离线分析,用 GitHub GraphQL API(5,000 points/h)做单仓库实时评分,Rust 或 Go 写打分引擎(契合 C++ 背景且容易交叉编译为 WASM 给浏览器扩展用),PostgreSQL 存历史,前端 Cloudflare Workers + Vercel 零运维。这个项目天然连接他正在学的离散数学(图算法、二部图社区发现)、操作系统(高吞吐异步爬虫)、AI(stargazer 异常检测模型)、以及信息安全主线(软件供应链攻击、恶意包早期发现),有 MSR Tool Showcase / 互联网+ / 挑战杯发表与参赛潜力。

---

## Key Findings(给导师汇报用的硬结论)

| 维度 | 结论 | 来源 |
|---|---|---|
| 虚假 star 规模 | 2019–2024 累计约 600 万次可疑 star,涉及 22,915–26,254 个仓库;StarScout 在 ground truth 上召回率 81.23%(仓库)/75.95%(账号) | He et al., arXiv:2412.13459;kapravelos.com PDF |
| 2024 年峰值 | 2024-07 有 **16.66%** 的 ≥50 star 仓库 卷入虚假 star;78 个被检测出的仓库出现在 GitHub Trending | 同上 |
| GitHub 的回应有限 | 90.42% 的可疑仓库被删,但只有 57.07% 的可疑账号被删,基础设施保留 | 同上 |
| 价格 | 单价 $0.03–$0.10(低端) / $0.80–$0.90(高仿真);某宝套餐 ¥100–¥300 | Dagster 2023 实测;36Kr;Sina Tech;Sohu |
| 主要用途 | 约 30% 残留仓库是 spam/phishing/恶意软件(伪装为破解软件/游戏外挂/加密货币 bot);其余主要是 AI/LLM 相关项目和创业公司 growth-hacking | He et al. RQ3 |
| VC 反馈环 | Redpoint 公开数据:Dev tool 公司种子轮中位 GitHub star = 2,850,A 轮 = 4,980;按 $0.06/star 换算,2,850 star 仅需 ~$171,杠杆 5,000–60,000× | Redpoint Ventures (Segall);awesomeagents.ai |
| star 与质量相关性 | Naveed (JCBI 2022) 用 Spearman 秩相关发现 GitHub star **与代码漏洞数无相关**;NDSS 2024 "Fault in Our Stars" 发现 star 与下载量相关性 PHP=0.47/JS=0.14 | jcbi.org/index.php/Main/article/view/111;ndss-symposium.org |
| star 与 OpenSSF criticality | OpenSSF 自我评估发现两者 Spearman ρ 高度相关——意味着 popularity 已"污染"criticality | ossf/criticality_score popularity_correlation.md |
| 攻击案例 | 2024–2025 Stargazers Ghost Network 用 3,000+ 账号 + 2,200+ 仓库 提供 "Distribution-as-a-Service",传播 Atlantida Stealer / Lumma / RedLine;Shai-Hulud 蠕虫(2025-09 / 2025-11)蔓延 500+ → 25,000+ 仓库 | Check Point Research;CISA Alert;Unit42;Wiz |

---

## Details

### 第一部分 问题诊断:为什么 star 不再可信

#### 1.1 刷 star 产业链的现状(2023–2026)

**中国市场.** 国内的"刷 star"早不是新鲜事——2018 年《中国内地 GitHub 造假呈指数级增长》一文已将其推到风口浪尖,而 2020 年雷峰网/新浪科技/搜狐报道的某宝套餐已经把价格写得明明白白:

| 套餐 | 内容 | 价格(原价/套餐价) | 交付周期 |
|---|---|---|---|
| 个人增长 | 1 个仓库 +40 star / 8 fork / 6 follower | ¥116 / ¥100 | 5 天 |
| 双倍加成 | 1–2 仓库 +80 star / 6 watch / 16 fork / 10 follower | ¥243 / ¥200 | 10 天 |
| 简历豪横 | 1–4 仓库 +120 star / 10 watch / 20 fork / 20 follower | ¥365 / ¥300 | 14 天 |

供应商主动提示"GitHub 风控较严,20 颗以上需分多天交付,以便显得真实合理"——已经是工业化、有反风控经验的灰色生意。除散户外,还有 SK Telecom 的 Metatron Discovery (2019, +2,500 star) 与国内多个数据库/前端项目的"你点 star 送红包"营销事件被开发者社区曝光,以及多家培训机构提供从"个人网站 + GitHub star + follower + 优先客户 PR"的一站式简历包装(品玩、知乎)。这一切的根本驱动是国内招聘 + VC + 国家开源补贴都默认 GitHub star 是质量代理变量。

**国际市场.** Dagster Labs (2023-03) 公开在两家 vendor 上购买 star,记录到全部 24 个假账号同日创建、follower=0、bio 空、profile 图缺失;其单价区间 $0.03–$0.10(低端,常用刚注册的空账号一次性投放,易触发风控)与 $0.80–$0.90(高仿,带照片、bio、长期活动伪装)。FTC 2024-10 Consumer Review Rule 明确禁止售卖虚假社交影响力指标,每次违规最高罚款 $53,088,但 GitHub 本身未被 FTC 直接点名,GitHub 自己的 Acceptable Use Policy 早已禁止 "rank abuse" 和 "automated starring",执行却是反应式的:Dagster 公开后 48 小时内 vendor 的假账号被批量删,但新账号一直在量产。

**与软件供应链攻击的合流.** 最值得一名信息安全学生关注的是 star 滥用如何升级为攻击向量:

- **Stargazers Ghost Network / Stargazer Goblin** (Check Point, 2024-07):3,000+ "幽灵账号"分工:一组账号专门 star/fork/watch 给恶意仓库刷合法性;一组账号托管 phishing README;一组账号在 release 里放密码加密的 7z 恶意包。声称的 DaaS 价格表如 "$10 = 100 stars"、"$2 = 一个老仓库账号",一年估算非法收益约 $100,000。分发 Atlantida Stealer / Rhadamanthys / RisePro / Lumma Stealer / RedLine 等多个家族,2024-01 单 4 天 就有 1,300+ 受害者。
- **Shai-Hulud** (2025-09 → 2025-11):蠕虫式 npm 供应链攻击,通过 TruffleHog 扫盗 GitHub PAT、AWS/GCP/Azure 凭据,自动 publish 受害者维护的其他 package,从 500+ 包扩散到 25,000+ 仓库 / ~350 账号;CISA、Wiz、Unit42、GitLab、Trend Micro、Splunk 全部发布警报。GitHub 官方因此宣布 2026 年起将弃用 classic token、强制 trusted publishing。
- **axios 1.14.1 / 0.30.4** (2026-03 Trend Micro):lead maintainer 账号被钓鱼,攻击者绕过 OIDC trusted publishing,通过 transitive 依赖 plain-crypto-js 投递 RAT。

虚假 star 和"看起来活跃"的仓库已是恶意载荷找受害者的 SEO 手段——这把"反 star"从一个噱头研究升级为软件供应链安全研究。

#### 1.2 学术研究:从描述性到检测性

| 论文/工作 | 年份 | 数据规模 | 关键贡献 |
|---|---|---|---|
| Borges & Valente, "What's in a GitHub Star?" (JSS) | 2018 | 791 开发者问卷 + top 5,000 仓库 | 75% 的开发者会先看 star 数;star 增长 4 种模式(slow/moderate/fast/viral) |
| Dagster, "Tracking the Fake GitHub Star Black Market" | 2023 | 实测购买 + 启发式 | "obvious fake" 启发式:2022 后注册 / follower<1 / following<1 / 无 Gist / public_repo≤4 / email-bio-blog-twitter 全空 / star 当日创建账号;"sophisticated fake" 用无监督聚类按活动日同步性识别 |
| Du et al., FAST PoC | 2020 | 黑市仓库交易 | 首次刻画国际刷量黑市 |
| **He et al., StarScout (CMU+NCSU+Socket), ICSE'26 / arXiv:2412.13459** | **2024-12** | **20+ TB GHArchive, 60.5 M 用户 / 0.31 B 仓库 / 0.61 B star / 6.01 B 事件** | **两条启发式: low-activity signature(账号一生只 star 而无其他事件) + lockstep signature(用 CopyCatch[Beutel et al. 2013]在 6 个月窗口里发现同步 star 群);后处理只保留 ≥50 fake star 且占比 >10% 的仓库;最终输出 600 万可疑 star、22,915–26,254 仓库;在 Stargazers Ghost Network ground truth 上召回 82.23% 仓库 / 75.95% 账号** |
| Naveed, JCBI | 2022 | Spearman 秩相关 | star 与漏洞数 **不相关**——"知名度 ≠ 安全" |
| "The Fault in Our Stars" (NDSS) | 2024 | 925,978 PHP/Ruby/JS 项目,58 个指纹 | star 与下载量相关性 0.14–0.47;大量低 star 高下载、高 star 低下载的反例 |
| **OpenSSF Scorecard ecosystem-wide study (arXiv:2208.03412)** | 2022 | 50 npm + 50 PyPI 的人工 reviewer 验证 | Scorecard 在 Branch-Protection、Packaging 等检测上有系统性偏差(90% 包关闭分支保护;CI 检测仅识别 GitHub workflow,会漏掉 registry 端 publish) |

**关键 take-away**:学术界已经形成共识——单纯用 star 排序做仓库选型,既不能反映质量、也不能反映被使用的程度,而且**会被对抗性操纵**。

#### 1.3 即使没有作弊,star 本身就是糟糕的质量指标

不要把"反作弊"和"反 star"混为一谈。即使 100% 的 star 都来自真实用户,star 作为质量指标仍有结构性问题:

1. **star 是单调累积的**:一个 8 年前火过、现已死亡的项目和一个仍在维护的项目可以有相同 star 数。OpenSSF Criticality Score 因此把 "时间衰减" 显式加入(commit_frequency 取最近一年均值);CHAOSS Evolution 类也要求 Δ over time。
2. **star 反映 marketing 而非质量**:Borges & Valente 的访谈直接给出动机统计:"appreciation"(社交)、"bookmark"(收藏)、"using"(实际使用)三类几乎平分,远不止"质量认可"。viral 增长的项目通常对应 Hacker News / Twitter / Product Hunt 一次性曝光,而非长期质量。
3. **star 和实际使用脱节**:NDSS 2024 的 925k 项目实证发现 star 与 npm/Packagist 下载量在 JS 上相关性只有 0.14。一些底层库(典型如 lodash 之于 React 的 dependent 数 vs 自有 star)被深度依赖却低 star,而很多 awesome-list 高 star 但实际是文档而非代码。
4. **star 不区分类型**:awesome 列表、教程仓库、面试题库占了 GitHub 高 star 榜的相当比例(ClickHouse playground 数据里 jwasham/coding-interview-university、freeCodeCamp、awesome-python 长期居前)。把它们和库/工具一起按 star 排序,信号噪声极高。
5. **star 与漏洞数无关**:Naveed (2022) 的实证最直接——高 star ≠ 高安全。这对信息安全选型尤其致命。
6. **OpenSSF 自己的 popularity_correlation.md 警告**:他们的 criticality score 与 star 高度相关,这意味着许多"重要性"指标其实只是 popularity 代理——你不能用 popularity 来取代 popularity 解决问题,必须引入独立信号。

---

### 第二部分 重新定义质量:多维度评估体系

#### 2.1 已有的质量评估框架(必须先调研,避免重复造轮子)

| 体系 | 维护方 | 设计哲学 | 关键指标 | 公开数据 | 借鉴/局限 |
|---|---|---|---|---|---|
| **OpenSSF Scorecard** | Google / OpenSSF | 安全姿态自动化打分 | 18 项启发式:Binary-Artifacts / Branch-Protection / CI-Tests / CII-Best-Practices / Code-Review / Contributors / Dangerous-Workflow / Dependency-Update-Tool / Fuzzing / License / Maintained / Packaging / Pinned-Dependencies / SAST / Security-Policy / Signed-Releases / Token-Permissions / Vulnerabilities。每项 0–10,按 risk(Critical=10 / High=7.5 / Medium=5 / Low=2.5)加权平均 | BigQuery `openssf:scorecardcron.scorecard-v2`(每周扫 100 万包);REST API `api.scorecard.dev` | 优:启发式全开源,可直接调用;限:聚焦安全,几乎不涵盖社区/影响力,且对非 GitHub Actions 的 CI 有大量假阴性 |
| **OpenSSF Criticality Score** | Google / OpenSSF (Rob Pike 算法) | 重要性而非质量 | created_since / updated_since / contributor_count / org_count / commit_frequency / recent_releases / closed_issues_count / updated_issues_count / comment_frequency / dependents_count | BigQuery `openssf:criticality_score_cron.criticality-score-v0-latest` | 公式见 §2.2;限:与 star/popularity 强相关(OpenSSF 自承) |
| **CHAOSS** | Linux Foundation | 社区健康 | 四类:D&I (diversity/inclusion)、Evolution(active contributors / code changes / release frequency)、Risk(bus factor / security policy)、Value(downstream impact);配套 GrimoireLab / Augur 数据管线 | GrimoireLab 输出 ElasticSearch | 优:覆盖维度最全;限:大量指标需要手工实现 + 仓库 commit 历史克隆;启发设计但不可直接拿来用 |
| **libraries.io SourceRank (≈30 分)** | Tidelift | 包级别启发式 | 基础(license/readme/desc/keywords/changelog 各 +1)、是否 hosted on package manager(+2)、recent_release(+2)、versions ≥ 1.0.0(+1)、≥ 5 contributors(+1)、subscriber 数 log10、stars log10、**dependent_repositories** log10(主)、dependent_projects log10、all_prereleases(−2)、removed(−5) | API token 免费 | 优:很好的"启发式打分"参考实现(Ruby 代码开源 `librariesio/libraries.io/blob/.../sourcerank_helper.rb`);限:libraries.io 2018 之后维护减弱、数据滞后 |
| **PingCAP OSS Insight** | PingCAP | 用 GHArchive 做大盘洞察 | star/fork/issue/PR/commit/contributor 时间序列,stargazer 地理分布与公司分布,Project Comparison | 公开 web + BigQuery 仿真 SQL | 优:可视化非常成熟,SQL 可借鉴;限:不做反作弊也不做质量"打分",是一个分析平台 |
| **Google deps.dev / Open Source Insights** | Google | 依赖图 + 安全 | 解析依赖图、similar package name(typosquatting 检测)、advisory 关联、OpenSSF Scorecard 嵌入 | gRPC + HTTP API、BigQuery `bigquery-public-data.deps_dev_v1` | 极重要的依赖维度数据源 |
| **ecosyste.ms** | OSS Collective | 跨生态指标统一 | 14.1M 包 / 293M 仓库 / 29.7k 安全公告 / 24.6B 依赖关系;Dashboard 6 facets(responsiveness/productivity/finance/...) | 全部开放 REST | 免费、单仓库可秒级查询,推荐作为 AntiGitHubStar 数据兜底 |
| **GitHub Insights / Community Standards** | GitHub | 平台原生 | 提交、贡献者、流量、依赖 graph;Community Profile checklist(README/LICENSE/CONTRIBUTING/CoC/ISSUE & PR Template/Security) | REST `/repos/{o}/{r}/community/profile` | 0% 成本,但只看表层 |
| **Snyk Advisor / Sonatype Lifecycle** | 商业 | 商业 SCA | Snyk 给包打"Popularity / Security / Maintenance / Community"四档(Influential / Recommended / Sustainable / Limited / Inactive);Sonatype 强调供应链行为 + malicious 检测(声称 22,000+ 恶意包被检 / 850,000 阻断) | 部分免费 | Snyk 的 4 档分级是好的产品参考(消费者好理解);Sonatype 的 malicious 包数据可作 ground truth |
| **OpenSSF SLSA / SBOM / Sigstore** | OpenSSF | 构建供应链 | provenance 等级 / SBOM 完整度 / 签名 release | rekor BigQuery | 信安方向"加分项",非主线 |

#### 2.2 可量化的真实质量信号(核心章节)

把上面的体系拍扁,按"五维 + 一防"重新组织;每个指标都给出具体计算方式和数据源。所有 API endpoint 假设你已经 `Authorization: Bearer $GITHUB_TOKEN`。

##### 维度 A:代码维度(Code)

| 指标 | 计算 | 数据源 |
|---|---|---|
| LoC | `git clone --depth=1` + `tokei` 或 `cloc`;若仓库太大改用 GitHub Linguist 估算 | 本地 / `/repos/{o}/{r}/languages` |
| 语言分布 | `/repos/{o}/{r}/languages` 返回 bytes/language 字典,归一化为占比;主语言占比 > 95% 是"单语言项目",占比分散则更可能是 polyglot 工程 | REST |
| 提交频率分布 | 拉最近 365 天 `/repos/{o}/{r}/commits`,计算每日提交数序列 D = (d₁,…,d₃₆₅),报告 mean、std、Gini 系数(commit 是否集中在少数日子) | REST,paginated |
| 提交者多样性 | 同样窗口内 unique authors;再算 author-commit 分布的 Gini | GraphQL `defaultBranchRef.target.history.author` |
| 平均 PR 大小 | `/repos/{o}/{r}/pulls?state=closed&per_page=100` 拉最近 200 个,用 `additions+deletions` 取中位数 | REST |
| 测试存在性 | 文件树扫描:tests/ test/ __tests__/ spec/ 目录存在;`go.mod` 里有 _test.go 文件;`package.json` 里 scripts.test ≠ "echo"。是测试覆盖率的代理 | tree API |
| CI 状态 | `.github/workflows/*.yml` 数量;`/repos/{o}/{r}/check-runs?branch=...` 最近 30 天 success_rate | REST |
| 文档完整度 | Community Profile 直接给:`/repos/{o}/{r}/community/profile` 返回 `health_percentage` + 各组件是否存在(README/LICENSE/CONTRIBUTING/COC/ISSUE_TEMPLATE/PR_TEMPLATE) | REST |
| README 质量 | 解析 markdown,统计:字数、代码块数、是否有 install 段、screenshot 数。可以训练一个小分类器或者用 GPT 判分(可选) | 自实现 |

##### 维度 B:维护维度(Maintenance)

| 指标 | 计算 | 公式/数据源 |
|---|---|---|
| Issue 响应时间中位数 | 对最近 100 个 issue,t_response = first_human_comment_at − created_at;过滤 bot | GraphQL `issues.comments.author` |
| PR 合并时间中位数 | 对最近 100 个 closed PR,merged_at − created_at;只计 merged 的 | GraphQL |
| 最近活跃度 | days_since_last_commit = today − pushed_at;映射为 score = exp(−days/180) | `/repos/{o}/{r}`.pushed_at |
| **Bus factor** | Avelino 等(IEEE 2015)的标准做法:对每个文件 f 用 DOA(degree of authorship)选 author(f),再贪心移除"被影响最多文件的 author"直到 ≥50% 文件孤立。简单近似:取近 1 年的 commit author 分布,按 commit 数排序,前 k 人 commit 占比 ≥80% 即 bus_factor = k | git log + yamikuronue/BusFactor 或 SOM-Research/busfactor 工具 |
| Commit cadence 稳定性 | 把过去 52 周的 commit 数当时间序列,算 1−std/mean(CV 倒数);也可以拟合一阶 ARIMA 看 trend | git log + Python statsmodels |
| Release 频率 | `/repos/{o}/{r}/releases?per_page=100`,算 median(Δrelease) | REST |
| Maintained 启发式 | OpenSSF Scorecard Maintained check:最近 90 天内 ≥5 次"活动事件"(commit/issue/PR/comment)= 满分 | scorecard 代码 |

##### 维度 C:社区维度(Community)

| 指标 | 计算 |
|---|---|
| Contributor 数及增长曲线 | `/repos/{o}/{r}/contributors?per_page=100&anon=false`(API 上限 500,大项目用 GHArchive `WatchEvent`/`PushEvent` 聚合) |
| 外部贡献者占比 | (commits_by_non_owner_non_org) / total_commits;owner_org 取自 `/orgs/{org}/members` |
| Issue/PR 真实讨论深度 | 对最近 100 个非 bot 的 closed item,统计 comment_count 和 unique_commenter_count 的中位数 |
| Fork 的活性 | 对 fork 列表(`/repos/{o}/{r}/forks`)前 N 个,检查每个 fork 是否有 `pushed_at > forked_at + 1 day` 且 commit_count > 1;活 fork 比例 = active_forks / total_forks。"僵尸 fork 池"是刷量典型副作用 |
| 多组织贡献 | criticality score 中的 org_count 信号:从 contributor 的 `company` 字段聚合,> 1 的组织数 |

##### 维度 D:依赖与影响力维度(Downstream / Adoption)— 这才是"被使用"的最强信号

| 指标 | 计算 | 数据源 |
|---|---|---|
| **dependents 数** | 包级:deps.dev `/v3alpha/systems/{NPM\|PYPI\|...}/packages/{name}:dependents`;仓库级:GitHub Dependency Graph `/repos/{o}/{r}/dependents`(无官方 API,需爬 HTML)或 ecosyste.ms `/repos/{repo_url}/depends` | deps.dev, ecosyste.ms |
| **下载量** | npm `https://api.npmjs.org/downloads/range/last-month/{pkg}`;PyPI BigQuery `bigquery-public-data.pypi.file_downloads`;crates.io `https://crates.io/api/v1/crates/{name}/downloads` | 各 registry |
| **包被引** | libraries.io `/api/{platform}/{name}/dependent_repositories` | libraries.io |
| StackOverflow 提及次数 | 用 Stack Exchange API `/search/advanced?q={repo_name}` 或 GHArchive BigQuery + StackOverflow public dataset cross join | SE API |
| 技术博客提及 | Algolia HN Search API `https://hn.algolia.com/api/v1/search?query={repo}`;Reddit search;dev.to API | 多源 |
| 是否进入主流发行版/包管理器 | Debian Sources/Fedora dist-git/Homebrew formula/npm scope=@org 等;Open Source Insights 已经覆盖 | deps.dev |
| Criticality 公式 | Rob Pike 公式(默认 default_score):对每个信号 Sᵢ 设权重 αᵢ 与阈值 Tᵢ,先算 Xᵢ = log(1+Sᵢ)/log(1+max(Sᵢ,Tᵢ)),然后 criticality = Σ αᵢXᵢ / Σ αᵢ ∈ [0,1] | ossf/criticality_score |

##### 维度 E:安全与可信维度(Security / Trust)

| 指标 | 计算 |
|---|---|
| OpenSSF Scorecard 各 check | 直接 `scorecard --repo=...` 或 `https://api.scorecard.dev/projects/github.com/{o}/{r}` |
| CVE 历史 | OSV.dev `https://api.osv.dev/v1/query` 按 package 或 source 查 |
| SBOM 可获取性 | `/repos/{o}/{r}/dependency-graph/sbom` 是否 200 |
| 签名提交 | 最近 50 个 commit 的 `verification.verified=true` 比例 |
| Signed releases | release 是否带 `.sig` 或 `.intoto.jsonl`;Sigstore rekor BigQuery `sigstore-public-good.rekor.entries` |
| 二进制 artifact | Scorecard Binary-Artifacts check |
| Maintainer 多 2FA | 无公开 API,但可用 org-level Insights 推测 |

##### 维度 F(关键):反作弊信号——Stargazer / Forker 质量打折

这是 AntiGitHubStar 的核心差异化。把每个 star 当作"投票",但乘以一个 trust_weight ∈ [0,1]。trust_weight 的计算融合三层:

**F1. 账号画像启发式(Dagster 风格,廉价、可在线计算)**

对每个 stargazer u,从 GraphQL `user(login)` 一次取齐:
```
{
  createdAt updatedAt
  followers { totalCount } following { totalCount }
  publicGists { totalCount }
  repositories(privacy: PUBLIC, ownerAffiliations: [OWNER]) { totalCount }
  contributionsCollection { totalCommitContributions
    totalPullRequestContributions totalIssueContributions
    totalRepositoriesWithContributedCommits }
  bio avatarUrl email websiteUrl twitterUsername
  starredRepositories(first:1) { totalCount }
}
```

定义 "low activity" 标志位:
- `createdAt > 2022-01-01` ⇒ +1
- `followers.totalCount < 2` ⇒ +1
- `following.totalCount < 2` ⇒ +1
- `publicGists.totalCount == 0` ⇒ +1
- `repositories.totalCount ≤ 4` ⇒ +1
- `bio is empty AND websiteUrl is empty AND email is empty AND twitterUsername is empty` ⇒ +1
- `avatarUrl` 是默认 identicon(URL contains `?v=` 且 no custom) ⇒ +1
- `starredAt == createdAt`(同日注册同日 star)⇒ +2
- `contributionsCollection.totalCommitContributions == 0 AND totalIssueContributions == 0 AND totalPullRequestContributions == 0` ⇒ +2

阈值经验:总分 ≥ 6 → likely_fake, trust_weight = 0.05;3–5 → suspicious, trust_weight = 0.5;< 3 → real, trust_weight = 1.0。

**F2. Lockstep 检测(StarScout/CopyCatch 风格,离线、需 GHArchive)**

把所有 `WatchEvent`(GitHub 把 star 算成 WatchEvent)看作二部图 B = (U, R, E),其中 (u, r, t) ∈ E。在固定窗口 W = 6 个月内,找出"同步刷 star"的紧密聚类:存在 ≥k 个仓库 R' 和 ≥m 个用户 U' 使得对每个 (u, r) ∈ U'×R',u 在很短的时间 Δt 内 star 了 r。CopyCatch (Beutel et al., WWW 2013) 是随机贪心,无完整性保证但 scalable。StarScout 论文里在 BigQuery 上的实际 chunk = 6 month,需读 ≥40 TB。

学生级别的可行做法:不跑全网,只针对待评估的仓库 r₀,取其全部 stargazer,在 GHArchive 里反查每个 stargazer 在最近 6 个月内还 star 了哪些仓库;构造 (stargazer, repo) 矩阵 M,跑 bi-clustering(SciPy `bicluster.SpectralCoclustering` 或者直接 `sklearn.cluster.KMeans` 在 stargazer embedding 上),把"和 r₀ stargazer 高度共星"的可疑群体识别出来。

**F3. 时间序列突变点检测(便宜、即时)**

对仓库的 stars-per-day 时间序列 s(t),用:
- PELT(Pruned Exact Linear Time)或 BOCPD(Bayesian Online Change Point Detection)检测突变点;
- 突变点处计算 "fake fraction":FF(t) = (s(t) − μ̂_baseline(t)) / s(t) ∈ [0,1];
- 如果突变点处 stargazer 群体 F1 平均得分异常高,几乎可断定刷量。

可以用 `ruptures` Python 包,几十行代码,实时性强,适合浏览器扩展弹窗"⚠️ 此仓库 2024-07-12 出现可疑刷量,占该周 star 的 73%"。

**F4. 真实 star 计数 effective_stars**

$$
\text{effective\_stars} = \sum_{u \in \text{stargazers}} \text{trust\_weight}(u)
$$

这把 star 从计数指标变成 trust-weighted 指标。比 stars 更接近"真实喜欢/使用此项目的人数"。同样的换算可用于 followers / forks / watchers。

#### 2.3 复合打分公式

不要追求一个万能标量。AntiGitHubStar 应输出**结构化分项 + 一个对应场景的复合分**。沿用 OpenSSF Scorecard 的"先打 0–10,再加权"思路:

$$
\text{Q} = \frac{\sum_i w_i \cdot S_i}{\sum_i w_i}, \quad S_i \in [0,10], \; w_i \in \{2.5, 5, 7.5, 10\}
$$

推荐的两个 profile:

**profile = "dependency"(我要不要在生产环境用这个包)**

| 信号 i | Sᵢ 计算 | wᵢ |
|---|---|---|
| Maintained(<90 天有活动) | OpenSSF Maintained | 10 |
| Scorecard 安全分 | api.scorecard.dev aggregate | 10 |
| Dependents log10 | min(10, log₁₀(dependents)×2) | 10 |
| Bus factor | min(10, bus_factor × 2) | 7.5 |
| CVE 严重程度 | 10 − Σ severity_weight | 7.5 |
| 测试存在 + CI 绿率 | (has_test ? 5:0) + 5×ci_pass_rate | 5 |
| **effective_stars / stars** | 用 §F4 计算,trust_ratio = effective_stars/stars,Sᵢ = 10×trust_ratio | 5 |
| 文档完整度 | health_percentage / 10 | 2.5 |

**profile = "learn"(我要不要学习/抄这个项目的代码)**

| 信号 | Sᵢ | wᵢ |
|---|---|---|
| 代码量适中 (1k < LoC < 200k) | 高斯式打分 | 10 |
| 文档完整 | health % | 10 |
| 提交频率 | 最近 365 天 commit > 50 | 7.5 |
| 主语言匹配用户技能 | 用户配置 | 7.5 |
| Contributor 多样性 | log₁₀(contributors)×3 | 5 |
| effective_stars/stars | trust 折扣 | 2.5 |

#### 2.4 反作弊检测方法的主流方法概览(简要)

| 方法族 | 代表 | 优势 | 局限 |
|---|---|---|---|
| 启发式规则 | Dagster simpler_model;StarScout low-activity heuristic | 廉价、可解释 | 对手适应快 |
| 时间序列突变点检测 | PELT / BOCPD on stars-per-day | 实时、可用前端 | 仅检测刷量"窗口",不识别"细水长流"的高仿账号 |
| 二部图同步性 / 社区发现 | CopyCatch (Beutel WWW'13); StarScout lockstep; SynchroTrap (Cao SOSP'14) | 检测组织化刷量 | 算力要求高(40 TB BigQuery) |
| 账号 embedding 聚类 | Dagster complex model(无监督聚类同活动日 + 总 repo 数);Astronomer(stargazer 终身贡献加权) | 可识别高仿账号 | 需要大量账号特征 fetch,GitHub API 速率限制痛 |
| 监督学习分类器 | Du et al. 2020 用 RF | 上限高 | 需要标注数据;对抗易绕过 |

对学生项目,推荐路径:**F1+F3 默认开启 → 对高 star 仓库选择性跑 F2 离线分析 → V1.0 引入 GNN 在 stargazer-repo 二部图上做半监督**(连接 AI 兴趣)。

---

### 第三部分 产品方案:AntiGitHubStar 怎么落地

#### 3.1 产品形态对比

| 形态 | 开发难度 | 分发难度 | 用户群 | 数据获取 | 推荐度 |
|---|---|---|---|---|---|
| **浏览器扩展(覆盖 GitHub 页面)** | 中(MV3 + content script + 后端 API) | 低(Chrome Web Store 审核 1–3 天) | 个人开发者,直接命中"我正在看这个仓库要不要用"的决策点 | 部分前端调 GitHub API,部分调你自己的 backend(评分计算放后端) | ⭐⭐⭐⭐⭐ |
| 独立网站 / 排行榜 | 高(需要持续爬全网 top N、需要 ClickHouse 量级数据库) | 低(SEO 容易) | 多人比较项目时 | 需要后端持续运行 | ⭐⭐⭐ |
| CLI 工具 / API | 低 | 中(npm/cargo/pip 发包) | 集成到 CI / 选型脚本 | 单仓库实时 GraphQL 即可 | ⭐⭐⭐⭐ |
| VS Code / JetBrains 插件 | 中-高 | 中 | 写代码时挑依赖 | 同 CLI | ⭐⭐ |
| GitHub Action(PR/Issue 自动评分) | 低 | 低(Marketplace) | 仓库 owner 自评 | 同 CLI | ⭐ (用户需求弱) |

**推荐组合**:核心 = CLI/API(评分引擎) + 浏览器扩展(消费层)。这两者复用同一份后端,前者把你的精力投入到算法和可重现性,后者解决分发和 demo。Demo 一发,导师和招聘都能直观看到价值。

#### 3.2 技术栈

**数据源(免费起步)**:
- **GitHub REST/GraphQL API**:5,000 points/h(GraphQL)+ 5,000 reqs/h(REST)/ PAT。次级限制:同一 endpoint 不超过 900 points/min(REST)/ 2,000 points/min(GraphQL);100 并发上限(共享);secondary rate limit 触发后 retry-after 头要遵守。最佳实践:GraphQL 优先合并字段;`If-Modified-Since/ETag` 拿 304 不计配额;poll 改 webhook;ID 缓存 + LRU。
- **GH Archive**:免费 JSON 落地 → 2011 至今 6.7B 事件,7.5B 行;BigQuery 公共数据集 `githubarchive` 每月 1 TiB 免费(StarScout 跑全网要 20–60 TB,远超免费配额——所以学生项目只对"目标仓库的 stargazer"反查,不跑全网)。
- **ClickHouse Playground** (`play.clickhouse.com`):github_events 表 7.5B 行实时可查、不收费、可用 HTTP POST 提交 SQL,返回 JSON。**对学生而言这是最大的礼物**——可以直接 SQL 查任意仓库的 watch event 时间序列,而不用 BigQuery 信用卡。
- **deps.dev / ecosyste.ms**:依赖、下载、advisory,免费 REST。
- **OSV.dev**:CVE,免费。
- **OpenSSF Scorecard REST API**:`api.scorecard.dev/projects/github.com/{o}/{r}`,免费,有 CDN 缓存。
- **OSS Insight TiDB**:作为对照参考,可以从这里抓 baseline 排行。

**速率限制解决方案**:
- 单 PAT 不够 → 用 GitHub App,scale with installed repos;
- 不可避免要爬大量 stargazer → 引入 token pool + 漏桶限速 + 持久化缓存(Redis or sqlite + ETag);
- 大批量 stargazer 分析 → 离线走 ClickHouse `WatchEvent` 表,不用 REST。

**后端语言**:你已有强 C++/算法基础,推荐:
- **Go**(首选):简单的并发模型(goroutine + channel)非常适合"并发拉 stargazer + 速率限制 + 写入 Postgres";生态成熟(go-github、sqlc、bun ORM);criticality_score 本身就是 Go 写的可参考;编译为单文件 binary 易分发 CLI。
- **Rust**(更高门槛但收益大):tokio + reqwest + sqlx 性能极佳;可以编译为 WASM 给浏览器扩展直接跑,避免后端瓶颈(把 F1 启发式离线打包成 WASM blob,前端可独立检测);scorecard 已经在做相关探索。
- Python 只用于 jupyter notebook 探索 + ML 训练(sklearn / pytorch);**不建议作主语言**,因为单仓评分需要并发拉几百个 stargazer,异步 Python 写起来不如 Go 简洁。
- C++:不推荐作主语言(REST/JSON 生态薄),但你可以把核心打分函数(用 Eigen 等)做成 native 加速,Go 通过 cgo 调用——这是个写技术博客的好点。

**存储**:
- **PostgreSQL** 起步:< 1000 万行用 PG 完全够;表 `repos / stargazers / star_events / scores`,扩展 pg_partman 做分区。
- **ClickHouse**(进阶 V0.3+):若要做全仓库历史分析,clickhouse-server 本地拉起来,直接导入 GHArchive 月度文件。学生 VPS 一台 8GB 即可处理千万级 events。
- **DuckDB**(单机离线):StarScout 仓库自带 `scripts/local/README.md`,用 DuckDB 直接查 GHArchive Parquet,免 BigQuery 费用。极适合在自己笔记本上跑 lockstep 算法。

**评分算法:加权打分 vs ML**

| 路径 | 适合阶段 | 优劣 |
|---|---|---|
| 加权打分(linear / log-norm) | V0.1–V0.7 | 可解释、易调权重、用户可关闭某些信号、可以发文用 ablation 证明每一项的贡献 |
| GBDT(LightGBM, XGBoost) | V1.0 | 需要 ground truth(用 StarScout 的 fake repo 列表 + GitHub 删除列表作为正样本) |
| GNN(图神经网络) | 研究方向 | stargazer-repo 二部图天然适合 GraphSAGE / R-GCN;可作硕士选题伏笔 |

打分函数应满足两条工程性:**单调性**(指标变好,分应不降)和**可解释性**(可以打印分项贡献,像 Snyk Advisor 那样)。

**部署**:
- **Cloudflare Workers + D1/KV**:对单仓库即时评分场景接近完美,免费 100k req/天,全球 < 50ms;
- **Vercel**:前端 + edge function 部署一站式;
- **VPS(学校 / 腾讯云学生机 / Hetzner CX11)**:跑后端 worker、Postgres、定时 cron;
- **GitHub Pages**:扩展的 marketing 站。

#### 3.3 MVP 路线图

每个阶段的工作量按"业余,每周 10–15 小时"估算。

| 版本 | 时长 | 目标 | 关键交付 | 难点 |
|---|---|---|---|---|
| **V0.1** | 3 周 | CLI 单仓评分 | `antighstar repo owner/name` 输出 JSON 含 effective_stars / scorecard_aggregate / dependents / bus_factor;只调 GitHub GraphQL + Scorecard API + deps.dev,不需要自己存储 | rate limit 处理;trust_weight 启发式调参 |
| **V0.2** | 2 周 | F1 启发式 + F3 突变点 | 加 ruptures 突变点检测,输出"可疑刷量窗口列表"。CLI 增加 `--explain` 打印每项 | 突变点假阳性多,需要 baseline 平滑 |
| **V0.3** | 3 周 | Web 后端 + API | 把 CLI 拆成 Go binary + HTTP server,Postgres 存仓库历史评分;`api.antigithubstar.dev/v1/repo/{o}/{r}` | 缓存策略 |
| **V0.4** | 3 周 | 浏览器扩展(Chrome/Edge) | 在 GitHub 仓库页 sidebar 注入面板:综合分、effective_stars、trust_ratio 直方图、突变点标记、维度雷达图 | MV3 跨域 CSP;UI 设计 |
| **V0.5** | 2 周 | F2 离线 lockstep 检测 | 本地 DuckDB + GHArchive 6 个月窗口跑 CopyCatch;离线生成 `suspicious_repos.csv`,API 增加 `lockstep_score` | 算法实现 + 性能 |
| **V0.7** | 4 周 | 排行榜网站 / 自定义 profile | 一个公共网页能输入仓库 URL 实时评分;支持自定义权重(dependency / learn / security profile);贡献 awesome list | 前端工作量 |
| **V1.0** | 6 周 | ML 模型 + 论文/作品集 | GBDT 用 StarScout 公开数据集 + Stargazers Ghost Network IoC 训练分类器,benchmark vs 启发式;写一篇 4 页 short paper 投 MSR Tool Showcase | ML 经验、写论文 |
| **V2.0(选做)** | 多月 | GNN + 嵌入式可视化 | 在 stargazer-repo 二部图上跑 GraphSAGE;Three.js 把可疑社团可视化;若你想做嵌入式 demo,可以把核心评分算法移植到 RP2040 / ESP32 + 小屏(对接你的嵌入式兴趣)——演示性强,实用性弱,但作品集很亮眼 | 算法 + 硬件 |

#### 3.4 现有竞品与盲区

| 竞品 | 功能 | 与 AntiGitHubStar 的关系 |
|---|---|---|
| star-history.com | star 时间曲线 | 只做可视化,不打分、不识假;**你的扩展可以完全包含其功能** |
| StarTrack-js | 类似 | 同上 |
| Trendshift | 替代 GitHub Trending,用"daily engagement"算分 | 黑盒、不解释、不反作弊;你的差异化:开源 + 反作弊 + 可解释 |
| bestofjs | JS 限定 curated list | 单生态、人工策展,无打分公式 |
| ghtopdep / Github-Ranking | star 排行 | 同 GitHub 原生,无反作弊 |
| Gitstar Ranking | top 10k 排行 | 同上 |
| OSS Insight (PingCAP) | 全方位 analytics + LLM 自然语言查询 | 强劲的对照,但定位是"分析平台",不是"质量评分";不做反作弊。**很好的灵感来源** |
| Astronomer (Ullaakut) | 单仓库 stargazer trust 等级(A–E) | 与你的 F1 思路高度重合,**但 2019 后维护停滞、用废弃的 GitHub v4 字段**;复活/改良它是非常合理的切入点 |
| Snyk Advisor | 包级别四档(Influential/Recommended/Sustainable/Limited/Inactive) | 商业、闭源、按生态(npm/PyPI/Maven);你的差异:repo 级、开源、反作弊、可自托管 |
| OpenSSF Scorecard | 安全姿态 18 项 | 不是竞品,而是必须集成的数据源 |
| OpenSSF Criticality Score | importance 0–1 | 同上 |
| ecosyste.ms Dashboard | 跨生态 metrics + facets | 数据源 + UI 对照 |
| Dagster fake-star-detector | Dagster 教程级单仓库检测 | 算法直接可借鉴(Apache 2.0) |
| StarScout (hehao98) | 学术级全网检测 | 算法和数据集可借鉴(论文配套) |

**差异化结论**:
1. **没有一个开源、单一界面、为消费者(下游开发者)设计、同时融合"反作弊 + 多维质量 + 安全"的工具**。Astronomer 维护停滞、Snyk 闭源且只看包、Scorecard 只看安全、Trendshift 黑盒。
2. **没有针对中国市场刷 star 模式做过专门刻画**(套餐分散投递、淘宝服务质量分级)——这正是中国学生做该项目的天然优势。
3. **浏览器扩展形态尚无人做**——所有现存工具要么是网站要么是 CLI。

#### 3.5 学术发表、竞赛与作品集潜力

- **MSR Mining Software Repositories** 2026/2027 的 Data and Tool Showcase Track / Junior PC,4 页 short paper,完美匹配。需提交 reproducible artifacts(你的 ClickHouse query + 启发式参数 + 数据)。
- **ICSE Companion (NIER / Student Research Competition)**:本科生可投 SRC poster,Hao He(StarScout 一作)就是 CMU 博士生,2026 ICSE 论文为你提供了完美的 baseline 和引用对象。
- **NDSS Symposium**(信安方向):若把焦点从"质量评分"转到"恶意仓库早期发现",路径是 effective_stars 异常 + 文件实体提取(release 里的可执行文件,YARA 规则) → 用 Stargazer Ghost Network 公布的 IoC 当 ground truth,验证你能在 ban 之前 N 天检测出来。这与你的信安专业完美吻合。
- **国内竞赛**:
  - **互联网+(中国"互联网+"大学生创新创业大赛)**:有"高教主赛道—创意组",一个完成度高的开源工具 + 真实 demo 完全够格(过去几年获奖项目里"开发者效率工具"是常见类目);
  - **挑战杯(全国大学生课外学术科技作品竞赛)**:科技发明 II 类(有较高技术含量);
  - **CCSP / 全国大学生信息安全竞赛(信安赛)**:作品赛"信息安全保障类"作品,你的项目天然契合"软件供应链安全"主题;
  - **GitHub Campus Experts / OpenAtom 开源大赛**:近年这类赛事开始重视独立开源项目。
- **作品集 & 简历**:这个项目能同时展示——
  - 系统能力(后端 / API / 数据库)
  - 算法能力(图算法 / 时间序列 / 启发式 + ML)
  - 安全意识(供应链)
  - 工程审美(可解释打分而非黑盒)
  - 开源运营(你自己的 GitHub 仓库就是 case study,因为别人会用 AntiGitHubStar 评 AntiGitHubStar 自己!)

- **与课程结合**:
  - **离散数学**:二部图(stargazer-repo)、社区发现、Spearman 秩相关、PageRank-like 的递归权重;
  - **操作系统**:速率限制 / 并发 / 缓存 / 反压;
  - **AI(自学)**:无监督聚类、change point detection、GBDT、GNN;
  - **C++/嵌入式**:V2 可以把核心打分做成 native 库,甚至放在嵌入式设备上做物理 dashboard(显示你 watch 的仓库实时分数)。
  - **信息安全主线**:供应链攻击 / 恶意包检测 / Sigstore / SBOM,本项目都自然涉及。

---

## 关键实现速查表(写代码前直接用)

#### Repo 评分 GraphQL 模板(尽量一次取齐,减少配额)

```graphql
query RepoSnapshot($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    createdAt pushedAt updatedAt isArchived isFork
    stargazerCount forkCount watchers { totalCount }
    primaryLanguage { name }
    licenseInfo { spdxId }
    diskUsage
    defaultBranchRef {
      target { ... on Commit {
        history(first: 0) { totalCount }
      }}
    }
    issues(states: OPEN) { totalCount }
    issuesClosed: issues(states: CLOSED) { totalCount }
    pullRequests(states: OPEN) { totalCount }
    releases(first: 5, orderBy: {field: CREATED_AT, direction: DESC}) {
      totalCount nodes { createdAt isDraft tagName }
    }
    repositoryTopics(first: 20) { nodes { topic { name } } }
    object(expression: "HEAD:README.md") { ... on Blob { byteSize } }
  }
}
```

成本约 1 point。CommUnity Profile 走 REST `/repos/{o}/{r}/community/profile` 还要 1 点。Scorecard aggregate 走外部 API,不计 GitHub 配额。

#### 反作弊(F1)伪代码

```python
def trust_weight(user_node, star_event):
    flags = 0
    if user_node.createdAt > "2022-01-01": flags += 1
    if user_node.followers.totalCount < 2: flags += 1
    if user_node.following.totalCount < 2: flags += 1
    if user_node.publicGists.totalCount == 0: flags += 1
    if user_node.repositories.totalCount <= 4: flags += 1
    if (not user_node.bio and not user_node.websiteUrl
        and not user_node.email and not user_node.twitterUsername): flags += 1
    if user_node.avatarUrl.endswith("?v=4") and not user_node.avatar_custom: flags += 1
    if abs((star_event.t - user_node.createdAt).days) < 1: flags += 2
    c = user_node.contributionsCollection
    if (c.totalCommitContributions == 0
        and c.totalIssueContributions == 0
        and c.totalPullRequestContributions == 0): flags += 2

    if flags >= 6: return 0.05
    if flags >= 3: return 0.5
    return 1.0

def effective_stars(stargazers, star_events):
    return sum(trust_weight(u, e) for u, e in zip(stargazers, star_events))
```

#### 突变点检测(F3)伪代码

```python
import ruptures as rpt, numpy as np
def detect_star_spikes(daily_stars: np.ndarray):
    # daily_stars: shape (T,) over last 2 years
    algo = rpt.Pelt(model="rbf").fit(daily_stars)
    breakpoints = algo.predict(pen=10)
    spikes = []
    for i in range(len(breakpoints)-1):
        s, e = breakpoints[i], breakpoints[i+1]
        seg = daily_stars[s:e]
        baseline = np.median(daily_stars)
        if seg.mean() > 5 * (baseline + 1):
            spikes.append({"start": s, "end": e, "mean": float(seg.mean())})
    return spikes
```

#### ClickHouse 一句话查任意仓库 stargazer 共星表

```sql
SELECT actor_login, repo_name, count() AS cnt
FROM github_events
WHERE event_type = 'WatchEvent'
  AND actor_login IN (
    SELECT actor_login FROM github_events
    WHERE event_type='WatchEvent' AND repo_name = 'OWNER/NAME'
  )
  AND created_at > now() - INTERVAL 6 MONTH
GROUP BY actor_login, repo_name
HAVING cnt >= 2
ORDER BY actor_login;
```

这是 lockstep 的最朴素版本——同一组用户在 6 个月内对相同仓库重复点赞。可直接在 play.clickhouse.com 跑。

---

## Caveats(必须诚实说出来)

1. **假阳性是政治问题,不是技术问题**。StarScout 论文用整段篇幅讨论 ~180 个误判的伦理风险——他们因此选择不公开点名个别仓库。你的项目作为消费者侧工具问题更敏感:如果直接在 GitHub 页面打"⚠️ 此仓库 80% star 为虚假",会迅速引起仓库维护者反弹甚至法律风险。**建议**:V0.x 不向公众发布判断结果,只对查询者显示;成熟后采用 StarScout 的策略,只发统计、不点名,或者只点名已被 GitHub 删除的仓库(那等于事后确认,几乎无风险)。
2. **GitHub 政策灰区**。GitHub TOS 不禁止你抓自己看到的公开数据,但反作弊涉及大量 stargazer profile 抓取,要遵守 robots / rate limit / 不重新分发原始用户数据。建议把 stargazer 数据匿名化(只存 hash + 启发式 flag)。
3. **算法的对抗适应**。Dagster 的启发式发布后,vendor 立刻调整(更老的账号、更分散的时间)。你的项目必须设计成可热更新规则、可定期重训。把这部分写入 README 的"how to contribute new rule"。
4. **数据时效**。GHArchive BigQuery 有 1–2 小时延迟,ClickHouse playground 几分钟内更新;Stargazer API 调用结果不一定立刻反映 GitHub 已删除账号(404)——这会让 trust_weight 短期偏低。
5. **本报告中的若干数据来自非学术二手来源**(36Kr、startuphub.ai、Medium、awesomeagents.ai 等),这些来源对 CMU StarScout 论文的事实(600 万 fake stars、22,915 仓库、16.66% 比例)转述基本一致,与一手论文 arXiv:2412.13459 自洽;但价格、VC 反馈环、Y Combinator 案例(Lovable / Pangolin / Browser-use)等数字来自单一二手来源(awesomeagents.ai、agent-wars.com、ROSS Index),没有独立证实,**应在正式投稿/演讲前做二次核实**(直接看 Redpoint 博客原文 / Crunchbase 融资记录)。
6. **学术规范**:Hao He 的 ICSE'26 论文版本号在 v1(arXiv 提交,4.5 million fake stars)与 v2(更新到 6 million)之间发生变化,本报告统一以最新 v2 数字为准;若你写论文应直接引用 ICSE'26 正式 proceedings 版本号、并用 He et al. 全名标注。
7. **关于 star 与代码质量"强烈不相关"的断言**应慎用。Naveed (JCBI 2022) 是单刊单作者样本量有限的研究;NDSS 2024 "Fault in Our Stars" 报告 star 与下载量相关系数 0.14–0.47,意味着"相关但弱",不是"完全无关"。准确的措辞应是"star 是 popularity 的弱代理,作为质量 / 安全 / 实际使用的单一代理变量不可接受"。
8. **本项目能否商业化**:不建议想着卖钱。免费、开源、被引用,作为简历和保研/留学敲门砖的价值远高于变现价值。一旦商业化,你将进入与 Snyk、Sonatype、Socket、Endor Labs 等亿美元公司直接竞争的市场。