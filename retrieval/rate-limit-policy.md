# 限流、退避与日志脱敏策略 · Rate-Limit Policy

> 版本：3.1.2。适用于所有联网适配器。它们是调度器必须执行的保守上限，不是对上游容量的声明；任何来源的服务条款、robots 规则、API 配额、合同或 `Retry-After` 比本表更严格时，取更严格者。禁止以换 IP、换 UA、清 Cookie、模拟验证码或轮换账户等方式规避限流或访问控制。

## 1. 每源每分钟上限与并发

| `source_id` | 默认请求上限（每分钟） | 单源最大并发 | 允许突发 burst | 获取方式/备注 |
|---|---:|---:|---:|---|
| `dongqiudi` | 12 | 1 | 2 | 仅自愿公开页面/公开只读 JSON 端点；单线程、只读 GET，先检查条款与 robots |
| `zhibo8` | 6 | 1 | 2 | 公开文章/赛程页面，低频串行；不抓登录/付费/评论纯用户内容 |
| `csl_official` | 6 | 1 | 1 | 仅公开发布内容；无官方可授权接口时只把公开公告作为 L0 文档，不假设有技术统计 API |
| `opta` | 60 | 2 | 5 | 仅已签约授权 API，按合同配额取更小值 |
| `statsbomb` | 30 | 1 | 3 | 仅公开/授权数据端点，尊重许可与署名要求 |
| `stats_perform` | 60 | 2 | 5 | 仅已授权 API，以合同为准；无合同不调用 |
| `sportmonks` | 30 | 1 | 3 | 仅有效订阅/API token，按套餐限制取更小值 |
| `wyscout` | 20 | 1 | 3 | 仅已配置凭据的订阅账号/API，遵守许可协议；不抓取受限内容 |
| `sofascore` | 6 | 1 | 1 | 未获准/robots/403 时不请求；不得绕过反爬；仅探索性、默认最高 B/C |
| `footystats` | 6 | 1 | 1 | 仅条款允许的公开页面或授权；无授权不抓取付费字段 |
| `manual_observation_l3` | 0 | 0 | 0 | 离线人工记录，不发起网络请求；L3 观测只能定性 |

- “请求”包括首次调用、重试、翻页、缓存回源的 HTTP 请求；读取本地缓存不计入上游请求。并发与每分钟预算对同一 `source_id` 的所有调用方共享（全局调度器/跨进程单一服务），不仅限于单个任务。
- burst 是瞬时额外额度（令牌桶容量或短窗突发上限），用尽后必须等令牌按每分钟上限匀速恢复。示例：`dongqiudi` 名义 12 rpm 即约每 5 秒 1 次；burst=2 只允许最多两次紧邻的起始突发，之后重新排队。`csl_official`/`sofascore`/`footystats` 类低额度源的 burst 均为 1，必须串行且不突发。
- 采用**每源独立漏斗**：滑动 60 秒窗口记录带时间戳的预算令牌或令牌桶（速率 `rpm/60`、桶容量 `burst`、初始令牌不超过 burst）；请求前获得“速率预算 + 并发信号量”两个许可；完成/失败后释放并发许可并记账。
- 默认队列策略：FIFO + 公平轮转；单源等待队列上限 50；单次逻辑请求最长排队+执行 60 秒，超时返回 `rate_limited`/`api_failed` gap 并建议稍后重试，不阻塞整个检索。不得通过并发分片绕过同源上限。
- 预算基于真实响应动态校准：若上游返回 `X-RateLimit-Remaining`/Reset/Retry-After，把该源的有效速率或暂停时间下调到更严格值并记录（不记凭据）。遇到 HTTP 429 或 WAF/验证码/403 立即熔断该源，不再自动排队重试；只有显式降额恢复/授权修复后才重新启用。

## 2. 退避与重试

