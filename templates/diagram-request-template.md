# 逻辑图请求模板

> 逻辑图用于把推理结构写清楚，不用装饰性图形代替证据。优先 Mermaid（GitHub 原生可预览）或 Graphviz DOT；没有渲染器时保留源码并给 ASCII 降级。

## 1. 选择图类型

| 需求 | `diagram_type` | 推荐图型 | 必须呈现 |
|---|---|---|---|
| 如何从覆盖度走到核心/可消融判断 | `ablation_decision_tree` | Mermaid `flowchart` 或 DOT `digraph` | 输入、门槛、消融、判定、证据不足分支 |
| 候选角色概率与混合角色 | `role_distribution` | Mermaid `pie` 或 `flowchart`（标明是否百分数） | 角色、`q(r)`、门槛/未校准说明 |
| 两人/模块交互的先后时序 | `coexistence_sequence` | Mermaid `sequenceDiagram` 或 DOT 有向图 | 参与者、消息顺序、条件/失败分支 |
| 源角色到目标角色是否可迁移 | `transition_feasibility` | Mermaid `flowchart` 或 DOT 分层图 | 源模块、目标要求、阻塞、验证节点 |
| 环境变化下四种解释的区分 | `environment_diagnosis` | Mermaid `flowchart` 或 DOT 有向图 | 环境条件、观察、竞争解释、证据/缺口 |

## 2. 内容清单

- 图题与一句话结论：【…】
- 证据等级与适用范围：【…】
- 节点/参与者的严格命名（不要在同一图中混用同义不同名）：【…】
- 边/消息方向与标签：【…】
- 条件分支与证据不足出口：【…】
- 图例/注释（尤其“非量化”“概念示意”“概率未必校准”）：【…】
- 禁止出现的暗示：【因果、真实概率精度、没有数据支持的数值】

## 3. JSON 包装规格骨架

```json
{
  "schema_version": "3.0.0",
  "figure_id": "ablation-decision-tree",
  "figure_type": "diagram",
  "diagram_type": "ablation_decision_tree",
  "title": "消融判定流程（示意）",
  "source_format": "mermaid",
  "source": "flowchart TD\n  A[\"输入\"] --> B[\"结论\"]",
  "provenance": {
    "type": "conceptual",
    "data_sources": ["分析协议 v3.0.0"],
    "evidence_grade": "D",
    "description": "流程示意，不含实证数据"
  },
  "limitations": ["流程图为推理结构示意，不是统计结果"]
}
```

## 4. 交付检查

- [ ] 能否通过 `python visualization/scripts/render_diagram.py <file> -o <out>` 输出源码？
- [ ] Mermaid 首行是受支持的图型，标签已加引号，未用未转义的特殊字符？
- [ ] DOT 以 `graph`/`digraph` 声明，括号和引号配对，节点/边标签已转义？
- [ ] 图中数字与正文一致且可追溯？没有用节点大小/颜色悄悄表示未说明的统计量？
- [ ] 若没有渲染环境，是否交付 Mermaid/DOT 源码、JSON 包装或 ASCII 降级，并标注“示意”？

