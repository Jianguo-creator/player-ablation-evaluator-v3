# player-ablation-evaluator v3.1.2

一个可安装到智能体 `skills/` 目录的足球球员消融评估 Skill：先把位置标签降级为假设，再按角色建立属性域、做单维/分组消融、上下文调整、概率化定位和不可替代性判断，最后给出证据等级、限定条件与证伪条件。

**v3.1 的核心升级：从“只规定分析协议”升级为“分析协议 + 真实数据采集工具包”。** 项目新增 `sources/` 四个来源的真实数据连接器：懂球帝、直播吧、Wyscout、Sofascore。采集器只读取公开或用户已授权的接口，不内置样例球员数据；每次调用都以 JSON 信封返回数据与证据，失败时返回真实错误状态，绝不用模拟数据填补。

**v3.1.2 的更新：新增可插拔检索逻辑模块 `retrieval/`。** 该模块把数据源分层、消融属性到规范字段的映射、覆盖率门控、证据分级、冲突裁决、缺口报告与脱敏审计日志固化为可执行协议，并输出推理侧可直接消费的 `available / degraded / gap / conflict` 状态。检索协议、采集器 `schema_version`、可视化 Schema 与示例图、Skill 版本统一为 `3.1.2`；消融模型与权重未改写。本版未新增联网采集接口或新的实测结果，3.1.0 的四源联调边界继续有效。

> **它不是“官方数据包”，也不承诺全量。** 四个来源都是第三方平台；懂球帝/直播吧是公开网页或网页 API（非官方 SDK），Sofascore 是公开网页 API 且可能被 Cloudflare 拦截，Wyscout 是需有效授权账号的商业 API。

## v3.1 系列新增能力一览（3.1.0 实测基线）

| 来源 | 接入方式 | 可取内容 | 2026-12-20 本机实测状态 |
|---|---|---|---|
| 懂球帝 | 匿名公开网页 API，`dqd` 子命令 | 足球赛事目录、球员榜单类型、球员榜单/赛季数据（`all` 汇总全部类型）、按 UTC 日期的重要比赛、积分榜、赛季赛程、单场详情/阵容/事件 | **可达**：2026-12-20 联调中赛季 `27502` 实取 286 个足球赛事条目、47 种榜单类型、全部 47 类榜单去重合并 410 名球员（`complete=true`、`failed_types=[]`）、20 行积分榜、38 轮 380 条赛程；指定 UTC 日实取 25 场足球比赛；单场 `54522402` 取得 36 名球员、概览统计与事件 |
| 直播吧 | 匿名公开网页，GB18030 解码，`zb` 子命令 | 首页足球赛程、足球新闻列表、新闻正文/图片/元数据 | **可达**：实取首页当前展示的 40 条足球赛程；新闻页有 577 个候选链接，本次限制返回 5 条；真实文章成功解析 2 段、139 字符、1 张图。数量随首页展示内容变化 |
| Wyscout | 官方 REST API v3，Basic Auth，`wyscout` 子命令 | 球员/球队搜索、球员档案、指定赛事赛季高级统计、比赛列表、生涯、转会、阵容、赛季球员分页 | **本机无授权凭证，未实测成功取数**；无凭证时返回 `auth_required` 且不发请求（已用假 HTTP 客户端测试鉴权、分页、失败与脱敏） |
| Sofascore | 公开网页 API，`sf` 子命令 | 搜索、球员档案、指定赛事赛季统计、近期比赛、转会、原始热区 JSON | **本机实测搜索 HTTP 403（Cloudflare 等拦截），未取得真实数据**；不绕过反爬，失败如实返回。需在可访问网络或用户授权环境重试 |

`bundle` 子命令把四个来源按 section 合并为一个带覆盖状态、失败原因与缺口的采集包，便于一次记录“成功 / 空结果 / 失败 / 未请求 / 需鉴权”。3.1.0 发布时的真实联调脚本共 12 项检查：10 项通过（懂球帝 7 项、直播吧 3 项），2 项为外部受限缺口（Wyscout 无授权凭证、Sofascore HTTP 403），记录了 60 次真实网络响应；3.1.2 沿用这份实测基线，没有将旧日志改写为新版实测。