- 默认可重试错误：网络超时/DNS/连接重置、408、5xx、在预算内且可等待的 429。默认 `max_attempts=3`（初试 + 最多 2 次重试）；不重试 400/401/403/404/422、验证码、robots 拒绝、字段未开放/口径不符等不可恢复情况。
- 指数退避：第 `k` 次失败后 `delay = min(30s, 1s × 2^(k-1)) + jitter`，`jitter ∈ [0, 0.2×delay]`；k=1 约 1–1.2s，k=2 约 2–2.4s。`Retry-After` 可解析且在 60 秒预算内时以它为准，否则记 gap。等待期间不得让该源其他请求“插队”消耗额度。
- 重试计入每分钟预算和并发上限；不更换网络身份/代理/UA，不绕过任何阻止。单次逻辑查询最多 3 次上游尝试，耗尽即输出 `api_failed`/`rate_limited` gap 并附错误码、尝试次数、下次建议；绝不填 0/中位数。详见 `cache-policy.md`。
- 连续失败熔断：同一源连续 3 个请求出现 401/403/429/验证码或连续 5 个 5xx/超时后，暂停该源新任务（默认冷却 5 分钟，429 按 Retry-After 取更长）；期间对该源的字段返回 gap 并建议授权/稍后补数。此熔断不跨源共享错误，不把 DQ 的失败归因于其他源。

## 3. 调度伪代码（执行要求）

```text
acquire(source_id, logical_deadline):
  budget = PER_SOURCE[source_id]                    # rpm, concurrency, burst
  wait_for_sliding_window_and_token_bucket(source_id, rate=budget.rpm/60, capacity=budget.burst)
  semaphore[source_id].acquire(timeout=remaining(logical_deadline))  # 并发许可
  if circuit_open(source_id) or paused_until[source_id] > now(): release(); return RATE_LIMITED_GAP
  log_attempt_metadata_without_secrets(source_id, timestamp_utc, attempt)
  return permit

call_with_policy(source_id, request):
  for attempt in 1..3:
    permit = acquire(source_id, deadline); if not permit: return gap(rate_limited/api_failed)
    resp = SAFE_ADAPTER_CALL(source_id, request)     # 适配器只取白名单公开/授权内容
    release(permit)
    if resp.ok and VALIDATE_FIELDS(resp): return resp
    if not retryable(resp) or attempt == 3: classify_gap_and_log(); return gap
    pause_this_source(source_id, backoff_or_retry_after(attempt, resp)); log_retry(attempt, delay)
  return gap(api_failed)
```

- 适配器必须在请求前检查 `sources.yaml` 的 `legal_or_tos_notes`、`adapter_status`、认证与覆盖范围；`blocked_or_forbidden` 或 `not_configured` 时不发起请求。返回 403/验证码/robots 拒绝时就停，不重试规避。

## 4. 日志脱敏规则

允许记录：`log_id`/`event_id`、UTC `timestamp`、`source_id`、`layer`、`template_id`/`operation`、已脱敏的端点模板与查询参数（球员/赛季/赛事/字段集/时间窗）、请求字段、样本量、覆盖率、证据等级、HTTP 状态码、尝试次数/退避毫秒、限流剩余额度（数值）、响应内容 SHA-256、缓存命中与键指纹、失败分类/脱敏后的错误摘要。

禁止记录（即使“只写日志/调试模式”也不可以）：

- `Authorization`、`Proxy-Authorization`、`X-API-Key` 等认证头及其值，`token`、`api_key`、`access_key`、`secret`、`password`、`passwd`、`private_key`、JWT、OAuth refresh/access token；
- Cookie、sessionid、登录票据、CSRF token、签名 URL 的查询串/临时凭据、带凭据的数据库连接串、私钥、密钥文件路径/内容、`.env` 内容；
- 完整原始请求/响应头、原始响应 HTML/JSON 正文、可能含 PII 的评论文本；错误消息先移除认证片段并截断到 512 字符。

执行方式：日志写入前用白名单构造新的脱敏对象（不靠对原始字符串做一次 `replace`）；丢弃 `headers`、`cookies`、`auth`、`credentials` 等字段；URL 只保留协议+主机+路径，去除 userinfo、查询串与片段；若异常堆栈可能含密钥也不入日志。`retrieval-log.schema.json` 不含 headers/认证字段；如引用了缓存指纹，只存哈希前缀。日志/缓存文件不提交真实凭据；凭据只从环境变量/系统密钥库读取且不进 git。若误记凭据，立即停止输出该日志、移除并轮换受影响凭据，通知负责人；不要静默继续。

## 5. 审计与复核

- 每次运行可按 `source_id` 汇总：窗口内请求数、429/5xx/4xx 次数、平均延迟、重试次数、并发峰值、暂停记录；由调度器在 `retrieval-log_id` 下脱敏保存，不含 token。
- 超过预算、未按 Retry-After 暂停、对 403 自动重试、日志含敏感值均视为严重实现缺陷，应在质量检查中阻断发布。发现上游限流异常严格时，应降低本地上限而不是规避。
