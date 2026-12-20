# 数据字典：球员消融评估指标口径

版本：3.1.0。本字典规定“指标需要怎样被定义和审计”，**不内置任何球员数值**。供应商标识、事件规则、坐标与公开页面的口径会变化；使用前必须记录供应商、数据版本/访问日期与原始字段。v3.1 新增 `sources/` 真实数据采集器与第 5 节四源字段映射；采集到的数据全部是第三方数据，不是官方统计。

## 1. 通用约定

### 1.1 每一行数据的元数据

`metric_id`、原始字段名、供应商/版本、访问日期、赛事、赛季/日期范围、球员与球队、每 90 分钟分母（总分钟还是有效出场）、首发/替补、位置/角色、对手、主客场、比分状态、坐标系统（若有）、缺失原因、样本量。没有这些元数据的关键数字不得进入结论表。

### 1.2 证据等级 A/B/C/D

证据等级评价的是“该条主张被当前证据支持的程度”，不是对球员能力的永久评级，也不是供应商品牌评级。

| 等级 | 含义 | 典型情形 | 可下的结论强度 |
|---|---|---|---|
| **A** | 强证据：定义透明、样本充分、覆盖/时期合适，并经独立来源或稳健规格交叉支持 | 多赛季/多来源一致、坐标与事件可复核、稳健性通过并做了必要语境调整 | 可给出较明确但仍有边界的条件性结论 |
| **B** | 中等证据：主要来源可靠、定义清楚，但样本、独立性或调整有限 | 单供应商完整赛季事件数据，未做或仅部分做语境调整 | 可给出条件性倾向，需列主要混杂 |
| **C** | 弱证据：间接/模型派生/单来源小样本/观察证据，可能有偏 | 单一赛季碎片分钟、专家观察、未校准的模型输出、初步追踪样本 | 只能作为假设或探索性线索，需明确不确定性 |
| **D** | 很弱或不可用：不足以支持真实球员结论 | 无数据、无口径、样本断层、合成演示、道听途说、无法核验的二手转述 | 不得作为真实结论证据；只能用于提问或演示 |

> 表中“证据上限”是采用该指标且其他条件理想时的最高等级；实际等级只能因样本、语境与稳健性下降，不能仅凭指标“高级”自动升为 A。多来源若共享同一上游供应商，不视为独立交叉。

### 1.3 归一化记法

- **P90**：明确分母后的每 90 分钟值，例如 `count / minutes * 90`；分母为零则不定义。
- **RP**：角色参照池内的稳健百分位（如中位数与 IQR 标准化后映射到 `[0,1]`）；参照池必须预先定义（联赛、赛季、位置/角色、最低分钟数）。
- **RZ**：稳健 z 分数 `(x - median) / (1.4826 × MAD)`，缩尾后经预先声明的单调压缩函数映射到 `[0,1]`；不得在验证集拟合缩放参数。
- **Log1p + RP**：计数型右偏指标先 `log(1+x)`，再做角色参照池百分位。
- **EB**：经验贝叶斯/分层收缩：小样本率向角色与联赛先验收缩，报告收缩前后值；不把收缩值伪装成原始观测。
- **Lg**：logit 变换后建模/标准化，仅用于率，需先处理 0/1 边界。
- 质量型指标需按“越高越好”转向；使用方式指标（位置、触球占比）只作语境/分层，不能直接当质量分。

### 1.4 缺失处理代码

- **M1**：不以 0 填补；先核对分母、位置定义与数据覆盖。若可假定随机缺失，用预声明的多重插补并传播不确定性；否则标为信息性缺失并降级。
- **M2**：样本低于预先声明的最低要求时不报点估计，仅列缺失与所需样本。
- **M3**：供应商/赛事没有该事件或追踪覆盖时，该指标对该角色无效，不参与 `S`、`I` 的域，不用代理指标暗中替代。
- **M4**：整场/整段无记录与真实为零严格区分；只对已确认“覆盖完整且事件为零”的观测记 0。
- **M5**：伤病/停赛/转会造成的样本断层分段报告，不把断层两端拼成连续样本。
- 权重覆盖不足的汇总规则见 [SKILL.md](SKILL.md) 第 5.4 节（默认 `c_min=0.70`，须预先声明）。