## 安装到智能体

1. 获取本项目目录（Git clone 或复制）。
2. 将整个项目目录复制或软链接到智能体的 skills 目录，并保持目录名与 frontmatter `name` 一致：
   ```bash
   # 示例：按你所用的智能体调整目标路径
   cp -R player-ablation-evaluator-v3 ~/.agents/skills/player-ablation-evaluator
   ```
   Windows PowerShell 示例：`Copy-Item -Recurse .\player-ablation-evaluator-v3 "$HOME\.agents\skills\player-ablation-evaluator"`。
3. 确认入口文件是目标目录下的 `SKILL.md`，且 frontmatter 的 `name` 为 `player-ablation-evaluator`、`version` 为 `3.1.2`。
4. 若智能体支持命令行执行，直接在项目根目录运行 `python -m sources.cli --help`；不执行工具也可以只读 `SKILL.md` 作为分析规范使用。

运行环境：Python 3.10+（实测 3.13）；标准库即可运行采集器与测试。只有生成热图/概念图时才需要 `matplotlib` 与 `numpy`（见 `visualization/requirements.txt` 或下方可视化说明）。

## 触发语示例

- “按 v3.1 评估【球员】本赛季的功能类型和不可替代属性，先取真实数据。”
- “用消融方法比较【球员 A】和【球员 B】；用懂球帝、直播吧、Wyscout、Sofascore 取数并列出缺口。”
- “判断【球员】能不能从边锋改打翼卫/中场，缺少的数据请实际抓取。”
- “分析【球员 A】与【球员 B】能否共存，找两名现役类比。”
- “用四源实取数据解释【球员】换帅后的体系依赖，并给出证据等级。”
- “把这份真实数据做成热图；没有坐标就只做带水印的概念热区图。”
- “先按 retrieval/ 的检索协议生成可审计检索包和缺口报告，再评价【球员】的不可替代属性。”

## 真实数据采集快速开始

所有命令在项目根目录执行。先看帮助：`python -m sources.cli --help`；各来源：`python -m sources.cli dqd --help`、`zb`、`wyscout`、`sf`、`bundle`。

通用选项：`--output/-o FILE` 将 JSON 写入 UTF-8 文件；`--evidence-dir DIR` 保存真实原始响应快照与 SHA-256；`--timeout N` 单请求超时秒数（默认 30）。成功 JSON 的 `evidence.records` 列出每次请求的状态、耗时、哈希等；证据中的 URL 会脱敏凭据与敏感查询值。退出码 0 表示信封生成并成功取到数据，非 0 表示失败或 `ok=false`。

### 1) 懂球帝（匿名）

```bash
python -m sources.cli dqd competitions --output out/dqd-competitions.json
python -m sources.cli dqd ranking-types --season-id <season_id> --output out/dqd-ranking-types.json
python -m sources.cli dqd player-stats --season-id <season_id> --types all --player "<球员名或 person_id>" --evidence-dir evidence
python -m sources.cli dqd matches --date 2026-12-20 --output out/dqd-matches.json
python -m sources.cli dqd standings --season-id <season_id> --output out/dqd-standings.json
python -m sources.cli dqd schedule --season-id <season_id> --output out/dqd-schedule.json
python -m sources.cli dqd match --match-id <match_id> --evidence-dir evidence
```

- `player-stats` 的 `--types` 接受逗号分隔类型或 `all`（默认 `goals,assists,rating`）；`--player` 仅过滤，不改原始数值。
- `season_id` 必须来自 `competitions` / `ranking-types` 的真实响应，不要猜。
- `all` 若部分榜单失败，结果标记 `partial=true` 并列缺口，不会把缺失榜单当 0。

### 2) 直播吧（匿名）

```bash
python -m sources.cli zb schedule --output out/zb-schedule.json
python -m sources.cli zb schedule --date 2026-12-20 --output out/zb-schedule-1220.json
python -m sources.cli zb news --limit 50 --output out/zb-news.json
python -m sources.cli zb article --url "https://news.zhibo8.com/.../<article>.htm" --evidence-dir evidence
```

