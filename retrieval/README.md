# Retrieval Logic Module · 检索逻辑模块

> 版本：3.1.2（检索协议与推理 Skill 统一发布版本；自 3.1.2 起不再单独编号）
> 适用对象：`player-ablation-evaluator` 的调用方、采集适配器开发者、证据审查者。
> 本模块只设计“如何取数、验数、降级和留痕”，不重新定义消融模型、权重或位置分类。

## 目录树

```text
retrieval/
├── README.md
├── sources.yaml
├── field-map.md
├── coverage-matrix.csv
├── evidence-rules.md
├── query-templates.md
├── gap-report-template.md
├── retrieval-log.schema.json
├── cache-policy.md
├── rate-limit-policy.md
├── conflict-resolution.md
├── checklists/
│   └── retrieval-quality-checklist.md
└── examples/
    ├── sources-example.yaml
    └── query-example.json
```

## 1. 定位与边界

本模块是插在“数据源/适配器”和“推理 Skill”之间的一层**检索协议**：

- 它不是数据库，不保存球员档案，也不自带实时采集服务。
- 它规定：某个消融属性需要哪些规范字段、哪些层级的数据可接受、如何去重与算覆盖率、何时降级、如何解决口径冲突、如何输出可审计日志。
- 推理 Skill 的消融公式、位置转型、共存、类比与环境诊断规则保持不变；推理侧只消费本模块输出的状态、值和限定条件。
- `sources.yaml` 中的字段是**适配器允许产出的规范字段契约**，不是“每个球员都已有这些数据”的声明。专业源的字段须在取得授权并用真实响应做字段验收后才能标为可用；当前 v3.1.2 采集器的能力仍以其 `sources` CLI 和实测报告为准。

## 2. 检索流水线

1. **锁定范围**：确认球员身份、赛季、赛事、时间窗口和候选角色；身份有歧义时停在 `gap`，禁止凭同名合并。
2. **绑定来源**：按 `sources.yaml` 选择层级与字段合格的来源；先校验授权、覆盖范围与口径，再发请求。受限制的来源不做绕过。
3. **按模板查询**：`query-templates.md` 定义十类查询的输入、请求字段、预期返回、失败处理和降级方案；每次尝试写入检索日志。
4. **验字段与归一化**：只接受契约允许类型、单位、分母清楚的响应；原始响应失去字段、口径不明或 schema 改变时记 `gap`，不猜值。
5. **算覆盖率**：逐字段按 `non_null_count / expected_count` 计算并输出 `coverage-matrix.csv` 行；分母未知时输出 `未知`，不补造分母。
6. **判证据与冲突**：先看口径是否可比，再按 `L0 > L1 > L2 > L3` 及同层规则处理；差异写入 `conflicts[]`，不强行合并。
7. **定状态、出包**：逐属性给出 `available / degraded / gap / conflict`，生成兼容推理 Skill 的 JSON 检索包、缺口报告和审计日志 ID。
8. **交给推理侧**：推理侧依据状态决定是否进入消融矩阵、是否降权、是否仅写限定条件；不得把 `gap` 当 0，也不得把 `conflict` 当成已解决。

## 3. 来源分层与证据等级

| 层级 | 含义 | 默认证据上限 | 本模块示例 |
|---|---|---|---|
| L0 | 官方技术报告 / 官方 API | A | `csl_official` |
| L1 | 专业事件或追踪数据（Opta、StatsBomb、Stats Perform、Sportmonks、Wyscout 等） | A，按字段定义与口径核验结果定 | `opta`、`statsbomb`、`stats_perform`、`sportmonks`、`wyscout` |
| L2 | 消费级聚合平台 | B；纯人工撰文/观察降为 C | `dongqiudi`、`zhibo8`、`sofascore`、`footystats` |
| L3 | 媒体报道 / 观察 / 人工记录 | C（推测类比为 D） | `manual_observation_l3` |

