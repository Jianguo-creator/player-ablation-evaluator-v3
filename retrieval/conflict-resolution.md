# 多源冲突处理规则 · Conflict Resolution

> 版本：3.1.2。核心：**先判是否可比，再按层级与样本量裁决，始终保留差异；不取平均、不取众数、不择优造数、不静默覆盖。** 本规则是检索模块的字段仲裁协议，不修改推理 Skill 的消融公式。

## 1. 什么才算冲突

仅当以下条件**全部一致**，两个候选值才进入冲突比较：

1. 同一核验后的球员身份；同一赛事、同一赛季、同一统计时间窗/比赛集合；
2. 同一字段定义与口径（含点球、加时、定位球、分母、每90分钟换算、位置/角色范围等）；
3. 同一计量单位与精度语义，且坐标类数据具有可换算的坐标系统/方向；
4. 同一比赛集合/有效样本范围（不能把杯赛+联赛混值与仅联赛值相比，也不能把伤愈复出后窗口与赛季全窗相比）。

不满足者记为 `incomparable`（细分 `scope_mismatch`、`definition_mismatch`、`unit_mismatch`、`window_mismatch`、`coordinate_system_mismatch`），分别保留候选与原因；**不裁决数值谁对谁错**，也不把不可比候选拿去平均、投票或按层级压过兼容候选。

- **存在符合请求口径且通过覆盖/证据门槛的兼容候选**：只比较兼容候选；其他候选进 `excluded_candidates[]` 并记 `definition_mismatch`（或相应原因）。
- **没有任何兼容候选，且至少两个可接受层级的合格来源各持互不兼容定义**：这是多源定义冲突，非普通缺口。输出 `status="conflict"`、`resolution.status="unresolved_definition"`、`conflict_type="definition_mismatch"`、`rule="none"`、`selected_source=null`、`selected_value=null`、`for_weighting=false`、`downgrade="none_unresolved"`，保留各定义、原始值、来源、层级和样本。
- **没有任何兼容候选，但只有一种不兼容口径（即使多个同口径来源重复）或没有其他合格定义**：不构成多源定义冲突，输出 `status="gap"`、`gap_reason="definition_mismatch"`、`value=null`，不进入加权。范围、单位或报告窗口不匹配同理按此二分处理；不可比的候选仍全部保留。

- 同一上游供应商经多个网址/聚合器转载只算**一个独立来源**（按 `upstream_origin` 去重），不能因出现两次就加权或投票。
- 显示精度差异：若候选在各自声明的显示精度舍入后完全相等（例如只显示到一位小数），记为 `agreement_with_rounding`，不制造伪冲突；原始精度可保存但不得声称比来源显示精度更精细。整数计数、训练值不做任何容差放宽。

## 2. 来源优先级

**显式层级优先：`L0 > L1 > L2 > L3`。** 但只在所有候选均通过覆盖/证据门槛且口径可比时应用；L0 的一条窄范围或不足以代表该字段的候选不能仅凭层级压过更完整、口径相符的 L1。覆盖门槛和证据等级在仲裁前独立审查：

- 数值加权字段：候选须满足对应字段可接受层级，且 `coverage_rate ≥ 0.5`（`<0.5` 或分母未知不是可用候选；`0.5–0.8` 可候选但必须降级）；证据等级不低于字段表要求/上限规则。L3 观察只能定性，**永不作为数值候选**。
- 小样本 `minutes<500` 或 `matches<5`（出场 >0）的候选不可在未降级情况下胜出：若较高层候选口径可比、覆盖与等级达标但样本小，仍按层级优先，胜出结果必须标注 `small_sample` 并降级；较低层候选的大样本不能越层顶替。只有当较高层候选先因覆盖/等级/定义门槛被排除时，才在剩余合格候选中继续。0 出场不是候选值而是 gap。
- 所有候选必须在同一核验身份与请求口径下；不合规的候选进入 `excluded_candidates[]` 并写原因，不进入数值比较。

### 同层规则（L0 与 L0、L1 与 L1 等）

按以下顺序比较，前一项能区分即停止；不能用声望/品牌/页面流量代替：

