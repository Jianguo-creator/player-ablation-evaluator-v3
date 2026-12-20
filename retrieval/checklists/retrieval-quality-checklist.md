# 检索模块质量检查表 · Retrieval Quality Checklist

> 版本：3.1.2。用于每次新增/修改适配器、来源登记、字段映射，或发布一个 `retrieval bundle` 前的自检。逐项填写证据位置；任一“阻断”项不通过，不得将结果标为可入加权或对外称“数据完整”。本表检查检索协议，不改写推理 Skill 的消融模型。

## 使用方式

- 证据位置填日志 ID/条目 ID、快照 ID、文件行、审阅人；不得只填“已检查”。
- 结论只能是 `通过`、`不通过（阻断）`、`不适用（写明原因）`。`不适用` 不得用来跳过阻断项。
- 发布包必须能复现：`sources.yaml` 登记 → 查询模板/适配器 → 原始快照 → 字段/样本/覆盖 → status → 冲突/缺口 → 推理输入。

## A. 数据源分层与登记

| # | 检查项 | 通过标准（可验证） | 证据位置 | 结论 |
|---|---|---|---|---|
| A1 | 是否区分 L0/L1/L2/L3？ | `sources.yaml` 每源有且仅有一个层级；L0 官方、L1 专业事件/追踪、L2 消费级聚合、L3 媒体/观察；同源不同层级能力在字段/默认等级中写清，不把 L2 包装成 L1 | `<文件/行或审阅记录>` | `<待填>` |
| A2 | 懂球帝条目是否正确？ | `layer=L2`；聚合统计；明确逐帧事件流不开放、高阶跑动字段覆盖不稳定、口径可能与官方报告不一致；默认 B；`auth_type=none` 不代表可任意抓取，遵守条款与公开范围 | `<sources条目ID>` | `<待填>` |
| A3 | 直播吧条目是否正确？ | `layer=L2`；实时比分/事件/技术统计说明为消费级，未接入 Opta/Stats Perform 标准接口，权威性有限；默认 B（结构化）/C（新闻），不得记为 L0/L1 或保证有xG/追踪 | `<sources条目ID>` | `<待填>` |
| A4 | 各源元数据齐全且不虚构？ | `id/name/layer/base_url/auth_type/rate_limit/coverage/fields/field_language/update_frequency/reliability_notes/known_gaps/evidence_grade_default/legal_or_tos_notes` 均有；未验证的接口/字段标 unknown/planned，不把搜索入口写成已授权 API | `<sources.yaml>` | `<待填>` |
| A5 | 授权与访问边界明确？ | `adapter_status`、`legal_or_tos_notes`、`known_gaps` 可读；缺凭据/403/验证码/robots 拒绝时记录 gap，不绕过；L3 人工观察离线登记 | `<sources/adapter>` | `<待填>` |

## B. 字段映射与覆盖率

