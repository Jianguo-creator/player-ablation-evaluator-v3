# 查询模板 · Query Templates

> 版本：3.1.2。模板描述检索协议与伪代码，不是可直接执行的爬虫；真实请求必须通过合规适配器、授权与凭据管理。
> 每个模板的伪代码均须调用日志包装层（`log_event`），记录脱敏后的查询参数、UTC 时间、来源、字段、样本、覆盖率、失败与降级。
> 通用代码：`SELECT = select_source_by_coverage`；`CALL = adapter.get_json_or_html`；`VALIDATE = validate_fields_and_scope`；`NORMALIZE = normalize_units_and_scope`；`GRADE = judge_evidence_grade`；`CONFLICT = resolve_conflict`（见 `conflict-resolution.md`）；`GAP = make_gap`；`BUNDLE` 为输出包。没有真实响应的值一律 `null`，`0` 仅用于有覆盖的真实零值。

## 1. 球员基础信息查询

- **目的**：验证身份，建立规范球员 ID 与来源 ID 的映射，取得基础资料与位置标签；位置标签只作为后续角色假设输入，不是能力结论。
- **输入参数**：`player_ref {name, date_of_birth?, nationality?, current_team?, known_source_ids?}`、可选 `source_scope`、`required_fields=[player_profile]`。
- **请求字段**：`source_player_id`、姓名（含拼写变体）、出生日期、国籍、当前/历史球队、位置标签、身高/惯用脚（若来源提供）及来源更新时间。
- **预期返回**：带来源 ID 与版本时间的候选档案；身份匹配键（至少姓名+出生日期，或缺出生日期时姓名+球队/国籍+其他独立 ID 交叉验证）；位置标签原样保存并注明来源。
- **失败处理**：返回多个同名人选或匹配键冲突 → `gap: identity_ambiguous`，不自动选最高人气；404 → 尝试允许的备选源；超时/5xx 按限流退避；401/403 或验证码 → 记 `auth_required`/`api_failed`/`blocked_or_forbidden`，不绕过；schema 变化 → `schema_changed`，映射待复核。
- **降级方案**：按 `wyscout → sportmonks → csl_official（中超）→ dongqiudi / sofascore → opta` 或字段可用的登记源选择；非官方档案默认最高 B；没有可靠身份匹配则整包不进入球员级评估。
- **证据等级判定**：官方/授权原始档案按来源默认；L2 档案最高 B；媒体简介 C；位置标签沿用来源等级，且不能升格为战术角色事实。来源未标明的字段置空，不根据姓名猜国籍或生日。

```text
query_player_profile(player_ref, source_scope):
  resolved = []
  for s in select_sources_by_coverage(source_scope, "player_profile", player_ref):
    r = CALL(s, /search_or_profile, sanitized(player_ref))
    log_event("player_profile", s, sanitized(player_ref), r.status, fields=["player_profile"])
    if not r.ok: GAP(s, reason_from_status(r)); continue
    for cand in r.candidates:
      if identity_keys_compatible(cand, player_ref): resolved.append(NORMALIZE(cand, s))
  if len(unique_person_ids(resolved)) == 0: return GAP("identity_not_found")
  if len(unique_person_ids(resolved)) > 1: return GAP("identity_ambiguous")
  profile = merge_only_disjoint_verified_fields(resolved)  # 冲突字段保留 conflicts，不覆盖
  return profile, GRADE(profile)
```

## 2. 赛季统计查询

- **目的**：获取目标球员在明确赛季/赛事范围的聚合统计，并逐字段核定覆盖；为 `finishing`、`chance_creation` 等属性供数。
- **输入参数**：`player_id`、`season`、`competition`、`required_fields[]`、可选 `minimum_minutes`（仅用于提示，不替代小样本规则）、`include_penalties` 口径标记。
- **请求字段**：按 `field-map.md` 请求的规范字段：如 `shots`、`goals`、`xg`、`xa`、`key_passes`、`big_chances_created`、`appearances`、`minutes_played`、`shot_conversion_rate` 及其分子/分母、定义版本、更新时间和统计范围。
- **预期返回**：同联赛/赛季/赛事范围的逐字段值（数字或明确的 `null`/缺失）、分钟与场次、覆盖率分母来源；显式 0 与缺失分开。
- **失败处理**：来源不覆盖该赛事/赛季 → `source_not_covered`；字段缺失/未开放 → `field_not_open` 或 `field_not_collected`，并按字段表尝试备选；口径不一且无兼容候选 → 按统一规则记 `gap/definition_mismatch` 或 `conflict/unresolved_definition`；API 失败/限流按策略重试并记录；schema 不匹配 → `schema_changed`；字段值为 0 是有效观察，不是失败。
- **降级方案**：逐字段按 `field-map.md` 的首选→备选顺序降级；同一字段不能把 L2 当 L1；L2 口径可核验最高 B；所有合格源都没有 → gap。无 xG 时不得用射门量、进球数或“机会质量”自造，转 gap。
- **证据等级判定**：取来源默认等级、字段上限、口径核验结果最弱值；`xg/xa` 为模型衍生，须记录模型与版本，L2 最高 B；派生率保留原始分子分母。

