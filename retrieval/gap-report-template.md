# 证据缺口报告模板 · Gap Report Template

> 版本：3.1.2。本模板由检索模块填写；它解释“数据没有覆盖”，不替推理 Skill 得出球员能力结论。不得预填任何球员姓名、数值或样本。

## 1. 报告头

| 字段 | 填写内容 |
|---|---|
| `gap_report_id` | `<与本次 retrieval_log_id 关联的唯一 ID>` |
| `retrieval_log_id` | `<日志 ID；无日志不得发布检索包>` |
| `player` | `<规范球员显示名；未通过身份核验写“未核验”>` |
| `player_id` | `<规范 ID 及来源，例如 source:id>` |
| `season` | `<例如 2025/26；必须写明起止赛季>` |
| `competition` | `<赛事全称 + 来源赛事 ID>` |
| `scope_window` | `<比赛日期/轮次/分钟范围；未限定写“登记赛季范围”>` |
| `generated_at_utc` | `<ISO 8601 UTC>` |
| `role_candidates` | `<推理 Skill 请求定位的候选角色；不是检索模块的结论>` |
| `required_fields` | `<本次请求的规范字段全集>` |
| `checked_sources` | `<实际检查的来源 ID 列表>` |

## 2. 缺失字段清单

每个字段一行；没有缺失字段时写“无”，并保留空表头，不要制造缺口。

| missing_field / attribute | 请求范围 | 首选源及结果 | 备选源及结果 | non_null_count / expected_count | coverage_rate | 缺失原因分类 | 细码 | 证据等级影响 | 进入加权？ |
|---|---|---|---|---:|---:|---|---|---|---|
| `<field>` | `<season/competition/window>` | `<id: status>` | `<id: status>` | `<n>/<expected 或 未知>` | `<rate 或 未知>` | `<未开放/未采集/口径不一致/样本不足/API失败>` | `<gap_reason>` | `<上限或无值>` | `否` |

填写约束：

- `expected_count` 无法由真实响应/合同确定时写“未知”，`coverage_rate=null`，不得造分母或填 0。
- `coverage_rate = non_null_count / expected_count`；`<0.5`、分母为 0 或分母未知视为不可进入加权；`0.5–0.8` 为部分覆盖、数值降级；`≥0.8` 仅表示覆盖档可用，最终 `status` 还受证据、小样本和冲突约束。`0.5–0.8` 的可用字段写入该属性的 `quality_flags[]`/`limitations[]` 并在推理侧降权，不写入 `gaps[]`，不为它编造缺失原因。
- 同一缺失字段保留每个来源的独立结果；备选源不得重复记成多个可用值。
- `observed_zero`（源覆盖且真实值为 0）不是缺失，不写入本表；`covered_null`（源覆盖但该记录为空）归 `field_not_collected`，是“已覆盖但该记录未采集”，不得与“源不覆盖/字段未开放”混写，也不能用 0 替代。
- 未公开字段记 `field_not_open`/`field_not_published`；需要授权但无权限记 `auth_required`；403/反爬拦截记 `blocked_or_forbidden`；三类统一归“未开放/无授权”，细分原因分别保留，不要写成“球员没有该能力”。

## 3. 缺口明细（每条缺失字段一份）

```yaml
gap_id: "<唯一ID>"
player: "<规范显示名>"
season: "<赛季>"
competition: "<赛事>"
missing_field: "<规范字段名>"
requested_attribute: "<field-map 中的消融属性；无则写 null>"
attempts:
  - source_id: "<id>"
    layer: "<L0/L1/L2/L3>"
    result: "<not_open|not_covered|not_collected|definition_mismatch|api_failed|...>"
    http_or_adapter_status: "<例如 403、403/robots-blocked；未发起请求写 not_requested>"
    note: "<不包含凭据的脱敏说明>"
missing_reason: "<未开放|未采集|口径不一致|样本不足|API失败>"
gap_reason: "<细码；见下表>"
detail: "<定义/范围/错误摘要；不写推测数值>"
observed_data_status: "<unknown|partially_observed|observed_but_null>"
impacted_ablation_judgments:
  - judgment: "<例如“渐进传球是否为核心地基”取决于该字段，无法判断而非为否>"
    field_necessity: "<required_for_verdict|supports_interpretation>"
    can_still_judge: "<yes|limited|no>"
coverage:
  expected_count: "<整数或 unknown>"
  non_null_count: "<整数或 unknown>"
  coverage_rate: "<小数或 null>"
  sample_matches: "<整数或 unknown>"
  minutes_played: "<整数或 unknown>"
degradation:
  reason: "<gap_reason 或 degradation 规则>"
  action: "<不进入加权（gap）/ 降权并标注（degraded）>"
  resulting_evidence_grade: "<A|B|C|D|null>"
  wording_for_inference: "<可直接引用的限定条件措辞>"
suggested_additional_sources:
  - source_id: "<登记源；或新来源的字段/许可/接入建议>"
    field: "<可补字段>"
    condition: "<需要授权/订阅/核验口径/人工录像记录等>"
affects_final_functional_cluster_positioning: "<yes|limited|no>"
cluster_impact_detail: "<影响哪个功能簇判断；为什么；是否导致只能给候选簇而无法定主簇>"
fallback_used: "<已尝试的来源及 status；未尝试写 none>"
next_retrieval_hint: "<合规补数路径，不绕过访问控制>"
```