- A：L0/L1 的事件或追踪数据，字段定义、坐标、分母、时间戳可验证。
- B：L2 聚合数据，字段较完整但口径未经独立验证；只能支撑描述性结论、相关性与可检验假设，不能支撑强因果或“不可替代”的绝对断言。
- C：单一媒体或观察记录；只能作定性线索、背景或待核验假设，不能单独决定功能簇、核心不可替代性或进入高置信加权结论。
- D：推测、类比或未验证假设；不进入加权，不输出成事实。
- 某字段最终等级取“来源默认等级、字段映射上限、口径核验结果”三者中最弱的一项；逐条规则见 `evidence-rules.md`。

详细来源登记、覆盖、限流、字段语言、更新频率、已知缺口与条款提示见 `sources.yaml`。

## 4. 字段映射与覆盖率

`field-map.md` 把消融属性映射到规范字段、定义、可接受层级、首选源、备选源、缺失处理和证据等级上限。核心规则：

- `coverage_rate = non_null_count / expected_count`，其中 `non_null_count` 仅指**范围匹配且字段非空**的记录数；显式数值 `0` 是有效值，计入 `non_null_count`。
- `expected_count` 是目标球员在该赛季/赛事/时间窗内应被采集的出现次数（如应覆盖的比赛、应统计的指标槽位）；必须由名单、赛程、出场记录或明确字段清单推出。无法确定时写 `未知`，`coverage_rate` 留空，状态按 `gap` 处理。
- `coverage_rate >= 0.8`：字段覆盖可用；
- `0.5 <= coverage_rate < 0.8`：字段覆盖降级，属性标 `degraded`，进入加权但降权并标注；
- `coverage_rate < 0.5`：视为证据缺口，属性标 `gap`，不进入加权，写入限定条件；
- 多字段属性先逐字段判覆盖，再取最弱结果；任一必需字段为 `<0.5` 或分母未知，属性即 `gap`。
- `coverage-matrix.csv` 当前只有表头，是待填充模板；禁止预填虚假球员行。示例数据不进入真实报告。

## 5. 四种状态与推理侧消费规则

| `status` | 触发条件（在身份、来源与证据等级合格的前提下） | 推理侧处理 |
|---|---|---|
| `available` | 所有必需字段覆盖率 ≥ 0.8；无未解决冲突；无小样本、断层、口径降级 | 进入加权；仍须携带 `evidence_grade` 与限定条件 |
| `degraded` | 全部必需字段有真实可用的数值且覆盖率 ≥ 0.5，但任一字段覆盖率在 [0.5, 0.8)，或触发小样本 / 样本未知 / 跨联赛混算 / 断层合并等数值降级项 | 进入加权但降权并显式标注；不得用于强因果结论 |
| `gap` | 必需字段未开放、未采集、口径不一致无法对齐、样本不足到无法估计、分母未知、API 失败、证据等级低于该字段可接受层级，或覆盖率 < 0.5 | **不进入加权、不进入消融矩阵**；`value` 为 `null`，写入 `gaps` 与限定条件 |
| `conflict` | 多个可接受层级的合格来源对同一规范字段、同一口径给出不一致值；或没有口径兼容候选且多个合格来源各持互不兼容定义（见下方定义不可比规则） | 顶层 `value` 恒为 `null`、`source`/`layer` 也留空；完整候选与裁决在 `conflicts[]`。若 `resolution.status="resolved"`，只允许消费 `resolution.selected_value` 一个值，按 `degraded_conflict` 降权并写限定条件（`for_weighting:true`）；若 `unresolved_*`，`for_weighting:false`，不得自动进入加权 |

状态判定优先级：`gap`（硬阻断）> `conflict`（冲突阻断自动加权）> `degraded` > `available`。若某属性既有一个字段缺口又有另一个字段冲突，则 `status=gap`，但 `conflicts[]` 仍保留，不能丢失冲突证据。

**口径不可比（定义不同）的硬规则：**

