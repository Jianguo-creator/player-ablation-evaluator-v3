# 热图规范

版本：3.0.0。**没有可追溯坐标，就没有真实热图。** 本规范定义数据、坐标、样本、密度、色标、证据、限定条件与自动水印。机器可校验结构见 [visualization.schema.json](schemas/visualization.schema.json)。

## 1. 数据源与三种模式

| `provenance.type` / `data.mode` | 输入 | 脚本行为 | 允许的用途 |
|---|---|---|---|
| `observed` / `coordinates` | 真实事件/追踪点，带非空 `points` | 绘制真实热图；不加“合成/概念”水印 | 作为真实证据展示；仍受样本与口径限制 |
| `synthetic_demo` / `coordinates` | 人工合成的坐标点，非真实球员 | 绘制演示图并强制水印“合成演示数据｜非真实数据” | 测试、教学、UI 示例；不得用于真实球员结论 |
| `conceptual` / `conceptual` | 无坐标；作者给定 `zones` 与 `level` | 默认退出码 2 报错；仅 `--allow-conceptual` 时画分区示意并强制水印“非真实数据｜概念热区，非真实坐标数据” | 仅表达定性分区；不得称为真实热图或 KDE |

`provenance.data_sources` 必须列来源/版本/访问日期（真实数据）或明确“合成演示数据/分析协议”。`evidence_grade` 取 A/B/C/D 并给理由。

## 2. 坐标系统

### 2.1 统一契约

- 球场长轴 `x`：`0 → 105` 米（向进攻方向为正）；短轴 `y`：`0 → 68` 米。原点 `(0,0)` 在左下角，x 向右、y 向上。`pitch.coordinate_system="pitch_105x68_m"`, `unit="m"`, `origin="bottom_left"`。
- `pitch.attacking_direction`：`left_to_right` 或 `right_to_left`，描述**原始数据中球队进攻方向**。若为 `right_to_left`，脚本先把 `x` 转为 `105 - x`，最终绘图始终从左向右进攻；规格原值保留以便审计。
- 只接受数值有限、且在球场范围 `[0,105] × [0,68]` 内的点；越界点报错，不静默裁剪。可选 `weight > 0` 参与密度加权；不提供时权重为 1。
- 不能从区域计数、热区截图、文字描述反推真实坐标点；坐标缺失就不能画 observed KDE。

### 2.2 从供应商坐标转换（预处理，不在脚本内自动猜）

转换必须在写入 `points` 前完成并记录：原始系统/单位、原点与 y 轴方向、是否镜像进攻方向、转换公式或代码版本。通用公式（当原始原点同为左下角且 y 向上时）：

`x_m = x_raw / length_raw × 105`；`y_m = y_raw / width_raw × 68`。

若原始 y 向下，先 `y_up = height_raw - y_raw`；若原始进攻方向与目标相反，再 `x_m = 105 - x_m`（或等价地设置 `attacking_direction=right_to_left`，两者不可重复镜像）。若原始 0–100 归一化，先按供应商文档确认每轴尺度与中心/方向。**不同供应商的“前场”方向与 y 轴约定可能不同，必须查当期文档；本协议不假设某商业供应商的唯一约定。**

## 3. 样本与事件定义

`sample` 对坐标模式必须包含：

- `n_events`：点数；必须等于 `len(points)`（加权不改变点数）。冲突时脚本报错，不能任选一个。
- `n_matches`：贡献这些点的比赛数（正整数）。若数据实际覆盖多场但只抽样部分点，写明 `event_filter` 与抽样方法，避免把事件子集说成完整输出。
- `minutes`：样本对应出场分钟（>0）。它是解释率的分母，不表示每个点独立。
- `period`、`competition`、`team_context`：时段、赛事、球队/教练与角色语境（非空字符串）。合成示例也必须写“合成演示”。
- 可选 `event_filter`：事件定义/过滤规则（如“运动战带球推进”，不得用空泛“全部表现”）。

概念模式 `sample` 至少写 `period` 与 `basis_note`（观察/数据依据），说明不是坐标数据。它不需要 `n_events/n_matches/minutes`；若写了也不得被解释成真实坐标样本量。

## 4. 密度估计与网格

`kde.enabled=true`（仅坐标模式）：

- 使用**各向同性高斯核**：对最终坐标（已向左→右进攻方向转换）按 `weight` 加权求和；带宽 `bandwidth` 单位为米（`>0`，示例默认 6 m 只是演示值，不是最佳实践）。
- 输出网格 `Gx × Gy`（`grid_x` 20–240，`grid_y` 12–160）；网格中心覆盖 `[0,105] × [0,68]`。按固定种子/确定性网格评估，不做随机抽样。
- 密度值 `Σ_j weight_j × exp(-((x-x_j)^2+(y-y_j)^2)/(2h^2))`；仅用于相对展示，再除以图中网格最大值归一化到 `[0,1]`，不解释为真实概率密度或单位面积概率。边界不做额外反射校正，应在限定条件注明。
- `kde.enabled=false`：使用同样网格的加权二维直方图并归一化到 `[0,1]`；不称作 KDE。
- 不要把不同分钟数/控球环境的原始点数直接跨图比较；若需要率，先在 `sample`/`event_filter` 对齐暴露，并说明。