```text
query_player_season_stats(player_id, season, competition, required_fields):
  log_id = current_log_id
  candidates, excluded, gaps = {}, {}, []
  for f in required_fields:
    candidates[f], excluded[f] = [], []
  for f in required_fields:
    for s in ranked_sources(f, allowed_layers(f), scope=(season, competition)):
      r = CALL(s, /player_season_stats, {player_id, season, competition, field:f})
      defn = request_definition(s, f)
      log_event("season_stats", s, {player_id, season, competition, field:f}, r.status, defn=defn)
      if not r.ok: gaps.append(GAP(reason_from_status(r), field=f, source=s)); continue
      if not covers(r.scope, season, competition): gaps.append(GAP("source_not_covered", field=f, source=s)); continue
      v = extract_exact_field(r, f)            # 找不到就是 missing，不做模糊猜测
      if v is ABSENT: gaps.append(GAP("field_not_open" if f not in contract(s) else "field_not_collected", field=f, source=s)); continue
      if v is null: gaps.append(GAP("field_not_collected", field=f, source=s)); continue
      c = NORMALIZE_CANDIDATE(r, f, defn)          # 保留原值、等级、覆盖、样本与定义；门槛判定交给 CONFLICT
      if not definition_compatible(c.definition, canonical_definition(f)):
        excluded[f].append((c, "definition_mismatch"))  # 不丢弃原值；CONFLICT 判断是否构成 unresolved_definition
        continue
      candidates[f].append(c)                       # 保留全部兼容候选，不在首个源后 break
  conflict_records, fields = [], {}
  for f in required_fields:
    # 仅兼容候选比数值；同时传入被排除候选与缺口：
    # 无兼容候选时，按已验证的门槛/定义区分 unresolved_definition、definition_mismatch 或普通 gap。
    cf = CONFLICT(f, candidates[f], excluded[f], gaps_for(f))
    if cf: conflict_records.append(cf)
    fields[f] = apply_conflict_and_status(f, candidates[f], cf, excluded[f], gaps_for(f))
  return assemble_bundle(required_fields, fields, gaps, conflict_records, log_id)
```

## 3. 单场事件查询

- **目的**：取得目标球员在某场比赛的真实结构化事件流（射门、传球、带球、防守动作等）及完整性标记，供逐事件计算或审计。
- **输入参数**：`player_id`、`match_id`（或经核验的赛季/轮次定位）、`season`、`competition`、`required_event_types[]`、可选 `include_coordinates`。
- **请求字段**：事件 ID、比赛 ID、时间戳/分钟/补时、阶段（上半场/下半场/加时）、控球方、事件类型、主要球员与相关球员、结果（成功/失败/被挡等）、起止坐标（若请求且可得）、阵容与换人记录。
- **预期返回**：完整时间排序事件数组；每半场/阶段完整性 flags；阵容/出场分钟；事件定义版本。页面文字时间线不是结构化事件流，只在 L2 作低等级线索。
- **失败处理**：缺半场/整场事件或未返回完整性标记 → 不能当完整事件流，记 `field_not_collected`；401/403/404/限流/schema 变化按错误码分类；无事件但覆盖完整且球员出场 → 相关计数可为 0（`observed_zero`）；未出场 → `no_eligible_exposure`，不是 0 表现。
- **降级方案**：只接受 L0/L1 的事件源；L2 媒体报道/文字直播不得转为结构化计数；有坐标需求但源只给事件摘要 → 坐标 gap；不猜测缺漏事件。
- **证据等级判定**：L0/L1 完整事件并校验定义 → A；供应商原始事件未经口径核验 → 最高 B；L2 汇总 -> B（不能输出为逐事件 A）；文字直播 C。

