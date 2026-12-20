# 逻辑图规范

版本：3.0.0。逻辑图用于把评估推理、概率定位、时序、转型路径与环境诊断画成可检验结构。优先 Mermaid 或 Graphviz DOT；无渲染器时交付源码/JSON/ASCII，不伪造位图。JSON 包装须符合 [visualization.schema.json](schemas/visualization.schema.json)。

## 1. 通用规则

- `figure_type="diagram"`；`diagram_type` 五选一；`source_format` 为 `mermaid` 或 `dot`；`source` 非空。
- 每个图有 `title`、`provenance`、`limitations`；证据不足的分支必须显式存在（如“补数/不确定/暂不建议”），不能用单向箭头暗示必然结论。
- 有真实数据支撑的图用 `provenance.type="observed"`；纯流程/示意用 `conceptual` 并标“示意，非定量”。合成演示用 `synthetic_demo`。
- 不用图的节点大小、隐藏颜色或布局精确度传达未声明数值；需要呈现概率时给出数值、权重依据与是否校准。
- Mermaid 标签含空格、标点、括号、斜杠等时尽量使用双引号；DOT 中标签使用 JSON 风格双引号并转义内部引号/换行。不要让未转义 `"`、`[`、`]` 破坏语法。
- 源码由脚本输出后，最终可读性仍需标准渲染器或人工检查；本脚本只做基本结构校验，不是完整 Mermaid/Graphviz 解析器。

## 2. 五类图及模板

### 2.1 消融决策树 `ablation_decision_tree`

要回答：从候选角色到核心地基/可消融/负向/证据不足的判断路径。完整可解析示例见 [diagram-example.mmd](examples/diagram-example.mmd)。

```mermaid
flowchart TD
    A["输入：球员、时期、数据源、候选角色"] --> B{"覆盖度与样本是否达标？"}
    B -- "否" --> C["停止：证据不足，列补数请求"]
    B -- "是" --> D["建立角色属性域 D_r 与任务损失 L"]
    D --> E["逐维/分组消融：估计 I_d^(r) 与区间"]
    E --> F{"方向、区间与跨折一致性？"}
    F -- "稳定为正" --> G["核心地基或附加模块候选"]
    F -- "近零/不稳定" --> H["可消融或不确定"]
    F -- "稳定为负" --> I["排查口径后列负向信号候选"]
    G --> J["概率定位、加权评价、限定条件"]
    H --> J
    I --> J
```

### 2.2 角色分布图 `role_distribution`

要回答：候选角色权重及混合程度。仅当 `q(r)` 已计算且来源可追溯时用饼图；若未校准，标题/注释必须写“启发式权重，未必校准”。若可行性门槛导致部分角色无法评估，用 `flowchart` 标“不参与归一化”，不要把缺失当 0% 能力。

```mermaid
pie showData
    title 角色定位权重 q（启发式，未必校准）
    "右路持球推进者" : 0.62
    "内收组织者" : 0.38
```

> 上述数值是演示占位，不能作为真实球员结论。DOT 可用横向条形 `rankdir=LR` 的节点（标签中写数值）表达同一结构。

### 2.3 共存时序图 `coexistence_sequence`

要回答：两人在控球、转移、无球启动、丢球后的先后关系与互补/冲突条件；有同场样本时应给出处，没有则标“理论示意”。Mermaid `sequenceDiagram`：

```mermaid
sequenceDiagram
    autonumber
    participant A as 球员A（组织）
    participant B as 球员B（终结）
    participant T as 体系与队友
    A->>T: 控球吸引防守
    T-->>B: 转移至弱侧空间（前提：许可与空间）
    B->>B: 无球启动并完成终结
    Note over A,B: 冲突条件：同占一个通道或球权不足
```

DOT 可用有向事件链并加条件边标签；节点命名 A/B/T 与说明一致。

### 2.4 转型可行性图 `transition_feasibility`

要回答：源角色哪些模块可迁移，目标角色哪些要求是阻塞，哪些需要验证。可用左右两个 subgraph 或分层有向图。

