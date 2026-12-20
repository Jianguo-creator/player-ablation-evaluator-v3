# 示例说明

本目录只放**输入示例**与使用说明，不包含真实球员数据。可视化示例位于 `visualization/examples/`。

## 最小分析请求（非真实数据）

```json
{
  "player": "【球员姓名或稳定 ID】",
  "period": "【赛季或起止日期】",
  "data_sources": [
    {
      "name": "【供应商/文件】",
      "version": "【数据版本或访问日期】",
      "coverage": "【赛事、场次、分钟】",
      "metrics_file": "【用户提供的数据路径，不含凭据】"
    }
  ],
  "team_context": {
    "team": "【球队】",
    "coach": "【教练或未知】",
    "formations": ["【有球阵型】", "【无球阵型】"],
    "usage_notes": "【战术使用的来源与不确定性】"
  },
  "candidate_roles": [
    "【功能角色 1，例如右路持球推进者】",
    "【功能角色 2，例如内收组织者】"
  ]
}
```

以上只是字段骨架：`data_sources` 必须最终包含真实可读取的数据或明确的文件，否则智能体只能输出数据请求，不能给出真实球员评价。

## 可视化示例

| 文件 | 性质 | 用途 |
|---|---|---|
| `visualization/examples/heatmap-example.json` | `synthetic_demo`，合成坐标，非真实球员数据 | 演示有坐标路径、KDE、球场和强制水印 |
| `visualization/examples/heatmap-conceptual-example.json` | `conceptual`，无坐标，作者给定分区等级 | 演示无坐标时需显式 `--allow-conceptual` 的概念图与“非真实数据”水印 |
| `visualization/examples/diagram-example.mmd` | 逻辑示意图，非统计结果 | 演示 Mermaid 消融决策树、证据不足出口与等待复核分支 |

### 快速运行

```bash
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json --check-only
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-example.json -o visualization/examples/heatmap-example.png
python visualization/scripts/render_heatmap.py visualization/examples/heatmap-conceptual-example.json --allow-conceptual -o visualization/examples/heatmap-conceptual-example.png
python visualization/scripts/render_diagram.py visualization/examples/diagram-example.mmd
```

第二条与第三条命令需要已安装 `matplotlib` 和 `numpy`。生成图片默认被 `.gitignore` 忽略；除非你确实想将其作为带水印示例发布，否则不要强行提交。

## 接入真实数据的顺序

1. 按 `data-dictionary.md` 登记来源、口径、缺失与证据等级。
2. 按 `templates/heatmap-request-template.md` 确认坐标，再生成/填写热图 JSON。
3. 按 `validation/validation-protocol.md` 预注册回测与证伪标准，保留原始记录。
4. 使用 `SKILL.md` 主流程生成评估，并对 `checklists/quality-checklist.md` 逐项自查。

## v3.1 真实数据采集与联调摘要

- 四个真实采集入口位于 `sources/`，命令示例与各源实测边界见根目录 `README.md` 的“真实数据采集快速开始”。
- 2026-12-20 的真实联调脱敏摘要保存在 `validation/live-runs/2026-12-20/summary.json`；其中 `snapshots/` 原始响应不提交。摘要只证明当时取到了哪些字段与缺口，不是球员评估结论。
- 离线测试中的 HTTP 夹具与 `visualization/examples/` 中的合成/概念图表仍只用于契约与可视化演示，**不能进入真实球员报告充当证据**。
- 使用真实数据前先读 `evidence.status`、`coverage`、`limitations`；Wyscout 需授权，Sofascore 可能返回 403；未取到的指标写缺口，不补零、不伪造。