### 1.5 典型数据源（非可用性保证）

**事件/公开汇总**：StatsBomb Open Data（仅其公开覆盖赛事）、FBref（页面会标注底层数据来源，历史覆盖与字段随页面变化）、Understat（xG 派生，覆盖有限）、Wyscout/Stats Perform/Opta（商业授权，字段与事件定义按合同版本）、俱乐部官方赛报与联赛官方统计。  
**追踪/体能与站位**：SkillCorner、Second Spectrum、Hawk-Eye、Stats Perform 追踪产品、Metrica Sports Open Data 样本（商业/公开覆盖不同）。  
**阵容/可用性**：俱乐部/联赛官方名单与赛报、Transfermarkt（二手汇总，伤病日期非诊断）、可信媒体报道（仅作 C/D 级辅助）。  
任何来源都要遵守其许可与隐私要求；本项目的 MIT 许可不授予第三方数据的再分发权。

## 2. 指标表

| 指标 ID | 指标名 | 定义与关键口径 | 典型数据源 | 归一化 | 缺失处理 | 证据上限 |
|---|---|---|---|---|---|---|
| `minutes_played` | 出场分钟 | 正式比赛实际出场时间之和；分别列首发/替补、补时、加时口径；是多数 P90 的分母 | 官方赛报、联赛/供应商事件数据 | 原值 + 可用性占比；不直接作为能力 `f_d` | M1/M2/M5；不要用大名单未出场补 0 当“表现” | B |
| `appearances` | 出场次数 | 至少 1 分钟的正式比赛场次；单列首发次数；不把未出场替补算出场 | 官方赛报、供应商阵容 | P90 不适用；报告总次数与场均分钟 | M2/M5；伤病期单列 | B |
| `availability_rate` | 可用率 | `可出场名单/球队正式比赛场次` 或 `健康可用天数/窗口天数`，必须声明选择其一与口径 | 官方名单、可靠伤病记录 | 比例；按球队赛程与赛事分层，不做跨队简单排名 | M1/M5；原因未知记缺失并说明来源限制 | C |
| `npxg_per90` | 非点球预期进球 | 非点球射门在给定位置、角度、助攻方式等条件下的期望进球之和 / 分钟 × 90；模型因供应商不同 | StatsBomb/Understat/FBref 等标注的 xG 口径、商业事件数据 | Log1p + RP；按角色参照池；不混用不同 xG 模型 | M1/M2/M4；无机会记真实 0；低分钟收缩 | B |
| `xa_per90` | 预期助攻 | 每次传球成为助攻的期望概率/价值之和 / 分钟 × 90；与 xG 模型和事件定义绑定 | StatsBomb、Opta、Understat 等标注的 xA 口径 | Log1p + RP；记录模型版本 | M1/M2/M4；定位球是否计入需单列 | B |
| `shots_per90` | 射门频率 | 一线队正式比赛射门总数 / 分钟 × 90；区分点球、定位球、禁区内/外 | 事件数据、官方统计 | Log1p + RP | M1/M2/M4 | B |
| `progressive_passes_per90` | 渐进传球 | 完成传球使球向对方球门推进不少于来源阈值（如 10 m；阈值与起终点须记录）或进入更前场区域；供应商定义不一 | 事件坐标数据（StatsBomb、Opta 等） | Log1p + RP；区分边路开阔与中路紧凑区域 | M1/M2/M3；无坐标时不伪造 | B |
| `progressive_carries_per90` | 渐进带球 | 控球推进（带球位移）朝对方球门达到声明阈值或进入前场，且发生在连续控球内；与“带球总距离”不同 | 事件/追踪数据 | Log1p + RP；按角色与区域分层 | M1/M2/M3；追踪覆盖不足时标 C/D | B |
| `progressive_receptions_per90` | 渐进接球 | 接球后使球队控球向对方球门推进达到阈值或进入更前场的接球次数 / 分钟 × 90 | 事件坐标数据 | Log1p + RP；区分边/中与压迫状态 | M1/M2/M3 | B |
| `passes_into_final_third_per90` | 进入前场三区的传球 | 完成传球起点不在前场三区、终点进入前场三区的次数；斜传与界外球是否计入须声明 | 事件坐标数据 | Log1p + RP | M1/M2/M3 | B |
| `passes_into_penalty_area_per90` | 进入禁区的传球 | 完成传球终点位于对方禁区内的次数（是否含定位球/角球单列） | 事件坐标数据 | Log1p + RP；分开运动战/定位球 | M1/M2/M3 | B |
| `shot_creating_actions_per90` | 射门参与动作 | 导致射门的传球/带球等动作（含射门本身与否按供应商口径单列）/ 分钟 × 90 | 事件数据 | Log1p + RP；记录连续动作去重规则 | M1/M2/M3 | B |
| `touches_opp_penalty_area_per90` | 对方禁区触球 | 在对方禁区内触球（含控球与争抢的规则按供应商）次数 / 分钟 × 90 | 事件坐标数据 | Log1p + RP；与球队控球环境分层 | M1/M2/M3 | B |
| `take_ons_completed_per90` | 成功过人 | 1v1 带球尝试中成功过掉对手的次数 / 分钟 × 90；须记录供应商对“成功”的定义 | 事件数据（StatsBomb、Opta 等） | Log1p + RP | M1/M2/M3；样本少时 EB 收缩 | B |
| `take_on_success_rate` | 过人成功率 | `成功过人 / 尝试过人`；尝试数极少时不稳定 | 事件数据 | EB 收缩（角色/联赛先验）+ RP 或 Lg | M1/M2/M4；0 次尝试不定义，不填 0% | C |
| `progressive_carry_distance_per90` | 渐进带球距离 | 朝对方球门方向的带球净推进距离或供应商定义的 progressive carry distance 之和 / 分钟 × 90 | 追踪/事件数据 | Log1p + RP；需坐标精度与平滑规则 | M1/M2/M3 | B |
| `crosses_into_penalty_area_per90` | 传入禁区的传中 | 从边路/外侧传入对方禁区的完成传中次数 / 分钟 × 90；需区分运动战/定位球 | 事件坐标数据 | Log1p + RP | M1/M2/M3 | B |
| `passes_under_pressure_per90` | 受压传球 | 在供应商标注的压迫下完成的传球次数 / 分钟 × 90；压迫定义需版本化 | 带压迫标签的事件数据、追踪 | Log1p + RP；与全队出球负担分层 | M1/M2/M3；不同压迫定义不混用 | B |
| `tackles_per90` | 抢断尝试 | 防守者主动尝试夺回球权的次数 / 分钟 × 90；与“抢断成功”分列，统计规则按供应商 | 事件数据 | Log1p + RP；与角色、球队防守方式分层 | M1/M2/M4；无追踪无法证明“没尝试” | B |
| `interceptions_per90` | 拦截 | 防守者截获对方传球或传中线路的次数 / 分钟 × 90；与封堵、解围区分 | 事件数据 | Log1p + RP；按角色与防守区域分层 | M1/M2/M4 | B |
| `defensive_duels_won_pct` | 防守对抗成功率 | 防守对抗获胜次数 / 防守对抗参与次数；供应商对对抗的拆分不同 | 事件数据 | EB 收缩 + RP/Lg；报告尝试次数 | M1/M2/M4；0 次参与不定义 | C |
| `aerial_duels_won_pct` | 争顶成功率 | 有争议空中对抗获胜 / 空中对抗参与；是否含无对抗争顶须声明 | 事件数据 | EB 收缩 + RP/Lg；区分进攻/防守争顶 | M1/M2/M4；0 次参与不定义 | C |
| `ball_recoveries_per90` | 球权恢复 | 球员行动使球队获得控球（含拦截、争抢二点球等，按供应商规则）/ 分钟 × 90 | 事件数据 | Log1p + RP；区分前场/中场/后场恢复 | M1/M2/M4 | B |
| `high_press_recoveries_per90` | 前场高压恢复 | 在对方半场/声明的高位区域、于特定时间窗内夺回球权的次数 / 分钟 × 90；区域与时间窗须记录 | 事件+坐标+时间戳 | Log1p + RP；与球队压迫高度和角色许可分层 | M1/M2/M3 | B |
| `blocks_per90` | 封堵 | 身体阻挡对方射门或传球（供应商口径）次数 / 分钟 × 90 | 事件数据 | Log1p + RP | M1/M2/M4 | B |
| `possession_adjusted_defensive_actions_per90` | 控球调整防守动作 | 防守动作（拦截+抢断+解围等按明确集合）/ 对手每 100 次控球的标准化；或队友不持球时间占比调整 | 事件数据 + 球队控球 | 先按球队无球时间/对手控球暴露标准化，再 RP | M1/M2/M3；不要与原始 P90 混表 | C |
| `distance_covered_per90` | 跑动距离 | 比赛实际出场时间内移动总距离 / 分钟 × 90；追踪或 GPS，含裁判/换人误差按供应商 | 追踪/GPS | 按位置、球队控球、比赛状态分层后 RP | M1/M2/M3；不得单独证明防守质量 | B |
| `high_intensity_distance_per90` | 高强度跑动距离 | 超过供应商阈值的跑动距离 / 分钟 × 90；阈值各异（如 >5.5 m/s，须记录） | 追踪/GPS | 与同一供应商同口径参照池比较；按位置分层 | M1/M2/M3；不同阈值不换算硬拼 | C |
| `sprint_count_per90` | 冲刺次数 | 达到来源速度阈值且持续最短时间/距离的次数 / 分钟 × 90；速度与最短持续时间须记录 | 追踪/GPS | Log1p + RP；按位置与战术角色分层 | M1/M2/M3 | C |
| `average_position_x` | 平均触球/站位纵向位置 | 触球或占位追踪点的平均 x 坐标（0–105 m 或按来源归一化）；仅作使用方式描述 | 事件坐标/追踪 | 先转到统一 105 m 坐标并声明进攻方向；不分位次当质量 | M2/M3；坐标缺失不推算 | B |
| `touch_share_final_third` | 前场三区触球占比 | 球员触球中发生在进攻方向前场三区的比例；分母为总触球，需限定统计时间 | 事件坐标数据 | 组成比例；作语境/使用方式，不作质量 `f_d` | M1/M2/M3；0 触球不定义 | B |
| `team_possession_pct` | 球队控球率 | 球队控球时间占比或传球占比，按供应商；是语境变量不是球员能力 | 球队/比赛统计 | 按联赛赛季分层或中心化；作为调整变量 | M1/M2；缺失则未调整 | B |
| `score_state_minutes` | 比分状态分钟 | 球员在场时领先/平/落后的分钟分布；用于分层与暴露校正 | 事件时间戳+比分 | 报告分布；不直接当能力 | M1/M2/M5 | B |
| `injury_days_out` | 伤停天数 | 因伤未进入可出场名单的连续天数；伤病类型、手术、复发分列，医疗细节只取公开合规来源 | 官方公告、可靠汇总（C/D 辅助） | 按观察窗口报告；不直接作质量分 | M1/M5；未知原因单列“未知缺席” | C |