> 仅 L3 定性观察时，数值属性仍记 `gap/observation_only`（`value=null`），观察本身另列 `observations[]`（`source`、`observed_at`、`claim`、`evidence_grade="C"`、`used_in_weighting=false`）并写进 `limitations[]`；不得把观察写成数值 `degraded`。`conflict/unresolved_definition` 的定义冲突不在本缺口模板展开，应写入 `conflicts[]`。

## 4. 缺失原因分类映射

| `gap_reason`（细码） | 五类缺失原因 | 判定依据 | 推理 Skill 处理 |
|---|---|---|---|
| `field_not_published` / `field_not_open` / `coordinates_not_available` / `auth_required` / `blocked_or_forbidden` | **未开放** | 未发布/不开放该字段或能力；需授权但无权限；403、robots、验证码或条款禁止，不绕过 | gap；不进入消融矩阵；不得推断“没有” |
| `field_not_collected` | **未采集** | 字段在来源合同内，但目标范围/记录为 `null`、为空或供应商确认未采到 | gap；不得填 0 或中位数 |
| `definition_mismatch` / `undefined_denominator` | **口径不一致** | 无候选匹配请求口径且不构成多源定义冲突（仅一种不兼容定义或零个合格定义）；或分母为 0/缺失/未知；或坐标系统不可核验；或来源随版本变化 | gap；记录差异，不强行统一或比较；若至少两个可接受层级的合格来源各持互不兼容定义，则不在本表，转 `conflict/unresolved_definition` |
| `insufficient_sample` / `coverage_below_threshold` / `no_eligible_exposure` / `expected_count_unknown` | **样本不足** | 有效比赛/分钟不足不能形成估计（`insufficient_sample`）；有效出场为 0；覆盖 <0.5；或期望分母无法由真实名单/赛程/合同确定（`expected_count_unknown`）。注意：分母为 0 的比率属 `undefined_denominator` | gap；不得填充分母或数值。若字段已有真实值且仅样本小，则走 `degraded/small_sample`，不写本表 |
| `api_failed` / `rate_limited` / `schema_changed` | **API失败** | 超时、5xx 等请求失败、限流耗尽、响应 schema 变化无法解析；认证/授权失败与 403 归“未开放/无授权”，不混入暂时性 API 失败 | gap（可重试项记录次数）；建议修复/重试，不填数 |

同一条缺口涉及多个原因时保留 `attempts[]` 全部细分，`missing_reason` 取造成最终不可用的主要原因；`api_failed` 与“源没有该字段”分开。`insufficient_sample` 指没有足够样本形成可用估计；若字段已有真实值但样本小，则不是 gap，应走 `degraded`（`small_sample`）。若某个尝试结果写 `definition_mismatch`，必须确认没有第二份合格且互不兼容的定义，否则应转交 `conflict-resolution.md`。

## 5. 对消融判断的影响

逐条回答，不用笼统的“数据有限”：

| 受影响的消融判断 | 依赖字段 | 依赖类型 | 无该字段时能得出的结论 | 不能得出的结论 | 降级措辞 |
|---|---|---|---|---|---|
| `<属性 d 是否核心地基/附加模块/可消融/负向信号>` | `<field>` | `required_for_verdict` / `supports_interpretation` | `<只能确认的其他证据>` | `<不可断言该属性强弱、不可算总分贡献>` | `<“现有检索未覆盖，尚无法判断……”>` |
| `<位置转型可行性子判断>` | `<field>` | `<...>` | `<...>` | `<...>` | `<...>` |
| `<双人共存互补/冲突>` | `<field>` | `<...>` | `<...>` | `<...>` | `<...>` |

限制：

- 某字段为 gap 只意味着“不能用于消融”，不能用 0 参与任何分母/权重归一化，也不能把该维度当成“不必要”或“已消融”。
- 若一个角色所需的关键域整体缺失，对应角色匹配概率可保持 `null` 或低置信候选，不伪造概率排序；可保留基于其他字段的假设并列入限定条件。
- B/C 级数据不得支撑强因果；缺口和证据等级分别记录，不相互替代。

## 6. 结论降级方式

至少选择并说明一项：