```text
query_match_events(player_id, match_id, season, competition, required_event_types, include_coordinates):
  contract = {"events", "lineups", "minutes", "period_completeness", "event_definition_version"}
  if include_coordinates: contract.add("coordinates")
  reasons = []
  for s in select_event_sources(scope=(match_id, season, competition), accepted_layers=["L0","L1"]):
    r = CALL(s, /match_events, {match_id, player_id})
    log_event("match_events", s, {match_id, player_id}, r.status)
    if not r.ok: reasons.append(reason_from_status(r)); continue
    validation = VALIDATE(r, contract)   # 返回 {ok, gap_reason}；gap_reason 为单一规范码
    if not validation.ok: reasons.append(validation.gap_reason); continue
    if not lineup_shows_played(r, player_id): return GAP("no_eligible_exposure", sample_minutes=0)
    ev = sorted_normalized_events_for(r, player_id)
    return {events: ev, coverage: period_coverage(r), status: "ok", grade: GRADE(r)}
  return GAP(pick_primary_gap_reason(reasons) if reasons else "field_not_open")
```

## 4. 触球区域 / 热图查询

- **目的**：取得真实事件或追踪坐标，支持可视化模块生成热图；没有坐标数据时只报告缺口，不生成假热图。
- **输入参数**：`player_id`、`season`、`competition`、`match_ids[]` 或时间窗、`event_types[]`（如触球、接球、带球、防守动作）、`coordinate_system` 要求、`pitch_dimensions`、`attacking_direction_normalization=true`。
- **请求字段**：每次事件或追踪采样的原始 `(x, y)`、坐标单位与球场尺寸、进攻方向、事件类型/时间/阶段、样本量、采样频率（若追踪）、来源坐标版本与许可证；若热图为供应商预聚合，必须请求其原始坐标定义和样本数。
- **预期返回**：带坐标系统的逐事件/逐帧点集及样本元数据；或者明确缺失原因。只有像素图片、无坐标定义、不可核验的截图不算坐标数据。
- **失败处理**：源只提供图片/聚合色块、不提供原始坐标 → `coordinates_not_available`；坐标字段缺失 → `field_not_collected`；坐标模型/尺寸未知 → `definition_mismatch`；事件只覆盖部分比赛 → 按覆盖规则降级或 gap；API 失败/403 按策略记录。
- **降级方案**：尝试其他具备真实坐标的 L0/L1 事件源；若所有源均无坐标，返回 `gap` 并建议只使用战术概念图（必须标“非真实坐标数据”，且不进入本字段数值）。禁止从热图图片反推/KDE 伪造坐标，禁止将汇总色块当逐点样本。
- **证据等级判定**：经核验的 L0/L1 逐事件坐标 → A（坐标本身是事件事实；xG/热图解释另按相应字段等级）；L2 未核验原始热图/坐标 → 最高 C，只能作探索性可视化并显著标注口径限制；像素图、读图转述 → C/D，不能支撑数值加权。

```text
query_touch_heatmap(player_id, season, competition, match_ids, event_types, coord_req):
  reasons = []
  for s in event_coordinate_sources(allowed_layers=["L0","L1"]):
    # L2 未核验的原始热图/坐标最高只能作 C 级探索材料，不进入本数值查询或加权
    r = CALL(s, /touch_coordinates, {player_id, season, competition, match_ids, event_types})
    log_event("touch_heatmap", s, {player_id, season, competition, match_ids, event_types}, r.status)
    if not r.ok: reasons.append(reason_from_status(r)); continue
    if not HAS_RAW_COORDINATES(r): reasons.append("coordinates_not_available"); continue
    meta = read_coordinate_metadata(r)  # system, x/y ranges, pitch size, direction, event set, n, period
    if not coord_req.accepts(meta): reasons.append("definition_mismatch"); continue
    pts = normalize_direction_and_units(r.records, meta)
    if len(pts) == 0: reasons.append("no_eligible_exposure"); continue
    return {points: pts, metadata: meta, n: len(pts), grade: GRADE(s, coordinate_evidence=true)}
  primary = pick_primary_gap_reason(reasons) if reasons else "coordinates_not_available"
  return GAP(primary, fallback="conceptual_diagram_only_if_explicitly_labeled")
```

## 5. 传球网络 / 关键传球查询