## 3. 语境与战术使用字段（不进入质量打分）

| 字段 | 用途 | 要求 |
|---|---|---|
| `team_id` / `coach_id` / `season` | 语境分层、环境消融、参照池定义 | 换帅/换队时保留起止日期，不覆盖旧值 |
| `formation_in_possession` / `formation_out_of_possession` | 阵型转换下的实际角色 | 来自官方阵容/可靠战报，推测需标注 |
| `role_label_source` | 区分官方位置、供应商位置、观察推断 | 每个标签带来源与置信度 |
| `attack_direction` / `pitch_coordinate_system` | 坐标统一与热图正确性 | 原始与转换后坐标都记录；方向不明则不做真实热图 |
| `pressure_definition` / `line_height` | 解释压迫与防守环境 | 不同定义不合并；未知不默认高/低 |
| `sample_gaps` | 标注伤病、停赛、转会、新冠/赛事中断等断层 | 写明起止、原因来源与是否影响连续比较 |

## 4. 口径冲突与变更管理

1. 同一名称在不同供应商可能定义不同（尤其 progressive pass、tackle、duel、xA）。冲突时以 `metric_id + vendor + definition` 为主键分行保存，不静默合并。
2. 变更权重、参照池、坐标、收缩先验或阈值时，提升分析配置版本并记录日期；不得在看见结果后无记录地调参。
3. 公开二手汇总（如 FBref、Transfermarkt）不是独立原始来源；若底层同为一家供应商，交叉验证时注明共享上游。
4. 任何缺失/样本不足导致的降级必须在输出中写明，不用“保守起见”“综合来看”等措辞掩盖。