1. **口径匹配度与可复现性**：与请求规范定义完全一致 > 定义版本可复核且单位/分母/范围更完整；定义不一致不进入数值比较（先按第1节处理）。
2. **有效样本量**：在口径一致的前提下，样本量更充分者优先。以该字段实际有效样本为准，优先使用有效出场分钟；追踪/事件字段需同时比较有效事件分母或覆盖帧比例。不能只看原始事件条数或总样本，分母不可比时不裁决。没有双方可证明的样本量时，不凭猜测较大小。
3. **覆盖率**：同口径同样本量下，`coverage_rate` 更高（且分母有效）优先；不能把缺失记作零来提高覆盖率。
4. **新鲜度/版本**：同口径同样本量同覆盖率时，来源更新/抓取时间更新的合格快照优先；旧快照标为 `superseded`，保留在冲突记录。若不同快照对应不同比赛集合/统计窗口，回到第1节作不可比处理，不按新鲜度裁决。
5. **仍平手或无法比较**：`resolution="unresolved_tie"`，不随意选择；`for_weighting=false`，保留所有候选，标 `conflict`，建议补充可复现的来源/口径信息。

> 小样本、低覆盖或定义不符的更高层候选若不合格，先被排除并记原因；是否由较低层候选顶替由字段表与覆盖规则决定，但不得抹掉排除记录。L3 永不顶替数值字段。

## 3. 裁决结果与对加权接口的约束

出现可比候选数值/决策差异时，统一输出：

```json
{
  "field": "<canonical_field>",
  "status": "conflict",
  "value": null,
  "resolution": {
    "status": "resolved | unresolved_tie | unresolved_definition | unresolved_insufficient",
    "rule": "<layer_priority | same_layer_sample | same_layer_coverage | freshness | none>",
    "priority_order": ["L0", "L1", "L2", "L3"],
    "selected_source": "<source_id | null>",
    "selected_value": "<number|null>",
    "selected_snapshot_id": "<snapshot id | null>",
    "for_weighting": true,
    "downgrade": "degraded_conflict",
    "required_limit_statement": "<必须写入limitations的句子>"
  },
  "candidates": [
    {
      "source_id": "<id>",
      "layer": "<L0|L1|L2|L3>",
      "value": "<原始数值或null>",
      "unit": "<unit>",
      "definition_id": "<definition/version>",
      "scope": {"season": "<...>", "competition": "<...>", "window": "<...>"},
      "coverage_rate": "<0..1|null>",
      "sample_minutes": "<int|null>",
      "sample_matches": "<int|null>",
      "evidence_grade": "<A|B|C|D|null>",
      "fetched_at": "<ISO8601 UTC>",
      "snapshot_id": "<snapshot id>"
    }
  ],
  "conflict_type": "<value_difference | rounding_agreement | definition_mismatch | scope_mismatch | ...>",
  "excluded_candidates": [
    {"source_id": "<id>", "reason": "<not_comparable|coverage_below_threshold|small_sample|layer_not_accepted|...>"}
  ],
  "explanation": "<仅描述规则与数据差异，不推测原因>"
}
```

> 上面是结构模板；尖括号占位符不是实际数据。真实输出中每条候选均来自带时间戳的成功响应，不预填数值。

- **`status="conflict"` 且 `resolution.status="resolved"`**：推理 Skill 只能使用 `selected_value` 一个值，不得把两个值都加入加权；必须先应用冲突降权（`downgrade="degraded_conflict"`，至少按 `degraded` 规则处理并写限定条件），输入证据等级不得因此提升。若所选候选本身已是 `degraded`（如部分覆盖/小样本），保持或进一步降权并列出所有触发原因。若选择后仍不满足字段的最小证据门槛，则按 `unresolved_insufficient`，`for_weighting=false`。
- **`status="conflict"` 且 `resolution.status` 为 `unresolved_*`**：不得选择、平均或投票入加权，`for_weighting=false`；在消融矩阵中按“无法从该字段判断”处理并写限定条件，不得把冲突当作数值 0 或能力弱的证据。推理报告的限定条件必须保留两值（及来源/口径）与未裁决原因。
> 状态语义：仅 `resolution.status="resolved"` 时 `rule` 为命中的优先级规则、`selected_source`/`selected_value`/`selected_snapshot_id` 非空、`for_weighting=true`、`downgrade="degraded_conflict"`（若选中候选同时小样本/部分覆盖，保留并追加对应标记，至少仍为冲突降级）；任何 `unresolved_*` 时 `rule="none"`、`selected_source=null`、`selected_value=null`、`selected_snapshot_id=null`、`for_weighting=false`、`downgrade="none_unresolved"`。模板中的 `candidates` 在 `unresolved_definition` 时必须列全所有合格但互不兼容定义的来源，不能只留一个。