- **目的**：基于完整传球与阵容事件构建指定比赛/时间窗的传球网络，得到网络中心性与关键传球；无完整阵容与事件时不伪造网络。
- **输入参数**：`team_id` 或 `player_id`、`season`、`competition`、`match_ids[]`、`phase`（有球阶段定义）、`min_shared_minutes`、`network_definition`（节点/边/权重/是否含传中与定位球）、`required_fields=[pass_network_centrality, key_passes]`。
- **请求字段**：阵容、换人时间、每名球员逐分钟/事件时间；完成传球的传球者、接球者、结果、起止坐标；射门事件以判定关键传球；定位球/传中标记；完整半场标记。
- **预期返回**：网络构建所需原始事件与时间数据；中心性可重算；关键传球每90分钟及原始次数、口径、样本。
- **失败处理**：无换人/出场分钟或只有聚合触球图 → `field_not_open`/`field_not_collected`，不估算中心性；缺段 → 记覆盖缺口；网络中心性无定义算法 → `definition_mismatch`；L2 仅给“组织核心”文字 → C 线索，不入数值。
- **降级方案**：仅 L0/L1 逐事件源可做事件级网络；若来源只给传球次数矩阵但无同场时间，不能算时间重合网络；没有合格源 → gap，并在限定条件说明不能用热点或声望替代。
- **证据等级判定**：完整事件 + 明确图定义 → A；官方/L2 汇总只按对应上限（B）；C 文字仅背景；跨比赛聚合仍须遵循小样本规则。

```text
query_pass_network(player_id_or_team, season, competition, match_ids, phase, net_def):
  reasons = []
  for s in select_event_sources(scope=(season, competition, match_ids), fields=["passes","lineups","minutes","shots"]):
    r = CALL(s, /passes_and_lineups, {player_id_or_team, season, competition, match_ids, phase})
    log_event("pass_network", s, {player_id_or_team, season, competition, match_ids, phase}, r.status)
    if not r.ok: reasons.append(reason_from_status(r)); continue
    if not COMPLETE(r.lineups_and_minutes) or not COMPLETE(r.passes):
      reasons.append("field_not_collected"); continue
    G = build_shared_minute_pass_graph(r, net_def)   # 节点=出场球员，边=共同在场时的完成传球
    if player_id_or_team not in G: return GAP("no_eligible_exposure")
    metrics = centrality(G, net_def.method)           # 记录归一化所用节点/边/算法
    keys = count_key_passes(r.shots, r.passes, source_def=r.event_definition)
    return {"pass_network_centrality": metrics, "key_passes": keys, "grade": GRADE(s)}
  return GAP(pick_primary_gap_reason(reasons) if reasons else "field_not_open")
```

## 6. 防守动作查询

- **目的**：取得抢断、拦截、夺回球权、对抗、解围及位置纪律等防守事件与成功率，检查效率而非只看跑动。
- **输入参数**：`player_id`、`season`、`competition`、`match_ids/time_window`、`required_fields[]`、`split_by_duel_type=true`、`include_positions=true`。
- **请求字段**：逐事件防守动作类型、尝试/成功结果、地面对抗/空中对抗、区域坐标、是否犯规/被犯规、球队球权转换、分钟样本；解围/拦截等是否含定位球；位置纪律所需阶段/位置/阵型（若请求）。
- **预期返回**：动作事件明细或可核验的聚合与定义；`tackles_attempted`、`tackles_won`、`duels_attempted`、`duels_won` 等分子分母；分钟、场次、覆盖率。
- **失败处理**：只给“防守评分/拼抢次数”或合并各类防守动作 → `definition_mismatch`，不能代入；缺尝试分母 → `undefined_denominator` 或 `field_not_collected`；覆盖不足按规则；API/限流按策略；未出场 `no_eligible_exposure`。
- **降级方案**：首选 L0/L1 事件源（逐事件重建）；L2 仅当字段明确给出成功/尝试与口径时接受，最高 B；用总计估算成功率、用黄牌/跑动替代位置纪律一律禁止，转 gap。
- **证据等级判定**：L0/L1 原始事件 → A；L2 明确聚合 → B；媒体“防守悍将”类描述 C；不因位置纪律差或犯规多而作因果推断。