```mermaid
flowchart LR
    subgraph SRC["源角色 r1"]
        A["可迁移候选：接球前观察"]
        B["体系许可依赖：高位前插"]
    end
    subgraph TGT["目标角色 r2"]
        C["必需：防转换覆盖"]
        D["必需：低位对抗"]
    end
    A -->|"待目标样本验证"| C
    B -.->|"许可收缩则阻塞"| D
    C --> E{"小样本验证是否达标？"}
    D --> E
    E -->|"达到预注册标准"| F["条件性可行"]
    E -->|"未达到或有反例"| G["暂不建议 / 证据不足"]
```

> 图中“达标”必须对应正文预注册样本与指标；节点不是统计量。

### 2.5 环境消融诊断图 `environment_diagnosis`

要回答：产出变化出现后，如何区分能力消失、环境消融、体系许可收缩与体系保护消失；必须保留“不可区分/需补数”的出口。

```mermaid
flowchart TD
    E["环境变化：换帅/换队/角色/伤病"] --> O["观察：表现与使用方式变化"]
    O --> Q{"是否有同任务且可比的暴露样本？"}
    Q -->|"否"| L["不可区分：补数并降低证据等级"]
    Q -->|"是"| A{"能力指标本身持续下降吗？"}
    A -->|"是"| C["能力消失或伤病假设"]
    A -->|"否"| B{"同任务仍被许可且保护相当吗？"}
    B -->|"否，许可减少"| D1["体系许可收缩"]
    B -->|"否，保护减弱"| D2["体系保护消失"]
    B -->|"是"| F["环境消融或其他混杂"]
    C --> X["并列竞争解释、证据等级与证伪预测"]
    D1 --> X
    D2 --> X
    F --> X
```

## 3. DOT 模板

```dot
digraph ablation_decision_tree {
  graph [rankdir=TD, bgcolor="white", fontname="Microsoft YaHei", label="消融决策树（示意，非定量）", labelloc=t];
  node [shape=box, style="rounded", fontname="Microsoft YaHei"];
  edge [fontname="Microsoft YaHei"];
  A [label="输入与覆盖度检查"];
  B [label="逐维/分组消融"];
  C [label="证据不足：补数", shape=note];
  D [label="概率定位与限定条件"];
  A -> B [label="达标"];
  A -> C [label="未达标"];
  B -> D [label="报告 I_d、区间与稳定性"];
  C -> D [label="列明缺口"];
}
```

Graphviz 字体按平台可用字体替换，不要求特定中文字体已安装；源码合法性以 Graphviz `dot -Tsvg` 可解析为准。

## 4. JSON 包装与脚本

```json
{
  "schema_version": "3.0.0",
  "figure_id": "ablation-tree-demo",
  "figure_type": "diagram",
  "diagram_type": "ablation_decision_tree",
  "title": "消融决策树（示意）",
  "source_format": "mermaid",
  "source": "flowchart TD\n    A[\"输入\"] --> B[\"结论\"]",
  "provenance": {
    "type": "conceptual",
    "data_sources": ["player-ablation-evaluator v3.0.0"],
    "evidence_grade": "D",
    "description": "分析流程示意，不含实证数据"
  },
  "limitations": ["流程示意，不代表真实球员结论"]
}
```

命令：

```bash
python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd -o out/tree.mmd
python visualization/scripts/render_diagram.py my-spec.json -o out/tree.mmd
python visualization/scripts/render_diagram.py my-graph.dot -o out/graph.dot
```

- `.md`/`.txt` 含 ` ```mermaid ` 围栏时提取其中源码；纯 `.mmd`/`.mermaid` 直接处理；`.dot`/`.gv` 按 DOT 处理；`.json` 读取包装规格。
- 输入校验失败退出码 2，并输出具体原因；无 `-o` 时源码写 stdout（UTF-8）。
- 脚本不调用网络、不自动安装 Mermaid CLI/Graphviz。若未安装渲染器，按总规范的源码 → JSON → ASCII 示意降级，并明确标注“示意，非定量”。

## 5. 交付清单

- [ ] 图型与问题匹配；标题和正文结论相符。
- [ ] 证据等级、来源、样本/示意性质、限定条件清楚。
- [ ] 所有分支（尤其证据不足、反例、未达标）存在。
- [ ] 图内数字可追溯，概率标注是否校准；未用节点外观造假精确性。
- [ ] 源码通过脚本基本校验；有渲染器时实际解析/渲染检查通过；无渲染器时已说明只是源码交付。