## 5. v3.1 四源真实数据接口与字段口径

本节记录采集器**实际返回的结构**与可用边界。所有结果都在 JSON 信封中：`schema_version="3.1.0"`、`source`、`dataset`、`ok`、`status`、`generated_at_utc`、`evidence[]`，以及成功时的 `records`/`data` 与 `coverage`；失败时含 `error{code,message}` 与 `limitations`。`evidence[]` 至少记录脱敏后的请求/最终 URL、HTTP 状态、抓取时间、原始字节数、`sha256`，可选 `snapshot_file`。下表的“实例值”只证明当日该范围的真实响应，不是球员评价或全量承诺。

### 5.1 四源统一口径表

| 指标名 / 字段 | 定义与口径 | 数据源（真实接口） | 归一化方式 | 缺失/失败处理 | 证据等级（上限与说明） |
|---|---|---|---|---|---|
| `dongqiudi.records[].metrics` | 懂球帝榜单返回的球员指标原值（键为 `<ranking_type>.<raw_key>`，如进球/助攻/评分等，单位、分母、是否含点球均以当次原始字段为准） | 懂球帝公开网页 API `person_ranking`；经 `dqd player-stats` 标准化 | **不归一化、不换算单位**；不同榜单不同类型分别保留，缺失键不填 0；角色比较前由分析层声明汇总口径 | 单个榜单失败：`partial` 并在 `coverage.failed_types` 列出；全失败：`ok=false`；未请求/未返回的维度为缺失 | B（结构化榜单聚合，样本和口径需核对）；不因来源是平台而升 A |
| `dongqiudi.records[].rankings.<type>` | 某球员在某榜单的 `rank`、`row_1`、`row_2`（上游展示文本，不同榜单含义不同） | 同上 | 原值保留；排名仅作展示/使用信号，不作质量分 | 未上榜或该榜单失败记缺失，不解释为能力为 0 | B（排名/展示文本）；C（由展示文本推断战术含义） |
| `dongqiudi.competitions` | 足球赛事/赛季目录：`competition_id`、`season_id`、`name`、`season`、`country_code`、`tabs`；仅保留菜单中含球员榜 tab 的足球赛事 | 懂球帝公开网页 API `data_menu`；`dqd competitions` | 仅过滤与结构化，不估算缺失赛事 | 目录请求失败/结构改变则 `ok=false`；空列表如实返回 | B（目录元数据；2026-12-20 实取 286 条） |
| `dongqiudi.ranking_types` | 某 `season_id` 可用的榜单类型：`type`、`name`、`url` | 懂球帝公开网页 API `ranking/person`；`dqd ranking-types --season-id` | 原样保留；`type` 是后续请求的键 | 缺赛季或响应异常→失败信封；返回空表示该赛季无可用类型 | B；2026-12-20 对 `27502` 实取 47 种 |
| `dongqiudi.player_stats` 汇总 | `records[]` 按 `person_id` 合并所选榜单：身份 `person_id/person_name/team_id/team_name`、`metrics{}`、`rankings{}`；`data.rows` 保留各榜原始行 | `dqd player-stats`；`--types all` 请求目录内全部类型（默认仅 `goals,assists,rating`） | 合并只做同一球员 ID 的键值归并，不去重数值口径差异、不标准化；`limit/player` 只筛选 | 部分类型失败→`status=partial`、`ok=true` 但分析必须列 `failed_types`；`--player` 无匹配→空记录而非 0 | B；2026-12-20 `27502`：请求 47/完成 47、`failed_types=[]`、410 名球员、`complete=true`（仅此赛季该目录） |
| `dongqiudi.matches` | `match_id`、`team_A_id/name`、`team_B_id/name`、`league_name`、`date_utc`、`time_utc`、`status`、`fs_A/fs_B` 等；只保留 `cmp_type=="soccer"` 且 `date_utc` 的 UTC 日期等于请求日 | 懂球帝 `tab/new/important`；`dqd matches --date YYYY-MM-DD` | 原值；日期按 UTC 而非当地时间 | 日期格式非法在发请求前拒绝；无比赛空列表 | B；2026-12-20 实取 84 原始行过滤后 25 场足球比赛；不覆盖所有赛事 |
| `dongqiudi.standings` | 积分榜每行原始字段（球队、场次、积分、排名等以接口为准），返回 `group`、规则说明 `data.rules` | 懂球帝 `team_ranking`；`dqd standings --season-id` | 不计算净胜球/积分；不统一赛季阶段 | 响应缺 `content.rounds`→`schema_changed`；缺失行不补 | B；2026-12-20 `27502` 实取 20 行、1 个分组 |
| `dongqiudi.schedule` | 赛程每场原始字段（`competition_id/date_utc/...`）及 `round_name` | 懂球帝赛程接口；`dqd schedule --season-id` | 仅分组展开，不改写时间/比分口径 | 缺赛季或结构变化→失败；不推算未返回轮次 | B；2026-12-20 `27502` 实取 38 个轮次组、380 场 |
| `dongqiudi.match` | 单场详情三请求合并：`detail`、`overview`、`lineup` 原始响应；标准化提取 `match_id`、`players[]`、事件/概览统计，另保留各原始段 | 懂球帝 `detail/overview/lineup`；`dqd match --match-id` | 不改写事件时间、球员身份与统计单位；详情中的事件/阵容按原始结构解释 | 任一子请求失败导致失败信封（不用另外两段拼成“完整比赛”）；非数字 ID 不发请求 | B（结构化比赛详情；事件是否完整、统计口径须逐场核对）；2026-12-20 `54522402` 实取 36 名球员、含概览统计与事件 |
| `zhibo8.schedule` | 首页可见足球赛程：`sport="football"`、`match_id`、`start_time`、`league`、`team_A`、`team_B`、`live_url`、`label` | 直播吧首页 HTML；`zb schedule [--date]` | 只过滤足球与日期前缀；原时间字符串不转时区；不补缺失联赛/对阵 | 页面结构不匹配→`schema_changed`；首页无对应赛事→空；**只代表首页当前展示** | B（结构化赛程）；2026-12-20 实取 40 条；不可当全量赛程 |
| `zhibo8.news` | 新闻列表：`title`、`url`、`published_date`、`zhibo8_id`、`category="足球"` | 直播吧新闻页；`zb news --limit` | 只做白名单/去重/显示条数限制；`limit` 不改变页面链接总数说明 | 无合法链接→空；结构变化→失败；非直播吧 URL 拒绝 | B（列表元数据）；2026-12-20 页面 577 个候选链接，本次按 `limit=5` 返回 5 条 |
| `zhibo8.article` | 新闻正文：`source,url,title,published_date_from_url,published_time,description,keywords,paragraphs[],text,images[]` | 直播吧文章 HTML；`zb article --url`（仅白名单域名与文章路径） | `paragraphs/text/images` 原样抽取；日期/关键词仅作元数据；**不转技术统计** | 非白名单/非文章 URL 在请求前拒绝；缺标题、正文或结构不符→`schema_changed`；空正文不编造 | C（新闻文本/观察/转述，须核对原文，不能替代事件数据）；2026-12-20 真实文章 2 段、139 字符、1 图 |
| `wyscout.search`（契约，待授权实测） | `records[]` 保留 `/search` 对象列表原字段（对象类型由 `objType` 决定，默认 player）；搜索候选身份须按实际字段确认，不预设已标准化的键名 | Wyscout 官方 REST API v3 `/search`，Basic Auth；`wyscout search --query` | 仅剔除非对象元素，不改写任何原始字段；位置/球队等标签只是使用线索或先验 | 缺凭证→`auth_required` 且不发请求；401→`auth_failed`；响应非对象列表→`schema_changed`；不把搜索空结果判为球员不存在 | 身份字段设计为 B 上限，但本机无授权未实测成功；未实测字段名与内容前不得当作已验证指标 |
| `wyscout.advanced-stats`（契约，待授权实测） | `data.statistics` 保留原始高级统计响应，`data.request` 记录 `player_id/comp_id/season_id` | Wyscout 官方 API v3 `/players/{id}/advancedstats` | **不推单位、不换算 average/total**；由使用者在获得真实响应后映射到角色属性域 | 无授权/无权限/赛季或赛事不匹配→失败或空数据；缺失指标不补 0 | 成功后 B 上限（具体需核对口径）；本机未实测 |
| `wyscout.player`（契约） | `data.player` 保留 `/players/{id}` 原始对象；实现校验存在 `wyId` 与 `name/shortName` | Wyscout 官方 API v3 `/players/{id}`；`wyscout player` | 原值保留；身高、脚别、位置等以实际响应单位/枚举为准 | 缺少 `wyId` 或姓名→`schema_changed`；未授权/401/403 如实失败 | 成功后 B 上限；本机未实测 |
| `wyscout.matches / career / transfers`（契约） | `matches` 取 `matches[]`、`career` 取 `career[]` 原始记录；`transfers` 取 `transfer` 列表/单对象为 `records[]` 并保留 `data.raw`；字段不做重命名 | Wyscout 官方 API v3 `/players/{id}/matches`、`/career`、`/transfers` | 原值保留；球队/赛事/赛季按真实 ID 对齐；不推断未出现的赛季/赛事 | 缺少协议要求的列表字段→`schema_changed`（转会对象型除外）；未授权/401/403 如实失败 | 成功后 B 上限；本机未实测 |
| `wyscout.squad / season-players`（契约） | `squad` 返回 `records[]`（原始 `squad[]`）与 `data.coach/team_id/season_id`；`season-players` 汇总原始 `/seasons/{id}/players` 的 `players[]` 分页，`limit<=100`、`pages` 最大连续页与短页停止；后页失败保留已成功页并标 `partial` | Wyscout 官方 API v3 `/teams/{id}/squad`、`/seasons/{id}/players` | 不重写原始球员字段、不推断缺失页；分页完整性看 `coverage` | 中途失败标 partial 并列证据；无授权不请求 | 成功后 B 上限；本机未实测 |
| `sofascore.search` | `records[]`：`source,result_type,entity_id,name,team_id,team_name,country,position,entity` | Sofascore 公开网页 API `/search/all`；`sf search` | 仅结构化身份线索，原始 `entity` 保留 | 403/429→`blocked_or_forbidden`/`rate_limited` 失败信封；不绕过、不伪造 | 成功后 B 上限；**2026-12-20 本机实测 HTTP 403，未取得数据** |
| `sofascore.player` | `data.player` 与 `data.raw` 原始档案同时保留 | Sofascore `/player/{id}`；`sf player` | 保留原始单位与枚举，不把 height/foot 等未核对字段直接标准化 | 403/429/超时/无此 ID 如实失败；不填假值 | 成功后 B 上限；本机未实测成功 |
| `sofascore.player-stats` | `data.statistics`、`data.raw`、请求参数；按 `overall/attack/defence/passing/goalkeeping/possession/other` 分面 | Sofascore `/player/{id}/unique-tournament/{tid}/season/{sid}/statistics/{kind}`；`sf player-stats` | **不解释、不换算、不跨分面混用原始字段**（如 expectedGoals、goals、minutesPlayed 等以实际响应为准） | 同上；403 是访问失败而非“0 统计” | 成功后 B 上限；本机未实测成功 |
| `sofascore.player-events / player-transfers` | 近期比赛原始记录列表 / 转会原始历史（`data.raw`） | Sofascore 对应公开端点；`sf player-events`、`sf player-transfers` | 原值；不推断赛事强度、伤病原因或出场分钟 | 失败/空结果区分；不补 0 | 成功后 B 上限；本机未实测成功 |
| `sofascore.player-heatmap` | `records[]` 为上游 `heatmap` 列表元素，保留 `data.raw` 与请求参数；`coverage.returned_points` | Sofascore 热区端点；`sf player-heatmap` | **不自动归一化坐标、不映射到 105m 球场、不生成 KDE**；必须先确认坐标系、进攻方向、覆盖时段与每点含义 | 403/429 或缺失 `heatmap` 列表→失败/结构变化；空列表不生成“真实热图” | 仅原始位置表示；未确认坐标前最高 C（使用线索），确认后才可按热图规范升级；本机未实测成功 |