```text
query_defensive_actions(player_id, season, competition, window, required_fields):
  reasons = []
  for s in ranked_sources_for(required_fields, accepted_layers=["L0","L1","L2"]):
    r = CALL(s, /defensive_events_or_stats, {player_id, season, competition, window, required_fields})
    log_event("defensive_actions", s, {player_id, season, competition, window, required_fields}, r.status)
    if not r.ok: reasons.append(reason_from_status(r)); continue
    validation = VALIDATE(r, required_fields, scope=(season, competition, window))
    if not validation.ok: reasons.append(validation.gap_reason); continue
    if r.minutes == 0 or r.matches == 0: return GAP("no_eligible_exposure")
    out = NORMALIZE_DEFENSIVE(r)   # 0 次尝试时成功率记 null + undefined_denominator，不填 0；该比率字段记 gap
    if r.has_denominator_zero: out.mark_gap("undefined_denominator")
    return out, coverage_from(r), GRADE(s, r.definition)
  return GAP(pick_primary_gap_reason(reasons) if reasons else "field_not_open")
```

## 7. 对抗 / 跑动查询

- **目的**：取得 `total_duels`（对抗频率）与 `distance_covered`、`sprints`、`explosive_bursts`（追踪身体负荷），以及可选 `duel_success_rate`；不把“跑动多”直接等同防守好。
- **输入参数**：`player_id`、`season`、`competition`、`match_ids/time_window`、`requested_metrics[]`、`tracking_system`、`metric_definitions`（阈值、单位）、可选 `include_ball_in_play_only`。
- **请求字段**：对抗：地面对抗/空中对抗尝试与成功、分钟；跑动：总距离（km）、每90分钟、出场分钟、追踪系统名/版本、覆盖帧率/缺失帧、速度/加速度阈值、是否加时、是否含门将；冲刺：阈值与次数；爆发：加速度/持续时间定义与次数。
- **预期返回**：可核验的追踪汇总/帧元数据或逐事件对抗；明确的样本分钟、场次和完整性；无法提供时返回缺口元数据。
- **失败处理**：无追踪许可或接口不支持 → `field_not_open`；403/验证码 → `blocked_or_forbidden`/`api_failed`，不绕过；部分帧缺失或只在部分比赛有追踪 → 按字段覆盖计算并降级/ gap；阈值缺失或系统未知 → `definition_mismatch`；对抗只给成功率无尝试数 → gap/不反推。
- **降级方案**：追踪指标只允许另一家已授权的真实追踪源（并记录系统，不能混算不同阈值系统）；绝不用 L2 事件汇总、跑动传闻、热图面积或带球次数填补。若没有追踪数据，相关字段全部 gap，但 `total_duels` 可独立按 L0/L1/L2 对抗事件获取。
- **证据等级判定**：经核验的追踪系统原始/官方算出指标 → A（并记录系统）；L1汇总无追踪定义最高 B；L2 事件级对抗明确口径最高 B；L3 体测报道/观察不进入这些数值字段（仅另列 C 背景，不入加权）。

```text
query_physical_load(player_id, season, competition, window, metrics):
  log_id = current_log_id
  metrics = dedupe(metrics)
  results, reasons = {}, []
  for m in metrics where m in TRACKING_METRICS:
    allowed = sources_with_real_tracking(m)    # 只含已授权且字段可核验的 L0/L1 追踪源
    r = try_tracking_sources(allowed, player_id, season, competition, window, m)
    log_event("physical_load", r.source if r else None, {player_id, season, competition, window, field:m}, r.status if r else "no_source")
    if r is None or not r.ok or r.value is ABSENT:
      reason = r.reason if r and r.reason else "field_not_open"
      reasons.append(GAP(reason, field=m, note="event_only_or_unverified_source_not_accepted"))
      continue
    attach_tracker_metadata(r)                  # system, frame coverage, thresholds, minutes, sample_matches
    results[m] = r                              # 只有真实返回的追踪值才进入结果
  for m in metrics where m in ["total_duels","duel_success_rate"]:
    r = query_defensive_or_duel_events(..., field=m)  # 走真实事件/明确聚合；分母为 0 时返回 undefined，不填 0
    log_event("physical_load", r.source if r else None, {player_id, season, competition, window, field:m}, r.status if r else "no_source")
    if r is None or r.missing:
      reasons.append(GAP(r.reason if r else "field_not_open", field=m, source=r.source if r else None))
      continue
    results[m] = r
  return assemble_bundle(metrics, results, gaps=reasons, log_id=log_id)   # 缺失项只在 gaps，绝不写入 value=0
```