- 赛程/新闻只解析直播吧白名单域名与合法文章 URL；非白名单、非文章路径在发请求前即拒绝。
- 页面结构变化返回 `schema_changed`，不输出半真半假的记录。

### 3) Wyscout（需授权）

仅从环境变量读取，不要把密码写入命令、文件或聊天：

```bash
# 由用户在自己的安全终端/密钥管理器中设置；示例只展示变量名
# WYSCOUT_USERNAME / WYSCOUT_PASSWORD（可选 WYSCOUT_BASE_URL，须为 https 或显式授权的本地兼容网关）
python -m sources.cli wyscout search --query "<球员名>" --obj-type player --output out/wy-search.json
python -m sources.cli wyscout player --player-id <wy_id> --evidence-dir evidence
python -m sources.cli wyscout advanced-stats --player-id <wy_id> --comp-id <comp_id> --season-id <season_id>
python -m sources.cli wyscout matches --player-id <wy_id> --season-id <season_id>
python -m sources.cli wyscout career --player-id <wy_id>
python -m sources.cli wyscout transfers --player-id <wy_id>
python -m sources.cli wyscout squad --team-id <team_id> --season-id <season_id>
python -m sources.cli wyscout season-players --season-id <season_id> --page 1 --limit 100 --pages 10
```

- 无凭证：返回 `auth_required` / `missing_credentials`，不发任何请求。
- 401/403：返回 `auth_failed` 或上游错误，不把拒绝当“无数据”。
- 本项目只有授权契约测试，**尚无真实 Wyscout 响应样本**；遇到 `schema_changed` 请保留信封与快照，不要手改成想要的结构。

### 4) Sofascore（公开但可能受限）

```bash
python -m sources.cli sf search --query "<球员名>" --evidence-dir evidence
python -m sources.cli sf player --player-id <id>
python -m sources.cli sf player-stats --player-id <id> --tournament-id <tid> --season-id <sid> --stat-type overall
python -m sources.cli sf player-events --player-id <id> --page 0
python -m sources.cli sf player-transfers --player-id <id>
python -m sources.cli sf player-heatmap --player-id <id> --tournament-id <tid> --season-id <sid>
```

- 本机实测 `sf search --query "Erling Haaland"` 返回 HTTP 403；请以命令实际 JSON 为准。
- `player-heatmap` 保留上游原始表示并附带“使用前必须确认坐标口径”的限制；它不是可以直接当真实热图坐标用的标准化文件，详见 `visualization/heatmap-spec.md`。
- 不实现验证码破解、Cookie 伪造、TLS 伪装、代理轮换等绕过手段。

### 5) 四源采集包

```bash
python -m sources.cli bundle \
  --dqd-season <season_id> --dqd-types all --dqd-match-date 2026-12-20 \
  --zb-news-limit 8 --zb-date 2026-12-20 \
  --wyscout-search "<球员名>" --sofascore-search "<球员名>" \
  --output out/bundle.json --evidence-dir evidence
```

`bundle` 把成功、空结果、失败、需要鉴权、未请求的 section 分别记录；也可追加 `--dqd-match-id`、`--zb-article`、`--wyscout-player`、`--sofascore-player` 等参数。它是“诚实覆盖清单”，不是“数据一定全”的承诺。

## 检索逻辑模块（v3.1.2 新增）

`retrieval/` 是插在采集器与推理之间的可插拔检索协议：它不是数据库或爬虫服务，不绕过任何访问控制，也不重新定义消融模型、权重或位置分类。安装时随整个项目复制即可；启用前先读 [retrieval/README.md](retrieval/README.md)。

