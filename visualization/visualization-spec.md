# 可视化总规范

版本：3.0.0。本规范约束“证据如何进入图表”。图表不能补造数据，不能用精确外观掩盖不确定性。机器可校验的规格见 [visualization.schema.json](schemas/visualization.schema.json)。

## 1. 证据与来源类型

`provenance.type` 只能取以下三种：

| 类型 | 含义 | 允许的图 | 强制标注 |
|---|---|---|---|
| `observed` | 可追溯的真实观测/授权数据 | 有坐标热图；基于真实结果的逻辑图 | 来源、版本、样本、证据等级、限定条件 |
| `synthetic_demo` | 为测试或教学人工生成，不是真实球员证据 | 有坐标演示图；演示逻辑图 | 显著水印“合成演示数据｜非真实数据”；不得用于真实球员结论 |
| `conceptual` | 无坐标观察/分区判断/逻辑结构示意 | 概念热区（需显式允许）、逻辑图 | 概念热图水印“非真实数据｜概念热区，非真实坐标数据”；逻辑图标注“示意/非量化” |

`evidence_grade` 为 `A/B/C/D`，定义见 [data-dictionary.md](../data-dictionary.md)。`data_sources` 至少一项，写出来源名称/版本/访问日期或“分析协议”；`description` 说明数据如何得到。`limitations` 至少一条且不得为空泛的“仅供参考”，要写出具体边界。

## 2. 选择图的诚实决策树

```text
要表达什么？
├─ 空间位置/事件密度
│  ├─ 有可追溯原始坐标并能转换到统一球场？ → observed 坐标热图
│  ├─ 仅合成演示/测试？ → synthetic_demo 坐标图 + 显著水印
│  └─ 无坐标，仅有分区高低判断？ → conceptual 概念热区 + 显式允许 + 显著水印
├─ 推理步骤/决策路径 → Mermaid flowchart / DOT digraph
├─ 角色概率/混合定位 → Mermaid pie（仅已声明权重）或 flowchart
├─ 两人/模块的时序交互 → Mermaid sequenceDiagram 或 DOT 有向图
└─ 没有渲染环境？ → 优先交付 Mermaid/DOT/JSON 源码；必要时 ASCII 降级并标“示意”
```

**格式通过不等于结论有效。** Schema 检查只验证结构，不替代人工核对来源、样本、口径、语境与统计稳健性。

## 3. 通用 JSON 包装

所有 JSON 图表规格顶层含：

`schema_version`（`"3.0.0"`）、`figure_id`（字母/数字开头的稳定标识）、`figure_type`（`heatmap` 或 `diagram`）、`title`、`provenance`、`limitations`。热图还必须有 `pitch`、`sample`、`data`、`kde`、`color`；逻辑图还必须有 `diagram_type`、`source_format`、`source`。

## 4. 视觉编码原则

1. **一图一问**：每张图有明确问题与图题；不要把不可比角色/来源硬拼成一图。
2. **数据墨水比**：优先直接标注关键限制、样本量与证据等级；避免装饰。热图色标必须标单位/含义（如“相对触球密度（峰值归一化）”），不能只给红蓝。
3. **可访问性**：不单靠红绿区分正负；辅以文字/线型/图例；正文保留关键数字而非只放图。
4. **不造假精确性**：概率未必校准时明确标注；没有数值依据的流程节点不显示虚构百分比。逻辑图节点大小/颜色不得偷偷编码未声明的统计量。
5. **一致性**：图中标题、角色、样本、数值、限定条件与正文一致；更新数据时同时更新图规格与正文。
6. **隐私与许可**：不嵌入个人敏感信息、凭据、未授权数据；输出图之前确认数据许可。

## 5. 无渲染环境的降级

| 优先级 | 产物 | 说明 |
|---|---|---|
| 1 | 已校验的 `.mmd` / `.dot` 源码 | GitHub 可直接预览 Mermaid；DOT 可用任意本地 Graphviz 渲染 |
| 2 | JSON 包装规格 | 保留全部图型、来源、限制；可被脚本再次读出 |
| 3 | ASCII 流程/表 | 只表达关系与方向，标注“ASCII 示意，非定量”；不得假装像素热图 |

热图无 matplotlib/numpy 或无法输出图片时，保留已校验 JSON、报告未渲染原因，不生成空白或伪造 PNG。无坐标时按 [heatmap-spec.md](heatmap-spec.md) 拒绝或生成带水印概念图。

## 6. 规格文件与脚本的职责边界

- Schema 文件：[schemas/visualization.schema.json](schemas/visualization.schema.json)，Draft 2020-12。脚本自带与契约一致的关键规则检查，运行不强制依赖 `jsonschema` 包；发布验证时建议用 `jsonschema` 严格校验。
- `render_heatmap.py`：几何/数据/水印/输出图；不负责获取数据、不负责证明统计充分。
- `render_diagram.py`：读取 Mermaid/DOT/JSON，清理围栏、做基本结构与语法门检查，输出可渲染源码；不假装把图渲染成 PNG，也不替代 Mermaid/Graphviz 的完整解析器。
- 任何“渲染成功”只意味着文件按规则写出；是否可发布仍须通过 [质量检查表](../checklists/quality-checklist.md)。

## 7. 最小验收

- 热图：JSON 通过 schema 与脚本规则；有坐标示例生成 PNG/SVG 并含水印；概念图无 `--allow-conceptual` 时以非零码失败；有参数时输出带水印；真实坐标不出现“合成/概念”水印。
- 逻辑图：示例 Mermaid 源码通过脚本并能被 Mermaid 解析；JSON 包装输出合法源码；DOT 输入可输出可被 Graphviz 接受的源码（若本机无渲染器，保留源码与解析/校验记录）。