## 8. 伤病 / 出场时间查询

- **目的**：验证球员出场分钟、缺阵事实和伤病/复出样本断层；区分“因伤缺阵”“正常未入选”“数据没覆盖”。
- **输入参数**：`player_id`、`season`、`competition`、`window`、`required_fields=[appearances, minutes_played, sample_matches]`、`injury_evidence_sources`、可选 `matchday_squad`。
- **请求字段**：逐场名单/首发/替补、替补上场/下场分钟、是否未出场及原因（若来源明确）、官方伤病公告/俱乐部声明、禁赛记录、赛程与比赛日期、数据覆盖范围。
- **预期返回**：逐场出场时间线与公开记录；可查明哪些缺阵有明确伤病证据、哪些只是未入选/无覆盖；断层前后分段所需日期。
- **失败处理**：名单/分钟缺失 → `field_not_collected`，不能推断伤病；仅有媒体传闻 → C 级并标“报道称”，不自动标为已证实伤病；无任何出场记录且无名单覆盖 → `no_eligible_exposure`/`source_not_covered`；多源伤病不一致 → `conflict`（保留官方/俱乐部/媒体及层级）；API 失败按策略。
- **降级方案**：分钟优先取 L0 官方/L1 事件阵容；伤病事实优先 L0 官方公告/俱乐部（按登记来源），其次 L1 授权阵容缺席原因，再次 L3 报道仅线索；没有任何合格源则 gap，不填 0 分钟或虚构伤情。
- **证据等级判定**：官方名单/事件时间 → A（按来源）；L2 名单/汇总 B；媒体报道 C；D 推测不入库。覆盖与样本规则照常，断层按 `evidence-rules.md` 第7节处理。

```text
query_injury_minutes(player_id, season, competition, window):
  official_sources = select_sources(layer in ["L0","L1"], fields_include=["appearances","minutes_played","lineups"])
  timeline, gaps = collect_real_lineup_minutes(official_sources, player_id, season, competition, window)
  # timeline: for each match, status = played_minutes | squad_unused | absent | coverage_unknown
  injury_evidence = collect_documented_injuries(select_allowed_injury_sources(), player_id, window)
  for e in injury_evidence: log_event("injury_minutes", e.source, {player_id, window}, e.status)
  for match in timeline:
    log_event("injury_minutes", match.source, {player_id, match_id}, match.status, minutes=match.minutes)
    if match.status == "coverage_unknown": gaps.append(GAP("field_not_collected", match_id=match.match_id))
  breaks = detect_documented_breaks(timeline, injury_evidence, min_gap_days=30)
  # 仅 documented injury/return 或同活跃赛季无出场>=30天且非赛历解释，才标 sample_break
  segments = split_into_pre_post_windows(timeline, breaks)
  if not enough_minutes_and_matches(post_return_segment):
      if post_return_segment.exposure == 0: gaps.append(GAP("no_eligible_exposure"))
      else: mark_degradation(post_return_segment, "small_sample")   # 不用伤前值代替伤后当前值
  return {timeline, injury_evidence, breaks, segments, gaps, grade: GRADE(sources)}
```

## 9. 多源交叉验证查询

- **目的**：对同一球员/赛季/赛事/字段的多源候选检查口径、单位与差异，按优先级产出冲突记录或裁决，不强制合并。
- **输入参数**：`attribute_or_field`、`player_id`、`season`、`competition`、`candidate_sources[]`（或按字段表默认）、`required_definition`（若固定）、`window`。
- **请求字段**：各源同规范字段的值、原始单位、定义/模型版本、分母、赛季/赛事范围、样本分钟/场次、覆盖率、抓取时间、响应 hash/日志事件 ID。
- **预期返回**：带来源元数据的候选集；可比的冲突对或“仅单项可用”；完整 `conflicts[]` 与最终字段状态。
- **失败处理**：单源失败不等于其他源失败；记录各自 `api_failed`/`auth_required`/`blocked_or_forbidden`/`rate_limited`；某源字段缺失记缺口；同一来源不要重复计数；无任何口径兼容的合格候选时，至少 2 个合格来源各持互不兼容定义 → `conflict/unresolved_definition`，仅一种不兼容口径 → `gap/definition_mismatch`；有兼容候选时，不兼容候选只列 `excluded_candidates[]`。
- **降级方案**：只在字段映射允许的源层级内回退；L0>L1>L2>L3 仅用于可比候选；若只剩 L2 则最高 B；若仅 L3 则数值属性记 `gap/observation_only`、`value=null`，观察另列 `observations[]`（C 级、`used_in_weighting=false`），不进入数值降级；不得用平均值、众数或“看起来合理”消解。
- **证据等级判定**：每个候选先按自身规则判级，最终属性等级取被采用候选/所需字段的最弱等级；`conflict` 不因存在高层级来源就自动升为 available。