| # | 检查项 | 通过标准（可验证） | 证据位置 | 结论 |
|---|---|---|---|---|
| B1 | 是否给出字段映射？ | `field-map.md` 覆盖传球组织、持球推进、终结、创造、防守、身体/能量、体系许可、体系保护的全部用户要求字段；每行有定义、可接受层级、首选源、备选源、缺失处理、证据等级上限 | `<field-map行>` | `<待填>` |
| B2 | 字段与来源契约一致？ | 映射中出现的每个 `source_id.field` 都在 `sources.yaml.fields` 中存在；若未开放则明确放 `known_gaps`，不能出现在“首选/备选可返回”列；没有编造字段 | `<校验输出/审阅>` | `<待填>` |
| B3 | 是否给出覆盖率规则？ | `coverage_rate=non_null_count/expected_count`；`>=0.8` 覆盖档可用（最终 `status` 仍受证据/冲突/样本约束）；`0.5–0.8` 覆盖降级；`<0.5` 覆盖不足为 gap；`expected_count` 未知写 unknown 且不伪造分母；分母不可得时不得生成覆盖率数值 | `<coverage矩阵/计算代码>` | `<待填>` |
| B4 | 数值单位与分母可审计？ | 每个比率有分子/分母定义；每90分钟有分钟换算；xG/xA 标模型和版本；追踪标阈值/系统；百分位若有标 peer 集合，没有则不用 | `<快照元数据>` | `<待填>` |
| B5 | 证据等级与字段上限一致？ | `final_grade=min(来源默认等级, 字段上限, 定义核验)；L2 聚合默认最高 B；L3 观察仅 C/定性且只列 `observations[]`；数值属性仅有 L3 时记 `gap/observation_only`，不得标数值 `degraded`；L2 未核验坐标最高 C；无源可越级 | `<属性条目>` | `<待填>` |

## C. “数据表明没有” vs “数据没有覆盖”

| # | 检查项 | 通过标准（可验证） | 证据位置 | 结论 |
|---|---|---|---|---|
| C1 | 0 值与缺失是否区分？ | 真实响应中源覆盖且返回 `0` → `value:0`、`observed_zero`、计覆盖、非 gap；`null`/无记录 → gap/未采集；源无字段/未授权/未覆盖 → gap；没有把 gap 写成 `0` 或中位数 | `<日志/字段样例>` | `<待填>` |
| C2 | 是否有“无事件”的边界处理？ | 只有确认覆盖完整、球员实际出场才可能得到事件计数 0；未出场是 `no_eligible_exposure` gap；完整性未知不能推 0 | `<match_events日志>` | `<待填>` |
| C3 | 无坐标时是否不伪造热图？ | 无原始坐标/方向/尺寸/版本 → `coordinates_not_available` gap；概念图只标“非真实坐标数据”；不从图片反推坐标、不用热图面积冒充跑动 | `<viz字段/报告>` | `<待填>` |
| C4 | 分母为 0 或未知是否不造率？ | `tackle_success_rate` 等分母为 0 → `value:null`、`undefined_denominator` gap；未知分母不用 0 或估计补 | `<计算快照>` | `<待填>` |

## D. 多源冲突处理

| # | 检查项 | 通过标准 | 证据位置 | 结论 |
|---|---|---|---|---|
| D1 | 是否先验证可比性？ | 同身份/赛季/赛事/窗口/定义/单位/坐标系统才比较；有符合请求口径的合格候选时，不兼容候选只列 `excluded_candidates[]` 并记 `definition_mismatch`；无兼容候选时，至少两个合格来源各持互不兼容定义 → `conflict/unresolved_definition`（`for_weighting=false`），仅一种不兼容口径 → `gap/definition_mismatch`；不取平均/众数、不以层级覆盖不可比候选 | `<conflicts[]/excluded_candidates[]/审阅>` | `<待填>` |
| D2 | 是否按优先级处理并记录？ | 层级 `L0>L1>L2>L3`；同层按口径→有效样本量→覆盖率→新鲜度；仍平手 unresolved；L3 永不作为数值候选；败方、排除原因与规则均保留 | `<conflicts[]/日志>` | `<待填>` |
| D3 | 冲突状态是否安全传给推理？ | 有冲突 `status="conflict"` 且保留全部候选值；仅 `resolution.status="resolved"` 时允许用 `selected_value` 一个值并降级；`unresolved_tie`/`unresolved_insufficient`/`unresolved_definition` 均 `for_weighting=false`，不进入加权；不静默改 available | `<retrieval bundle>` | `<待填>` |
| D4 | 缓存/时间是否造成假冲突？ | 旧快照 TTL 失效重取；过期不静默回放；不同比赛集合/窗口不伪比较；转载同源去重（upstream origin）；舍入精度差不算冲突 | `<cache日志/冲突记录>` | `<待填>` |

## E. 缺口报告与降级

| # | 检查项 | 通过标准 | 证据位置 | 结论 |
|---|---|---|---|---|
| E1 | 是否有缺口报告模板？ | `gap-report-template.md` 包含球员/赛季/赛事、缺失字段、缺失原因（未开放/未采集/口径不一致/样本不足/API失败）、影响哪些消融判断、结论降级方式、建议补充源、是否影响最终功能簇定位 | `<报告文件/实例>` | `<待填>` |
| E2 | 每条 gap 是否可执行？ | 有单一规范细码、失败来源与状态、覆盖/分母（或 unknown）、降级动作、限制语；未把 B/C 级写成强因果；小样本规则被触发且有标注；L3 定性观察另列 `observations[]`（C 级、`used_in_weighting=false`），不混进数值 `degraded` | `<gaps[]/observations[]/报告>` | `<待填>` |
| E3 | 失败是否不静默？ | API 超时/5xx/429/401/403/schema 变化分别记录并按政策重试或停止；无授权的字段输出 gap，不隐藏失败 | `<审计日志>` | `<待填>` |

## F. 审计日志与脱敏

| # | 检查项 | 通过标准 | 证据位置 | 结论 |
|---|---|---|---|---|
| F1 | 是否记录充分审计字段？ | 每条请求有 log_id/event_id、UTC 时间、来源与层级、操作/模板、脱敏查询参数、请求字段、响应状态、尝试次数/退避（如有）、样本量、覆盖率、证据等级、失败原因（如有）、响应摘要 | `<retrieval-log.json>` | `<待填>` |
| F2 | 日志是否通过 schema？ | `retrieval-log.schema.json` 合法 JSON，所有日志条目通过 schema 校验；必填/枚举/范围正确 | `<校验结果>` | `<待填>` |
| F3 | 是否不泄露凭据？ | 日志/缓存/schema 示例中均无 token、密码、Cookie、session、Authorization、API key、私钥、签名 URL；参数键名经敏感名单拒绝；失败错误消息无凭据；只记指纹/脱敏端点 | `<脱敏校验>` | `<待填>` |
| F4 | 缓存与限流政策被执行？ | 键包含 source_id+player_id+season+competition+field_set（含口径变体）；TTL 按实时/赛季/静态分级；每源 rpm/并发不超表；指数退避最多3次；429/403 不绕过；不缓存认证信息 | `<调度记录/日志>` | `<待填>` |

## G. 禁止编造

| # | 检查项 | 通过标准 | 证据位置 | 结论 |
|---|---|---|---|---|
| G1 | 字段/数值/样本/覆盖是否都有来源？ | 每个数值/样本/覆盖率都能回链到单条成功快照与来源；缺值保持 null/gap；没有占位数字、推算坐标、编造字段或“看起来合理”的填充 | `<bundle/快照>` | `<待填>` |
| G2 | 是否没有编造真实球员数据？ | 仓库示例是模板/合成且明确标注非真实；不声称 DQ/直播吧有未证实字段；接口不可用则如实记 known_gaps/status | `<检索输出>` | `<待填>` |
| G3 | 结论强度匹配证据吗？ | A/B/C/D 定义一致；B/C 级不作强因果；C 不单独定核心功能；D 不入加权；无数据不说能力弱 | `<推理输入与报告>` | `<待填>` |

## H. 与推理 Skill 对齐

| # | 检查项 | 通过标准 | 证据位置 | 结论 |
|---|---|---|---|---|
| H1 | `status` 四值是否严格？ | 属性只取 `available/degraded/gap/conflict`；`available` 才可完整入加权；`degraded` 入加权但降权标注；`gap` 不入加权、进限定条件；`conflict` 按 `resolution` 规则（resolved 只入选中值且降级；unresolved 不入） | `<bundle属性>` | `<待填>` |
| H2 | 推理侧是否不把 gap 当 0？ | gap 字段不进入消融矩阵与权重归一化分母；不将 gap 解释为“可消融/不存在/不必要”；冲突未裁决同样不当成数值或 0 | `<推理输入/审计>` | `<待填>` |
| H3 | 核心必填结构齐全？ | 输出含 `player/season/role_candidates/attributes/gaps/retrieval_log_id`；属性含 `name/value/source/layer/coverage_rate/evidence_grade/status/gap_reason`；`degraded` 与 `gap` 的原因/标志、`conflict` 的 `resolution` 与全部候选可审计；L3 定性观察在 `observations[]` 且不入加权 | `<bundle JSON>` | `<待填>` |
| H4 | 是否没有重写消融模型？ | 本次只新增 `retrieval/` 检索协议、模板、规则与示例；未更改 `SKILL.md` 的消融权重/公式/主流程；接口通过 `status` 层衔接 | `<git diff>` | `<待填>` |

## 发布结论（必须签署）

```yaml
checklist_version: "3.1.2"
scope: "<adapter/修改/retrieval bundle>"
reviewer: "<姓名或角色>"
reviewed_at_utc: "<ISO8601>"
blocking_failures: []           # 非空则不得 release；列 A1..H4
decision: "<通过 | 阻断>"
verified_by:
  schema_validation: "<命令/结果>"
  quality_review: "<审阅记录路径>"
  incident_or_secret_scan: "<未发现凭据的脱敏检查说明>"
notes: "<例外及负责人；不允许静默绕过>"
```

**阻断项**：任一 A1/A2/A3/A4、B1/B2/B3/B5、C1/C3/C4、D1/D2/D3、E1/E2/E3、F1/F2/F3/F4、G1/G2/G3、H1/H2/H3/H4 不通过 → `decision=阻断`。仅写 `notes` 或“后续补”不能放行；阻断原因、影响范围和修复建议进入最终报告，不静默跳过。
