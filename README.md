# player-ablation-evaluator-v3

**足球球员消融评估 Skill v3.0.0**：一套面向足球分析智能体与分析师的可复用协议，用“角色特定属性域 → 消融矩阵 → 语境调整 → 概率化定位 → 加权评价 → 限定条件”的流程，评价球员的功能类型、不可替代属性、位置转型、双人共存、现役类比和体系依赖。

> 本项目是**分析协议与可视化工具**，不附带任何真实球员数据，也不声称完成了对具体球员的实证评估。没有数据时，Skill 的职责是说明证据缺口，而不是编造结论。仓库内的热图 JSON 是明确标注的合成演示数据。

## 项目简介

传统球员评价常从“位置标签 + 总分”出发，容易把体系许可、体系保护、战术使用、缺失数据和能力本身混为一谈。本 Skill 要求：

- **先消融，再分类**：位置名只作待检验假设；逐维或分组移除角色属性，观察任务损失的增量变化。
- **分别判断七类对象**：核心地基、附加模块、可消融维度、负向信号、环境消融、体系许可、体系保护。
- **概率化与混合角色**：输出候选角色分布、证据门槛和限定条件，而非强行贴单一标签。
- **证据可追溯**：数据字典区分定义口径、来源、归一化、缺失策略与 A/B/C/D 证据等级。
- **图表诚实**：只有坐标数据才生成真实热图；概念图或合成演示图带显著水印，逻辑图输出可渲染源码。

## 安装方式

本 Skill 是一个“复制即安装”的文件夹：将整个 `player-ablation-evaluator-v3/` 复制到你的智能体所使用的 `skills/` 根目录下，保持 `SKILL.md` 位于该文件夹顶层即可。不同智能体的技能根目录不同（可能是工作区下的 `skills/`，或用户主目录下智能体专用的 `skills/`），请以你所使用智能体的文档为准。

### macOS / Linux

```bash
# 先进入克隆后的项目上级目录；目标 skills 路径请换成本机智能体的真实路径
cp -R player-ablation-evaluator-v3 /path/to/your-agent/skills/
```

### Windows PowerShell

```powershell
# 先进入克隆后的项目上级目录；目标 skills 路径请换成本机智能体的真实路径
Copy-Item -Recurse -LiteralPath '.\player-ablation-evaluator-v3' -Destination 'C:\path\to\your-agent\skills\'
```

安装后在智能体技能列表中确认名称为 `player-ablation-evaluator`、版本为 `3.0.0`。若你的智能体要求把技能放在固定目录，优先遵循其文档，不要复制到系统目录。

## 触发语示例

- “评价一下这名右边锋在 2025–26 赛季的功能类型和不可替代属性，数据在附件里。”
- “用球员消融方法比较这两名中场：谁的组织更依赖体系保护？”
- “判断他能不能从边锋改打翼卫，需要哪些证据、风险在哪里？”
- “分析这两名球员能否在 4-2-3-1 里共存，别只给单人评分。”
- “在现役球员里找与他角色适配相似的类比，并说明哪里不像。”
- “解释他换帅后数据下滑：是能力消失、环境消融，还是角色被收缩？”

Frontmatter 中声明的触发词为：`评价球员属性`、`球员消融`、`判断改位置`、`分析球员共存`、`寻找类似球员`。

## 目录说明

```text
player-ablation-evaluator-v3/
├── SKILL.md                              # 智能体主入口：frontmatter、原则、流程、公式、质量门
├── README.md                             # 安装、使用与验证说明
├── LICENSE                               # MIT
├── .gitignore                            # 忽略密钥、环境、缓存、依赖和生成图
├── data-dictionary.md                    # 指标定义、口径、来源、归一化、缺失、证据等级
├── changelog.md                          # 版本记录
├── templates/
│   ├── evaluation-template.md            # 主评价报告模板
│   ├── transition-template.md            # 位置转型模板
│   ├── coexistence-template.md           # 双人共存模板
│   ├── analogy-template.md               # 现役类比模板
│   ├── environment-diagnosis-template.md # 环境消融诊断模板
│   ├── heatmap-request-template.md       # 热图数据请求模板
│   └── diagram-request-template.md       # 逻辑图请求模板
├── checklists/
│   └── quality-checklist.md              # 交付前质量检查
├── validation/
│   └── validation-protocol.md            # 回测、回归、证伪与失败模式
├── visualization/
│   ├── visualization-spec.md             # 可视化总契约与降级策略
│   ├── heatmap-spec.md                   # 热图数据、坐标、KDE、色标与证据规范
│   ├── diagram-spec.md                   # 五类逻辑图规范
│   ├── schemas/
│   │   └── visualization.schema.json     # JSON Schema 2020-12 图表规格
│   ├── scripts/
│   │   ├── render_heatmap.py             # 有坐标热图 / 带水印概念热区
│   │   └── render_diagram.py             # Mermaid/DOT/JSON → 可渲染源码
│   └── examples/
│       ├── heatmap-example.json          # 合成坐标演示数据（非真实球员）
│       ├── heatmap-conceptual-example.json # 无坐标的概念热区（非真实数据）
│       └── diagram-example.mmd           # 消融决策树 Mermaid 源码
└── examples/
    └── README.md                         # 输入样例与使用示意（均非真实数据）
```