概念模式必须 `kde.enabled=false`，脚本绝不从 `zones` 生成伪 KDE。

## 5. 色标、透明度与图例

- `color.map`：matplotlib colormap 名（如 `magma`、`viridis`、`Greens`）；须考虑色觉可及性与打印可读性，不单靠红绿。
- `color.scale`：`linear` 或 `quantile`。线性：`vmin` 到 `vmax`；`vmax=null` 时取未缩放峰值（线性）或 95% 分位（分位）。`vmin` 必须 `< vmax`（若给出）。
- `color.vmin` 数值（默认 0，不能为负）；`color.vmax` 数值或 null；`color.invert` 为 true 时反转 colormap。
- 图例标题明确写成“相对密度（峰值归一化）”，不得标“% 概率”。概念图图例为“概念等级（非真实数据）”，alpha 随作者给定 `level`（1–5）变化，不计算密度。
- 球场线为参考几何，仅辅助定位；图上须显示标题、样本说明、来源/证据等级与限制摘要。水印覆盖在球场上方且不能太小或被裁掉。

## 6. 证据等级与限定条件

建议在 `limitations` 中明确：

1. 事件/触球被如何定义，是否含定位球、点球、角球、解围等；少触球不等于无价值。
2. 样本量（点、场、分钟）与覆盖是否完整；小样本/单场/零散替补降为 C/D。
3. 坐标来源与转换、方向、精度、追踪频率；仅部分场次覆盖时的选择偏差。
4. 对手强弱、球队控球、比分状态、主客场、位置/角色、时期；未调整时不能归因个人能力。
5. KDE 带宽/网格/边界处理的人为选择与尺度依赖性；密度图只是描述，不证明防守质量、体系许可或因果。
6. 概念图/合成图不得转用于真实球员判断。

## 7. 规格字段速查

| 字段 | 必需 | 说明 |
|---|---|---|
| `schema_version` / `figure_id` / `figure_type` / `title` | 是 | 版本 `3.0.0`；唯一 ID；`heatmap`；标题 |
| `subtitle` | 否 | 副标题/补充语境 |
| `provenance` | 是 | `type`, `data_sources[]`, `evidence_grade`, `description` |
| `pitch` | 是 | 固定 105×68 m、左下原点、进攻方向 |
| `sample` | 是 | 坐标模式：`n_events`, `n_matches`, `minutes`, `period`, `competition`, `team_context`；概念模式：`period`, `basis_note` |
| `data` | 是 | `mode=coordinates` + `points[{x,y,weight?}]`，或 `mode=conceptual` + `zones[{id,label,x0,x1,y0,y1,level,note?}]` |
| `kde` | 是 | `enabled`, `bandwidth`, `grid_x`, `grid_y`；概念模式 `enabled=false` |
| `color` | 是 | `map`, `scale`, `vmin`, `vmax`, `invert` |
| `limitations` | 是 | 至少一条具体限制 |
| `watermark` | 否 | 依据 `provenance.type` 自动追加；规则水印始终强制存在 |

坐标点示例与字段值见 [heatmap-example.json](examples/heatmap-example.json)；无坐标示例见 [heatmap-conceptual-example.json](examples/heatmap-conceptual-example.json)。

## 8. 运行与错误语义

```bash
python visualization/scripts/render_heatmap.py SPEC.json --check-only
python visualization/scripts/render_heatmap.py SPEC.json -o figure.png
python visualization/scripts/render_heatmap.py SPEC.json -o figure.svg
python visualization/scripts/render_heatmap.py CONCEPT.json --allow-conceptual -o concept.png
```

- `--check-only`：只做规则校验；仍会拒绝无坐标却声称坐标模式、合成冒充 observed、概念模式未加 `--allow-conceptual` 等。
- 输出格式由 `-o` 扩展名 `.png`/`.svg` 决定；无 `-o` 默认从 `figure_id` 生成 PNG（当前目录或指定 `--output-dir`）。缺少 matplotlib/numpy 时以退出码 3 报告依赖错误，不写伪图。
- 参数/规格/无坐标错误退出码 2；I/O 或渲染失败非零并输出可诊断错误。脚本不向网络发送数据。
- 真实 observed 图中绝不出现“合成/概念/非真实”水印；synthetic_demo 与 conceptual 一定出现相应水印，即使 JSON 未填 `watermark`。