| 降级方式 | 触发 | 对输出 JSON 的影响 | 对推理报告的要求 |
|---|---|---|---|
| 不进入加权 | status=`gap`，覆盖 <0.5/分母未知/无合格来源/无兼容候选且不构成定义冲突 | `attributes[]` 保留 `value:null, status:"gap", gap_reason`；`gaps[]` 有记录；不计总分与归一化分母 | 限定条件写明缺什么、缺在哪一层、哪些判断无法作 |
| 降权并标注 | status=`degraded`，覆盖 0.5–0.8 或小样本等 | 保留真实值和证据等级；标降权/不确定性，不伪装成完整观察 | 写 `small_sample`、覆盖范围、跨联赛/断层等语境 |
| 仅定性背景（不是数值降级） | 只有 L3 观察/媒体线索 | 数值属性记 `status="gap"`、`gap_reason="observation_only"`、`value=null` 并写入 `gaps[]`；定性观察另放 `observations[]`（含来源、日期、`evidence_grade`、`used_in_weighting:false`），不构成数值属性值；不得标成数值 `degraded` | 限定条件写清只有 C 级定性线索；不能用单条观察定角色或强结论；优先补数 |
| 冲突已裁决但仍降级 | status=`conflict` 且 `resolution.status="resolved"` | 顶层 `value` 保持 `null`；仅允许消费 `resolution.selected_value` 一个值，`downgrade="degraded_conflict"`（小样本再叠加），完整保留所有候选；`for_weighting:true` | 写明采用的层级/同层规则、落选候选与降权理由；不得把状态改成 `available` 掩盖冲突 |
| 冲突暂不仲裁 | status=`conflict` 且 `resolution.status` 为 `unresolved_tie`/`unresolved_insufficient`/`unresolved_definition`（后者限至少 2 个合格来源各持互不兼容定义且无兼容候选） | 顶层 `value` 保持 `null`，保留各候选的来源/等级/口径；`for_weighting:false`、`used_in_weighting:false`；不取平均、不投票；`unresolved_definition` 用 `conflict_type="definition_mismatch"`、`rule="none"`、`downgrade="none_unresolved"` | 写明分歧与优先规则为何不适用；补源或人工口径复核 |

## 7. 建议补充数据源

每项必须可执行且合规，例如：

| 缺口字段 | 建议来源 ID/类型 | 可接受的层级 | 需满足的条件 | 备注 |
|---|---|---|---|---|
| `distance_covered` / `sprints` | `<已登记真实追踪源的 ID 或供应商类型>` | L0/L1 | 获得该球员该场追踪许可；确认系统/阈值/帧覆盖 | 无数据时不用比赛跑动估算 |
| `xg` / `xa` | `<已登记且覆盖该联赛的 L0/L1/L2 源>` | L0/L1；L2 核验后最高 B | 记录模型版本、是否含点球、足球范围 | 不用射门数冒充 |
| `pass_network_centrality` | `<完整逐事件传球的 L0/L1 源>` | L0/L1 | 同场出场分钟+逐传事件+算法定义 | 不能用热度图替代 |
| `x_coordinate` / `y_coordinate` | `<有原始坐标的运动数据源>` | L0/L1（L2 未核验坐标最高 C，仅探索） | 坐标尺寸、方向、事件类别、样本数 | 无坐标则仅概念图并标注 |
| `injury_evidence` | `<官方公告/授权阵容>` | L0/L1；媒体 C 仅线索 | 记录来源日期及证据措辞 | 不把未入选自动当伤病 |

补充来源需要新凭据时，只在报告中登记“需要授权/凭据”，不记录凭据本身，不尝试绕过拒绝、验证码或访问控制。上游失败时建议先按 `rate-limit-policy.md` 重试，再修复授权或口径。

## 8. 是否影响最终功能簇定位

在报告尾部给出可审计的判定：

```yaml
affects_final_functional_cluster_positioning: "<yes|limited|no>"
impact_summary: "<一句话：缺哪个字段/原因→哪些角色假设无法区分→最终功能簇能写到何种强度>"
confidence_cap: "<例如：仅能给出功能簇候选集合；不得定唯一主簇 / 不得给核心地基结论等>"
required_limit_statements:
  - "<必须原样进入推理 Skill limitations 的限定语>"
```

判定参考（规则可检查）：

- **yes**：某候选角色所需的主域关键字段（如组织角色的 `progressive_passes`、终结角色的 `xg` 与射门、防守角色的 `tackle_success_rate`）在全部合格来源均缺失/不可比，导致无法区分主功能簇，或关键属性不可进入加权。最终只能保留“数据不足/候选簇”，不得硬定主簇。
- **limited**：仍可由其他可用域定位大类，但附加模块/负向信号/角色概率排序/证据强度受影响；须降低结论强度并列出不能下的结论。
- **no**：缺口仅影响非必要的辅助说明或已按更保守证据独立确认，且不改变任何关键域入模与角色概率；仍需在 `limitations` 中保留缺口记录。

## 9. 交付前核对

- [ ] 已分别记录“数值为 0”“源覆盖但记录为空”“源不覆盖/字段未开放”“API 失败”，没有混写。
- [ ] 每个 gap 有来源、字段、范围、尝试结果、覆盖率分母来源或“未知”；没有编造分母/样本/数值。
- [ ] 已写清受影响的消融判断、降级动作、建议补充源是否影响功能簇定位。
- [ ] 日志脱敏，只引用 `retrieval_log_id`；无 token、密码、私钥、Cookie、session。
- [ ] 推理 Skill 只按输出 `status` 决定入模：`gap` 不入加权，`conflict` 未裁决不入加权。