- **来源登记**：[retrieval/sources.yaml](retrieval/sources.yaml) 登记 11 个 L0–L3 来源的能力、认证、覆盖、字段契约、已知缺口、默认证据等级和合规边界；懂球帝、直播吧按 L2 聚合来源登记，专业 API 字段以授权后的真实响应验收为准。
- **属性映射**：[retrieval/field-map.md](retrieval/field-map.md) 用 33 行映射把 8 个消融属性连接到 32 个规范字段，逐行规定定义、可接受层级、首选/备选源、缺失处理和证据上限。
- **覆盖与缺口**：[retrieval/coverage-matrix.csv](retrieval/coverage-matrix.csv) 是覆盖矩阵模板；`coverage_rate = non_null_count / expected_count`，≥0.8 可用，[0.5, 0.8) 降级，<0.5 或不满足门控的字段记 `gap`；分母未知不造数，真实零不当缺失。缺口报告见 [retrieval/gap-report-template.md](retrieval/gap-report-template.md)。
- **证据与冲突**：[retrieval/evidence-rules.md](retrieval/evidence-rules.md) 规定 A/B/C/D 可支持的结论强度、小样本与样本断层规则；[retrieval/conflict-resolution.md](retrieval/conflict-resolution.md) 规定先判口径可比，再按 `L0 > L1 > L2 > L3` 与同层规则裁决，不平均、不投票、不静默覆盖。
- **查询与日志**：[retrieval/query-templates.md](retrieval/query-templates.md) 提供球员信息、赛季统计、单场事件、热图、传球网络、防守、对抗/跑动、伤病/出场、多源交叉验证、缺口探测十类模板；[retrieval/retrieval-log.schema.json](retrieval/retrieval-log.schema.json) 约束脱敏审计日志；缓存与限流分别见 [retrieval/cache-policy.md](retrieval/cache-policy.md)、[retrieval/rate-limit-policy.md](retrieval/rate-limit-policy.md)。
- **推理侧接口**：每项属性只按 `status` 入模——`available` 正常加权；`degraded` 降权并标注；`gap` 不进入加权且不当 0；`conflict` 仅在已裁决时使用 `resolution.selected_value` 并降级，未裁决不进入加权。示例见 [retrieval/examples/query-example.json](retrieval/examples/query-example.json)（合成夹具，不是球员真实数据）。

## 数据证据与口径

- **来源性质**：全部是第三方数据。Wyscout 是经授权的商业 API；其余不是官方统计接口。报告中只能写“来自懂球帝/直播吧/Sofascore/Wyscout 的第三方数据”，不能称官方数据。
- **真实数据**：只指本次实际 HTTP 响应中取得的记录，或用用户提供的真实导出。`ok=true` 且有 `records`/`data` 才可使用；`records=[]` 只能说明该次响应无记录。
- **证据快照**：`evidence.records[*].sha256` 对原始响应字节计算；`EvidenceRecorder` 会脱敏请求 URL。不要把账号密码、Cookie、Auth 头写进任何输出或 Git。
- **证据等级**：A 为可复核的逐事件/追踪+明确口径+稳定样本；B 为可复核的结构化聚合/统计（如真实高级统计、榜单、积分榜）；C 为网页文本/概览/单一二手转述；D 为合成/概念演示。具体字段与限制见 `data-dictionary.md`。
- **不混口径**：不同平台对“出场、评分、预期进球、对抗、推进、热区”的定义不同；未经校准不横向拼接或直接相加，不把某源没有的指标判为 0。
- **全量边界**：懂球帝 `player-stats --types all` 覆盖接口目录内可取得的全部榜单（单榜失败会显式标为 partial）；直播吧只解析首页当前展示赛程与可见新闻；Wyscout 全量受授权、赛季 ID、分页参数和配额限制；Sofascore 受访问控制限制。

## 目录说明

```text
player-ablation-evaluator-v3/
├── SKILL.md                         # Skill 主协议（v3.1.2）：原则、四源采集入口、检索协议入口、消融、数学、子流程、可视化、检查表、禁止项、提示词
├── README.md                        # 安装、采集快速开始、验证与边界
├── LICENSE                          # MIT
├── .gitignore
├── changelog.md                     # 3.1.2、3.1.0 与 3.0.0 版本记录
├── data-dictionary.md               # 指标口径与四源 API 字段、证据等级
├── sources/                         # v3.1 真实数据连接器（仅标准库）：http/fetching/evidence + 四源 + bundle + cli
├── retrieval/                       # v3.1.2 可插拔检索逻辑：来源登记、字段映射、覆盖率、证据/冲突、缺口、缓存/限流、日志 Schema、检查表与示例
├── tests/                           # 离线单元测试（假 HTTP 客户端，38 个测试）
├── validation/
│   ├── validation-protocol.md       # 回测、回归、证伪、失败模式
│   └── live_data_check.py           # 四源真实联调检查脚本（不输出秘密；失败如实记录）
├── templates/                       # 主评估、转型、共存、类比、环境诊断、热图/逻辑图请求模板
├── checklists/quality-checklist.md  # 评估 + v3.1 采集质量门
├── visualization/
│   ├── visualization-spec.md / heatmap-spec.md / diagram-spec.md
│   ├── schemas/visualization.schema.json
│   ├── scripts/render_heatmap.py / render_diagram.py
│   └── examples/                    # 坐标合成演示、概念热区、Mermaid 示例与已渲染 PNG
└── examples/README.md
```