```text
query_cross_validate(field, player_id, season, competition, candidate_sources):
  log_id = current_log_id
  cands, gap_records, excluded_candidates, conflict_records = [], [], [], []
  for s in candidate_sources_for(field) ∩ allowed_sources_for(field):
    r = CALL(s, /field_value, {player_id, season, competition, field})
    log_event("cross_validate", s, {player_id, season, competition, field}, r.status)
    if not r.ok: gap_records.append(GAP(reason_from_status(r), source=s)); continue
    c = NORMALIZE_CANDIDATE(r, field)   # value/unit/definition_id/denominator/sample/coverage/fetched_at/grade
    if c.missing: gap_records.append(GAP(c.reason, source=s)); continue
    if c.layer not in accepted_layers(field) or c.coverage_rate is unknown or c.coverage_rate < 0.5:
      excluded_candidates.append((c, "insufficient_gate")); continue   # 保留拒绝原因，不投票
    if not compatible_with_requested(c, required_definition(field)):
      excluded_candidates.append((c, "definition_mismatch")); continue
    cands.append(c)   # 到这里才是口径兼容且通过层级/覆盖门槛的候选
  if cands:
    for g in group_by_compatible_definition_scope(cands):
      if len(distinct_values_within_declared_precision(g)) > 1:
        resolved = CONFLICT(g)   # L0>L1>L2>L3；同层先样本量，再覆盖率，再新鲜度；平手=unresolved_tie
        conflict_records.append(record_conflict(g, resolved, log_id))   # 完整保留 g 的全部候选
      # 数值在显示精度内一致则 agreement；仍按覆盖/小样本标 available 或对应 degraded
  else:
    qualified = qualified_incomparable_sources(excluded_candidates)   # 通过层级/证据门槛、仅因定义不同被排除
    if count_distinct_incompatible_definitions(qualified) >= 2:
      conflict_records.append(unresolved_definition_record(qualified, log_id,
        conflict_type="definition_mismatch", rule="none", for_weighting=false, downgrade="none_unresolved"))
    else:
      gap_records.append(GAP("definition_mismatch", field=field))   # 仅一种不兼容口径或无合格定义
  return field_results_with_status(cands, conflict_records, excluded_candidates, gap_records, log_id)
```

## 10. 缺口探测查询

- **目的**：在发起或完成检索后系统扫描必需字段，明确“哪些没覆盖、为何没覆盖、影响什么、如何降级”；不把缺失伪装成 0。
- **输入参数**：`player_id/scope(season, competition, window)`、`required_fields[]` 或 `required_attributes[]`、`candidate_sources[]`（默认按字段表）、`expected_count`（若已知）、`sample_matches`、`minutes_played`。
- **请求字段**：对每个候选源查其元数据/实际响应：是否登记该字段、是否覆盖目标赛事/赛季/时间窗、是否返回非空/显式零/空值、响应状态、定义是否一致、更新的字段列表、分母与出场名单可确定否。
- **预期返回**：逐字段的真值状态（`observed_zero`/`present`/`covered_null`/`not_open`/`not_covered`/`not_collected`/`definition_mismatch`/`api_failed`）、缺口条目列表、受影响属性与可执行降级；没有缺口时 `gaps=[]`，且没有任何属性处于 `status=gap`。
- **失败处理**：网络/认证/限流/解析失败分别记 `api_failed`/`auth_required`/`rate_limited`/`schema_changed`；不重试不可恢复错误；401/403 不绕过；备选源耗尽仍缺 → 永久缺口（本次检索内）并建议补充来源；`expected_count` 未知 → `expected_count_unknown`（不补分母）；显式 0 不加入 gap。
- **降级方案**：逐字段按 `field-map.md` 走备选源；覆盖率 0.5–0.8 → `degraded`；<0.5、分母未知或证据等级不足 → `gap`；无可用源 → `gap` 并写限定条件；无法排除数据未覆盖时绝不写“没有”。严重缺口影响功能簇定位的，标 `affects_role_cluster=true`。
- **证据等级判定**：缺口本身无统计值，不判 A/B/C/D；导致缺口的响应/日志保留来源、字段和状态。若某字段实际有值，按该字段规则判级；仅媒体观察的缺口线索可记 C，不入数值。