- **`status="conflict"` 的 `value` 顶层字段保持 `null`**，避免调用方误读；唯一可供推理的数值位于 `resolution.selected_value`。如果已裁决并最终只保留一个数值状态，也必须在 `conflicts[]` 与原响应日志中保留所有候选，绝不可删掉败方值。不得将 `status` 静默改为 `available` 掩盖冲突。
- 仅在不存在任何可比冲突时，才可为 `available`（`>=0.8` 且证据/样本合格）或 `degraded`（`0.5–0.8`、小样本、跨联赛、断层等）。`gap` 不入加权，也不因冲突而变成可用。

## 4. 统计口径冲突（重点）

- 例：不同供应商的 `xa` 模型版本不同、`duel_success_rate` 分母（是否含空中/是否含犯规）不同、`sprints` 速度阈值不同、`progressive_pass` 推进距离阈值不同、Opta 与 Wyscout 对“对抗/关键传球”的判定不同、xG 是否含点球不同。上述均先视为**定义不可比**；保留各自定义与原始值，不强行统一成“同一指标”后取最大/平均。若请求口径明确匹配其中一个，并且该候选通过覆盖/证据门槛，只采用兼容候选并保留不兼容候选于 `excluded_candidates[]`；若无兼容候选且至少两个可接受层级的合格来源各持互不兼容定义，则 `status="conflict"`、`resolution.status="unresolved_definition"`、`conflict_type="definition_mismatch"`、`rule="none"`、`for_weighting=false`、`downgrade="none_unresolved"`；若只有一种不兼容口径（即使多个同口径来源重复）或没有其他合格定义，则 `status="gap"`、`gap_reason="definition_mismatch"`、`value=null`，不进入加权。
- 不得用某来源去“纠正”另一个来源的原始统计；如需统一，只能在检索之外由获得授权且可复核的重算产生新定义版本（需记录映射、公式与审计），并作为新的规范口径重新登记。检索模块不自行假设换算公式。
- 若同一来源同一字段存在两个口径/版本（例如模型升级），按版本分开；旧版本标 `superseded`，保留更改记录，不能把跨版本差异当真实能力变化。来源未声明版本时，无法证实时效与可比性，应降低证据上限、在质量标志/限定条件中记录“定义版本未知”，并按定义不可比的规则决定其能否作为兼容候选；不得伪造成 `conflict` 或 `gap` 的规范原因码。

## 5. 裁决执行伪代码