## 可视化说明

- **真实热图**：只有在拥有可追溯坐标数据、坐标系统、样本量、KDE/网格参数、色标与证据等级时，才用 `visualization/scripts/render_heatmap.py` 生成 PNG/SVG；示例 JSON 见 `visualization/examples/`。
- **无坐标时**：脚本默认报错并退出；显式 `--allow-conceptual` 且规格为作者给定分区时才生成带“非真实数据｜概念热区，非真实坐标数据”水印的概念图，不做假 KDE。合成演示数据必须保留“合成演示数据｜非真实数据”水印（仓库里的 PNG 就是这类演示，不是球员真实数据）。
- **逻辑图**：`render_diagram.py` 读取 Mermaid/DOT 或 JSON 包装规格，输出可渲染源码；渲染工具不可用时按“源码 → JSON → ASCII”降级。示例 `visualization/examples/diagram-example.mmd` 已通过官方 Mermaid 解析器验证（本机未完成浏览器截图，不代表缺少源码）。
- 依赖：`python -m pip install matplotlib numpy`。示例命令：
  ```bash
  python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json --output out/heatmap.png
  python visualization/scripts/render_heatmap.py visualization/examples/heatmap-conceptual-example.json --allow-conceptual --output out/conceptual.png
  python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd
  ```

## 验证方式

```bash
# 离线单元测试（不访问网络）
python -m unittest discover -s tests -t . -v

# 真实联调（会访问第三方站点；失败、403、无凭证都如实写入结果）
# 默认输出到被 .gitignore 忽略的 validation/evidence/live-check/（含原始快照）
python validation/live_data_check.py
# 如需留档，只把脱敏 summary.json 复制到 validation/live-runs/<UTC日期>/summary.json；
# 该目录不提交 snapshots/ 原始响应，尤其不要提交任何授权来源的原始导出。
```

`validation/live_data_check.py` 依次检查：懂球帝公开目录与真实联动（赛事、榜单类型、全榜单球员数据、积分榜、赛程、当日比赛、单场详情）、直播吧真实赛程/新闻及文章解析、Wyscout 凭证状态/真实搜索（若配置）、Sofascore 真实搜索。默认把 summary 与原始快照写入已被 `.gitignore` 忽略的 `validation/evidence/live-check/`；仓库只保留脱敏摘要 `validation/live-runs/2026-12-20/summary.json`。3.1.0 联调结果（3.1.2 沿用为基线，未改写历史日志）：10 项 pass、2 项 gap（Wyscout 缺凭证、Sofascore 403），无 fail。离线测试中的 HTTP 夹具只验证解析与安全契约，**不是真实数据**，不会写入任何球员报告。

3.1.2 的离线验证：38 个单元测试全部通过；Skill、采集器、可视化 Schema/渲染器、相关模板与验证文档及检索模块的当前版本声明统一为 `3.1.2`（历史 changelog 与旧实测记录除外）；检索来源 YAML、字段映射、覆盖矩阵与日志示例通过离线校验（0 error / 0 warning）；两份热图由 v3.1.2 渲染器重建，仍为带水印的合成/概念演示，不是真实数据。该版本没有重新执行外部站点的真实联调。

## 许可协议

MIT，见 `LICENSE`。数据归各来源平台与其许可条款所有；使用本项目采集或分析数据前，请遵守对应平台的服务条款、访问频率限制与数据授权范围。