```text
query_gap_probe(player_id, season, competition, window, required_fields, expected_count_hint):
  gaps, states = [], {}
  for f in required_fields:
    found_non_null, found_zero, candidate_states = False, False, []
    for s in ranked_sources(f):
      info = CALL(s, /metadata_or_field_probe, {player_id, season, competition, window, field:f})
      log_event("gap_probe", s, {player_id, season, competition, window, field:f}, info.status)
      if not info.ok: candidate_states.append((s, reason_from_status(info))); continue
      if not covers(info.scope, season, competition, window): candidate_states.append((s,"not_covered")); continue
      if not info.has_field_contract(f): candidate_states.append((s,"not_open")); continue
      if info.missing_reason == "schema_changed": candidate_states.append((s,"schema_changed")); continue
      if info.value is null: candidate_states.append((s,"covered_null")); continue
      if info.value == 0: found_zero = True; break   # 真实 0，不是缺口
      found_non_null = True; break
    if found_non_null: states[f] = "present"
    elif found_zero: states[f] = "observed_zero"
    else:
      states[f] = pick_primary_gap_state(candidate_states)   # 保留全部尝试原因
      gaps.append(build_gap(f, candidate_states, affected_attributes(f), degradation_for(f)))
    # expected_count 由名单/赛程/真实合同确定；hint 不是凭据，无法验证时不得造分母
    if not known_positive_expected_count(f, season, competition, window):
      if states[f] in ["present", "observed_zero"]: states[f] = "coverage_unverifiable"
      gaps.append(build_gap(f, [("coverage_audit", "expected_count_unknown")], affected_attributes(f), "gap"))
      # 若取数本身也失败，同一字段可同时保留取数失败与分母未知两条，按 gap_id 区分
  return {field_states: states, gaps: gaps, retrieval_log_id: current_log_id}
```

## 模板共用错误码与降级底线

| 真实情况 | 中间状态 | `gap_reason` / 处理 |
|---|---|---|
| 源覆盖该范围并返回真实数值 0 | `observed_zero` | 非 gap；`value=0` 计入覆盖 |
| 源声明字段但该球员/比赛记录为空、未采到 | `covered_null` / `not_collected` | `field_not_collected`；不改写为 0 |
| 源不开放或未发布字段/能力（无追踪、无事件流、未采集） | `not_open` | `field_not_open` / `field_not_published` / `coordinates_not_available`；尝试允许的 L0/L1 备选，不用估算 |
| 源不覆盖该联赛/赛季/时间窗 | `not_covered` | `source_not_covered` |
| 定义、单位或坐标系统不可比 | `definition_mismatch` | 不进入数值比较、不替换、不平均；有兼容候选则列 `excluded_candidates[]`；无兼容候选且至少 2 个合格来源各持互不兼容定义 → `conflict/unresolved_definition`，仅一种不兼容口径 → `gap/definition_mismatch` |
| 缺少认证/授权或 401/403 | `auth_required` / `blocked_or_forbidden` | 不记 0，不绕过；写 gap 并给修复建议 |
| 超时、5xx、429 等暂时故障 | `retryable_error` | 按策略有限重试，耗尽后 `api_failed` 或 `rate_limited` |
| 分母为 0 或无法定义比率 | `undefined` | `undefined_denominator`；值置空，不填 0% |
| 覆盖 <0.5 或分母未知 | `unusable_coverage` | `gap`（`expected_count_unknown` / `coverage_below_threshold`） |
| 覆盖 0.5–0.8 | `partial_coverage` | `degraded`，降权标注 |
| 出场分钟 <500 或场次 <5 | `small_sample` | `degraded`，不得强结论；0 出场则 gap |
| 仅 L3 定性观察/媒体线索 | `observation_only` | 数值属性 `status=gap`、`gap_reason=observation_only`、`value=null`；另列 `observations[]`（C 级、`used_in_weighting=false`）；不得标数值 `degraded` |
| 口径兼容的合格来源数值不一致 | `conflict` | 保留候选；`resolved` 才可选一个值并降级；`unresolved_*` 不自动入加权 |