- **有兼容候选**：至少有一个通过覆盖/证据门槛且符合请求规范定义的候选时，只比较这些兼容候选；不兼容定义的候选进入 `excluded_candidates[]` 并记 `definition_mismatch`，不参与平均、投票或来源优先级比较。
- **无兼容候选且存在定义冲突**：没有任何候选符合请求定义，且至少有两个可接受层级的合格来源各持互不兼容定义时，记 `status="conflict"`、`resolution.status="unresolved_definition"`、`conflict_type="definition_mismatch"`、`rule="none"`、`selected_source=null`、`selected_value=null`、`for_weighting=false`、`downgrade="none_unresolved"`；保留各候选值、定义、来源和层级。
- **无兼容候选且不构成定义冲突**：只有一种不兼容口径（即使被多个同口径来源重复）或没有其他合格定义时，记 `status="gap"`、`gap_reason="definition_mismatch"`、`value=null`，不进入加权。
- **L3 定性观察**：`manual_observation_l3` 仅作 C 级线索，不是数值属性的 `degraded` 档。只有 L3 时，数值属性记 `status="gap"`、`gap_reason="observation_only"`、`value=null`；观察写入 `observations[]`（含来源、日期、证据等级、`used_in_weighting=false`）和 `limitations[]`，不进入加权或消融矩阵。

**“数据表明没有”与“数据没有覆盖”必须区分：**

- `observed_zero`：数据源确实覆盖该范围且字段已记录，值为 0（例如 0 次射正）。`value=0`，按正常覆盖规则处理，不是缺口，不得写成“无数据”。
- `covered_null` / `not_collected`：源声明有该字段，但目标记录缺失或未采集；不转换为 0，计为缺失。
- `not_open` / `not_covered`：源不开放该字段、能力或赛事范围；不转换为 0，记 `gap`。
- `api_failed`：请求失败或响应不合法；不是 0，也不是“球员没有该表现”。

常见 `gap_reason`：`field_not_open`、`field_not_published`、`coordinates_not_available`、`source_not_covered`、`field_not_collected`、`partial_coverage`、`definition_mismatch`、`undefined_denominator`、`api_failed`、`auth_required`、`rate_limited`、`blocked_or_forbidden`、`schema_changed`、`identity_not_found`、`identity_ambiguous`、`insufficient_sample`、`no_eligible_exposure`、`expected_count_unknown`、`coverage_below_threshold`、`field_coverage_low`（0.5 ≤ 覆盖率 < 0.8 的降级原因）、`evidence_grade_too_low`、`small_sample`、`sample_size_unknown`、`cross_league_context`、`sample_break`、`observation_only`、`source_conflict_unresolved`。

## 6. 与推理 Skill 的 JSON 接口

输入给推理 Skill 的最小包（带审计记录的合成样例见 `examples/query-example.json`；审计日志的机器约束见 `retrieval-log.schema.json`）：

```json
{
  "player": "",
  "season": "",
  "role_candidates": [],
  "attributes": [
    {
      "name": "progressive_passing",
      "value": null,
      "source": "dongqiudi",
      "layer": "L2",
      "coverage_rate": 0.62,
      "evidence_grade": "B",
      "status": "degraded",
      "gap_reason": "field_coverage_low"
    }
  ],
  "gaps": [],
  "retrieval_log_id": ""
}
```

- `name` 使用 `field-map.md` 的消融属性 ID；`available`/`degraded` 的 `source` 为最终值来源 ID。`gap` 时 `value`、`source`、`layer` 为 `null`；`conflict` 时顶层 `value`、`source`、`layer` 为 `null`，候选、优先级与唯一可消费的 `resolution.selected_value`（仅 resolved 时存在）均另在 `conflicts[]` 展开。
- `coverage_rate` 范围为 `[0,1]`；分母未知时为 `null`，不得填 0 或估算值。
- `status` 只能是四个枚举值；`available` 的 `gap_reason` 为 `null`；`degraded`、`gap`、`conflict` 必须给出原因/标志。
- 推荐扩展字段：`field_values[]`（逐字段原始归一化结果与缺失态）、`observations[]`（L3 定性观察，永不计入数值加权）、`conflicts[]`（含 `excluded_candidates[]`）、`quality_flags[]`、`limitations[]`、`sample`（真实样本的分钟、场次、分母）。这些是可选扩展，不改变最小接口字段名。
- 推理侧必须按状态处理，不能把 `gap` 替换为 0、中位数或“联赛平均”；不能把 `degraded` 静默当 `available`。