## 可视化说明

### 依赖

- Python **3.10+**（本仓库在 Windows / Python 3.13 上验证）。
- `render_heatmap.py`：`matplotlib` 与 `numpy`（绘图需要；仅解析/校验规格不强制导入）。
- `render_diagram.py`：仅标准库；输出 Mermaid/DOT 源码。若要渲染为图片，请另装 Mermaid CLI 或 Graphviz，脚本本身不负责栅格化。

```bash
python -m pip install "matplotlib>=3.7" "numpy>=1.24"
```

### 热图

```bash
# 规则校验：不生成图；示例为合成演示数据
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json --check-only

# 用合成坐标演示数据生成带水印 PNG；父目录会自动创建
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json -o visualization/examples/heatmap-example.png

# 真实坐标数据：provenance.type 必须是 observed，图中不加水印“合成/概念”
python visualization/scripts/render_heatmap.py my-real-heatmap.json -o out/my-heatmap.svg

# 无坐标概念热区：默认报错；显式允许后才生成带“非真实数据”水印的概念图
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-conceptual-example.json --allow-conceptual -o out/conceptual.png
```

- **有坐标**：`figure_type=heatmap`、`data.mode=coordinates`、点集非空，使用 matplotlib 绘制球场与基于 numpy 的高斯 KDE 热图（或 `kde.enabled=false` 时的二维直方图）。
- **无坐标**：`data.mode=conceptual` 且必须显式 `--allow-conceptual`；仅渲染作者给定的分区等级，不计算 KDE、不伪装成真实坐标。未提供概念分区或未加该参数时以退出码 2 明确失败。
- **合成数据**：`provenance.type=synthetic_demo` 必须在 JSON 与输出图上显示“合成演示数据｜非真实数据”水印。
- **真实数据**：`provenance.type=observed`；图仍受样本量、赛事、时段与证据等级限定，格式合规不等于统计充分。

### 逻辑图

```bash
# 校验并输出 Mermaid 源码到 stdout
python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd

# 写出可渲染源码；JSON 包装规格同样支持
python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd -o out/decision-tree.mmd

# 若另行安装了 Mermaid CLI，可继续渲染（可选，不随本项目安装）
mmdc -i out/decision-tree.mmd -o out/decision-tree.svg
```

支持 `.mmd`、`.mermaid`、`.md`/`.txt`（取出第一个 `mermaid` 围栏）、`.dot`、`.gv` 以及含 `source_format` + `source` 的 JSON 包装。脚本只做静态预检并输出 Mermaid/DOT 源码，不替代完整解析器，也不负责栅格化；没有渲染环境时直接保留可审阅的源码，或按 `SKILL.md` 另交 JSON/ASCII 降级，不伪造位图。

## 验证方式

### 仓库内可重复执行的静态检查

在项目根目录运行：

```bash
python -m compileall -q visualization/scripts
python -c "import json, pathlib; json.loads(pathlib.Path('visualization/schemas/visualization.schema.json').read_text(encoding='utf-8')); print('schema JSON OK')"
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json --check-only
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-conceptual-example.json --check-only --allow-conceptual
python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd -o out/decision-tree.mmd
```

可选严格校验：

```bash
python -m pip install pyyaml jsonschema
python -c "import yaml, pathlib; d=yaml.safe_load(pathlib.Path('SKILL.md').read_text(encoding='utf-8').split('---',2)[1]); print(d['name'], d['version'])"
python -c "import json, jsonschema, pathlib; s=json.loads(pathlib.Path('visualization/schemas/visualization.schema.json').read_text(encoding='utf-8')); v=jsonschema.Draft202012Validator(s); [v.validate(json.loads(p.read_text(encoding='utf-8'))) or print('valid', p.name) for p in pathlib.Path('visualization/examples').glob('*.json')]"
```

可选的真实渲染验证：安装 `matplotlib`/`numpy` 后把合成示例渲染为 PNG/SVG，并目视确认水印；安装 Node.js 后可用 `npx --yes @mermaid-js/mermaid-cli -i visualization/examples/diagram-example.mmd -o diagram-example.svg` 验证 Mermaid 源码。两者都是可选的额外依赖，不属于最小安装。

### 评估质量验证

本 Skill 的结论必须经过 [validation/validation-protocol.md](validation/validation-protocol.md) 规定的：历史赛季前视回测、已知案例回归、结论可证伪性与失败模式审计。仓库不预置真实回测结果；任何“已验证某球员/某模型”的说法都需要用户提供数据并留存实验记录。

## 许可协议

本项目采用 [MIT License](LICENSE)。你可以使用、复制、修改、合并、发布、分发、再许可和/或销售本软件副本，但须保留版权与许可声明；软件按“原样”提供，不附带任何明示或暗示担保。

## 版本与限制

- 版本：`3.0.0`，变更见 [changelog.md](changelog.md)。
- 这是分析与决策支持协议，不是经过临床/博彩/转会市场验证的预测器；不构成对真实球员的确定判断。
- 示例、图表与指标口径只用于展示数据结构；使用真实数据前请核对供应商标识、许可、隐私与坐标转换。