```text
resolve_conflicts(field, raw_candidates, requested_scope_definition):
  norm, gaps, incomparable, excluded = [], [], [], []
  for c in raw_candidates:
    log_snapshot(c)                              # 原始值、来源、定义、时间；不打印凭据
    if c is null or c.status not in ["available","degraded"]:
      gaps.append(gap_for(c)); continue
    if not comparable_scope(c.scope, requested_scope_definition): incomparable.append((c, "scope_mismatch")); continue
    if not verified_convertible(c.unit, requested_scope_definition.unit): incomparable.append((c, "unit_mismatch")); continue
    if c.layer not in accepted_layers(field) or c.evidence_grade not acceptable_for(field, c.layer):
      excluded.append((c, "insufficient_gate")); continue
    if c.coverage_rate is UNKNOWN:
      excluded.append((c, "coverage_unknown")); continue
    if c.coverage_rate < 0.5:
      excluded.append((c, "coverage_below_threshold")); continue
    if not definition_compatible(c.definition, requested_scope_definition):
      incomparable.append((c, "definition_mismatch")); continue
    if (c.minutes is KNOWN and c.minutes < 500) or (c.matches is KNOWN and c.matches < 5):
      c.pending_small_sample = true                 # 可候选，但任何裁决结果必须标 small_sample 并降级
    norm.append(c)
  if len(norm) == 0:
    qualified_defs = {c.definition_id: c for (c, reason) in incomparable
                      if reason == "definition_mismatch" and c.layer in accepted_layers(field)}
    # 仅统计本身通过层级/证据/覆盖门槛、纯粹因定义不同而被排除的合格来源
    if len(qualified_defs) >= 2:
      return make_conflict_record(status="conflict", resolution="unresolved_definition", rule="none",
        selected_source=null, selected_value=null, selected_snapshot_id=null,
        for_weighting=false, downgrade="none_unresolved",
        conflict_type="definition_mismatch", candidates=list(qualified_defs.values()),
        excluded_candidates=excluded + [(c, r) for (c, r) in incomparable if r != "definition_mismatch"],
        explanation="无候选符合请求口径，且至少两个可接受层级的合格来源各持互不兼容定义")
    return gap_from_attempts(...)                 # 仅一种不兼容口径→GAP("definition_mismatch")；其他按真实规范原因，不造数
  # 到这里每个 norm 候选口径兼容且通过层级/证据/覆盖门槛
  if values_agree_within_declared_display_precision(norm):
    return agreement_record(norm)                 # 不算冲突；按覆盖/小样本/断层保留 available 或对应 degraded
  max_layer = highest_numeric_layer(norm)         # L0 最高；L3 永不进入数值候选
  pool = [c for c in norm if c.layer == max_layer]
  if len(pool) == 1:
    winner, rule = pool[0], "layer_priority"
  else:
    pool2 = candidates_with_max_sample_size(pool, field)   # 有效分钟/有效事件分母/覆盖帧须可比
    if len(pool2) == 1: winner, rule = pool2[0], "same_layer_sample"
    else:
      pool3 = candidates_with_max_coverage_rate(pool2)
      if len(pool3) == 1: winner, rule = pool3[0], "same_layer_coverage"
      else:
        pool4 = candidates_with_most_recent_fresh_snapshot_same_window(pool3)
        if len(pool4) == 1: winner, rule = pool4[0], "freshness"
        else:
          return make_conflict_record(status="conflict", resolution="unresolved_tie", rule="none",
            selected_source=null, selected_value=null, selected_snapshot_id=null,
            for_weighting=false, downgrade="none_unresolved", conflict_type="value_difference",
            candidates=norm, excluded_candidates=excluded + incomparable,
            explanation="同层规则用尽仍无法唯一裁决，不平均、不投票")
  quality_flags = []
  if winner.pending_small_sample: quality_flags.append("small_sample")
  if winner.coverage_rate < 0.8: quality_flags.append("partial_coverage")
  downgrade = "degraded_conflict_and_small_sample" if "small_sample" in quality_flags else "degraded_conflict"
  rec = make_conflict_record(status="conflict", resolution="resolved", rule=rule,
                             selected_source=winner.source, selected_value=winner.value,
                             selected_snapshot_id=winner.snapshot_id, for_weighting=true,
                             downgrade=downgrade, quality_flags=quality_flags,
                             conflict_type="value_difference", candidates=norm,
                             excluded_candidates=excluded + incomparable,
                             explanation="规则按层级→同层样本量→覆盖率→新鲜度唯一选中；原始差异与落选候选完整保留")
  audit_log("conflict_resolved", field, rule, selected_source=winner.source,
            all_sources=[c.source for c in norm] + [c.source for (c, _) in excluded],
            snapshot_ids=[c.snapshot_id for c in norm]) # 仅元数据，无凭据
  return rec
```

## 6. 审计与复核清单

- [ ] 已保存每个候选的原始值（含原始精度/单位）、来源、层级、定义版本、范围、样本量、覆盖率、抓取时间/响应摘要，不以结论替代快照。
- [ ] 已先检查身份/赛季/赛事/窗口/口径/单位/坐标系统是否一致；不一致没有被说成“数值矛盾”。
- [ ] 已应用层级或同层规则并写 `rule`；没有用品牌权重、平均值、众数或猜测取代。
- [ ] 已把落选/被排除候选和原因保留在 `conflicts[]` 或审计日志；未静默覆盖。
- [ ] 已把 `resolution.for_weighting`、降级、所需限定语传达给推理 Skill；未裁决不可入加权，已裁决只入一个值且降级。
- [ ] `conflicts[]` 的差异与解释可复核；没有记录 token、Cookie、密码、私钥或签名 URL；没有生成虚构示例数字。

## 7. 失败模式与修复

| 失败模式 | 后果 | 修复动作 |
|---|---|---|
| 直接把 L2 高值覆盖 L1 低值 | 证据层级倒挂、结果偏乐观 | 回到层级/门槛规则；记录覆盖门控与差异 |
| 不同定义合并比较或取平均 | 伪精确、不可复现 | 有兼容候选只用兼容候选并保留 `excluded_candidates[]`；无兼容候选时，至少两个合格来源各持互不兼容定义 → `conflict/unresolved_definition`，仅一种不兼容口径 → `gap/definition_mismatch` |
| 只保留赢家删除败方 | 无法审计 | 保留 `conflicts[].candidates` 与审计快照 |
| 冲突值直接进消融或把冲突当 0 | 无依据判断属性强弱 | 未裁决 `for_weighting=false`；已裁决仅选一个值并降级 |
| 用较小样本/缓存陈旧来源获胜 | 偏差或过期 | 检查同层样本量→覆盖率→新鲜度；过期快照失效重取 |
| 页面/媒体观察当作 L2 数值 | 证据等级虚高 | 按字段表层级与上限制裁；L3 永不数值加权 |