### 5.2 理解四源证据的硬规则

1. **展示≠能力**：进球、助攻、评分、排名、身价、Yellow/Red cards 等是结果/使用信号；不能直接当“核心地基”。能否进入 `f_d` 必须按角色、分钟、对手、球队控球与任务权限另行设计。
2. **跑动≠防守质量**：`distance_covered`、`number_of_sprints`、`top_speed` 等只能说明跑动/强度使用；防守贡献需看抢断、拦截、封堵、对抗、被过、失误导致射门等结果指标并结合角色，不把跑动距离作为防守效率。
3. **不同源不直接相加**：懂球帝的“评分/身价/跑动”与 Wyscout/Sofascore 同名指标口径、缩放和分母未校准；在完成独立响应校准前只做并行呈现或按角色分别建模。
4. **数据缺失类型**：`auth_required/missing_credentials`（未授权，未发请求）、`blocked_or_forbidden/rate_limited`（外部访问控制）、`not_found`（明确不存在/未找到）、`upstream_error`（上游/网络异常）、`schema_changed`（上游结构改变）、`empty`（请求成功但无记录）必须分别记录；均不能当作数值 0，也不能用模型记忆补全。
5. **证据等级上限**：懂球帝榜单/比赛列表/积分榜/赛程/单场结构化数据、直播吧赛程/新闻与 Wyscout/Sofascore 成功响应最高到 B；直播吧文章最高 C；任何合成/概念数据为 D。要升到 A，必须有足够样本、口径透明及独立来源或稳健规格交叉支持，单平台“官方感”不够。
6. **原始快照**：`validation/evidence/`（默认 `live_data_check.py` 输出）已被 `.gitignore` 忽略；仓库只提交脱敏摘要（如 `validation/live-runs/2026-12-20/summary.json`）。凭据、Cookie、Authorization 头不得写入任何层级。