## 7. 缓存、限流与冲突

- 缓存：`cache-policy.md` 规定逻辑键 `source_id + player_id + season + competition + field_set`、各类 TTL、失败重试与敏感信息不落缓存。
- 限流：`rate-limit-policy.md` 给出每源预算、并发、退避、日志脱敏；预算为模块侧保守值，永远不能高于供应商合同或实时配额。
- 冲突：`conflict-resolution.md` 规定口径不可比时不合并；层级优先仅用于口径一致的同指标；同层依次看口径、样本量、覆盖率、新鲜度，仍无法裁决则标未解决。有兼容候选时，不兼容候选只进 `excluded_candidates[]`；无兼容候选时，按第 5 节区分 `conflict/unresolved_definition`（至少 2 个合格来源各持互不兼容定义）与 `gap/definition_mismatch`（仅一种不兼容口径）。`conflict` 不是自动可加权：仅 `resolution.status="resolved"` 时选一个 `selected_value` 并降级；未解决时 `for_weighting:false`，保留候选作为限定条件。
- 证据：`evidence-rules.md` 规定 A/B/C/D、结论强度上限、小样本（分钟 < 500 或场次 < 5）、跨联赛与伤病断层。

## 8. 审计日志与脱敏

- 每次检索生成 `retrieval_log_id`；审计日志符合 `retrieval-log.schema.json`，记录查询模板、参数、UTC 时间、来源、层级、请求字段、HTTP/结果状态、重试、样本量、覆盖率、失败原因和降级结果。
- 禁止记录 token、API key、密码、Cookie、Authorization、私钥、带签名的完整 URL。日志只保存脱敏后的参数、错误码、响应字节数/哈希；不保存原始认证头。
- 日志 schema 对敏感属性名设置拒绝模式；写入前仍须由适配器执行字段白名单与值脱敏。发现疑似凭据时丢弃该字段并记 `redaction_applied=true`，不要静默保留。
- 原始快照与审计日志分离：快照仅存授权范围内数据并记录 SHA-256；`raw_snapshot_sha256` 不得由伪造内容填充。
- `retrieval-log.schema.json#/$defs/outcome.failure_code` 只枚举请求/来源级失败与拒答细码（以及身份未能唯一核验的拒答码）；覆盖率不足、样本小、L3 观察等分析层降级或缺口语义写入检索包的 `quality_flags[]` / `gap_reason`，不得伪造成 HTTP/API 失败。`gap_reason` 的完整含义以第 5 节为准。

## 9. 使用步骤（执行者清单）

1. 读 `sources.yaml`，确认所需来源的层级、字段、授权与局限；未核验的契约不得写成实测结论。
2. 读 `field-map.md`，把候选属性映射为规范字段与可接受层级。
3. 按 `query-templates.md` 发查询并保留脱敏日志；失败时按模板降级到备选源，不无限重试。
4. 把归一化后的逐字段结果写入覆盖矩阵；按 `evidence-rules.md` 判证据等级，按 `conflict-resolution.md` 处理多源差异。
5. 按 README 第 5 节输出状态和 JSON；用 `gap-report-template.md` 出缺口报告。
6. 用 `checklists/retrieval-quality-checklist.md` 自检，再交给推理 Skill。

## 10. 当前交付边界

- 本次只新增 `retrieval/` 协议、模板、schema 与示例，没有修改 `SKILL.md` 的消融公式、权重、流程、模板，也没有修改 `sources/` 采集实现。
- `sources.yaml` 中懂球帝、直播吧的定位与已知限制按任务给定口径登记；专业源字段清单是目标字段契约，需授权后验收。不得把“已登记”理解为“已实测可抓取”。
- 任何真实球员检索必须另行运行合规适配器并以 `ok=true` 的真实响应填充；本目录不包含也不生成真实球员统计、坐标、覆盖率或样本量。
- 许可沿用项目根目录的 MIT License。
