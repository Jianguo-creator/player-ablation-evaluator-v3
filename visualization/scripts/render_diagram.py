#!/usr/bin/env python3
"""Validate and export renderable Mermaid / Graphviz DOT diagram source.

This script does NOT render PNG/SVG and does not phone home. It accepts:
  * a .mmd / .mermaid file (Mermaid source),
  * a .md / .txt file containing a fenced ```mermaid block,
  * a .dot / .gv file (Graphviz DOT source),
  * a .json diagram spec following visualization.schema.json.

Output is renderable source only, written with -o or to stdout. Validation is a
lightweight static pre-check (header, delimiter balance, non-empty body), not a
replacement for a full Mermaid or Graphviz parser. Use --check-only in CI.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "3.1.2"
FIGURE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_SOURCE_CHARS = 200_000

DIAGRAM_TYPES = {
    "ablation_decision_tree",
    "role_distribution",
    "coexistence_sequence",
    "transition_feasibility",
    "environment_diagnosis",
}


class DiagramSpecError(ValueError):
    """The JSON spec or diagram source fails pre-checks."""


def _is_text(value: Any, *, max_len: int = 20000) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= max_len


def _validate_provenance(value: Any) -> None:
    if not isinstance(value, dict):
        raise DiagramSpecError("provenance 必须是 JSON 对象")
    required = {"type", "data_sources", "evidence_grade", "description"}
    if set(value) != required:
        raise DiagramSpecError("provenance 字段必须恰为 type/data_sources/evidence_grade/description")
    if value["type"] not in {"observed", "synthetic_demo", "conceptual"}:
        raise DiagramSpecError("provenance.type 必须是 observed / synthetic_demo / conceptual")
    sources = value["data_sources"]
    if not isinstance(sources, list) or not (1 <= len(sources) <= 32):
        raise DiagramSpecError("provenance.data_sources 必须是 1–32 项的数组")
    if any(not _is_text(item) for item in sources):
        raise DiagramSpecError("provenance.data_sources 每项必须是非空字符串（≤20000 字符）")
    if len(set(sources)) != len(sources):
        raise DiagramSpecError("provenance.data_sources 不允许重复项")
    if value["evidence_grade"] not in {"A", "B", "C", "D"}:
        raise DiagramSpecError("provenance.evidence_grade 必须是 A/B/C/D")
    if not _is_text(value["description"]):
        raise DiagramSpecError("provenance.description 必须是非空字符串（≤20000 字符）")


def _validate_limitations(value: Any) -> None:
    if not isinstance(value, list) or not (1 <= len(value) <= 64):
        raise DiagramSpecError("limitations 必须是 1–64 项的非空数组")
    if any(not _is_text(item) for item in value):
        raise DiagramSpecError("limitations 每项必须是非空字符串（≤20000 字符）")
    if len(set(value)) != len(value):
        raise DiagramSpecError("limitations 不允许重复项")


def validate_spec(spec: Any) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise DiagramSpecError("JSON 规格根必须是对象")
    required = {
        "schema_version",
        "figure_id",
        "figure_type",
        "diagram_type",
        "title",
        "source_format",
        "source",
        "provenance",
        "limitations",
    }
    allowed = required | {"subtitle"}
    missing = sorted(required - set(spec))
    extra = sorted(set(spec) - allowed)
    if missing:
        raise DiagramSpecError(f"diagram 规格缺少字段：{', '.join(missing)}")
    if extra:
        raise DiagramSpecError(f"diagram 规格含未允许字段：{', '.join(extra)}")
    if spec["schema_version"] != SCHEMA_VERSION:
        raise DiagramSpecError(f"schema_version 必须为 {SCHEMA_VERSION}")
    if not isinstance(spec["figure_id"], str) or not FIGURE_ID_RE.fullmatch(spec["figure_id"]):
        raise DiagramSpecError("figure_id 须匹配 ^[A-Za-z0-9][A-Za-z0-9._-]*$")
    if spec["figure_type"] != "diagram":
        raise DiagramSpecError("figure_type 必须为 diagram（热图请使用 render_heatmap.py）")
    if spec["diagram_type"] not in DIAGRAM_TYPES:
        raise DiagramSpecError(f"diagram_type 必须是：{', '.join(sorted(DIAGRAM_TYPES))}")
    if not _is_text(spec["title"], max_len=240):
        raise DiagramSpecError("title 必须是非空字符串（≤240 字符）")
    if "subtitle" in spec and not _is_text(spec["subtitle"], max_len=240):
        raise DiagramSpecError("subtitle 若提供，必须是非空字符串（≤240 字符）")
    if spec["source_format"] not in {"mermaid", "dot"}:
        raise DiagramSpecError("source_format 必须是 mermaid 或 dot")
    if not isinstance(spec["source"], str) or not spec["source"].strip():
        raise DiagramSpecError("source 必须是非空字符串")
    _validate_provenance(spec["provenance"])
    _validate_limitations(spec["limitations"])
    return spec


def _normalize_source(source: str) -> str:
    if not isinstance(source, str) or not source.strip():
        raise DiagramSpecError("图表源码必须是非空字符串")
    normalized = source.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if len(normalized) > MAX_SOURCE_CHARS:
        raise DiagramSpecError(f"图表源码超过 {MAX_SOURCE_CHARS} 字符上限")
    bad = [ch for ch in normalized if ord(ch) < 32 and ch not in "\n\t"]
    if bad:
        raise DiagramSpecError("图表源码包含不允许的控制字符")
    return normalized.strip("\n")


def _mermaid_meaningful_lines(source: str) -> list[str]:
    return [
        line.strip()
        for line in source.split("\n")
        if line.strip() and not line.lstrip().startswith("%%")
    ]


def _check_mermaid_balance(source: str) -> None:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    in_quote = False
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        if in_quote:
            if char == "\\" and index + 1 < length:
                index += 2
                continue
            if char == '"':
                in_quote = False
            index += 1
            continue
        if source.startswith("%%", index):
            newline = source.find("\n", index)
            if newline == -1:
                break
            index = newline + 1
            continue
        if char == '"':
            in_quote = True
        elif char in "([{":
            stack.append(char)
        elif char in ")]}":
            if not stack or stack[-1] != pairs[char]:
                raise DiagramSpecError(f"Mermaid 流程图括号不匹配：多余的 {char!r}")
            stack.pop()
        index += 1
    if in_quote:
        raise DiagramSpecError("Mermaid 源码存在未闭合的双引号")
    if stack:
        raise DiagramSpecError(f"Mermaid 流程图存在未闭合的 {stack[-1]!r}")


def validate_mermaid(source: str) -> str:
    normalized = _normalize_source(source)
    lines = _mermaid_meaningful_lines(normalized)
    if not lines:
        raise DiagramSpecError("Mermaid 源码为空（只有空行或注释）")
    header = lines[0]
    if re.match(r"^(?:flowchart|graph)\b", header):
        if not re.fullmatch(r"(?:flowchart|graph)(?:\s+(?:TB|TD|BT|RL|LR))?(?:\s*;.*)?", header):
            raise DiagramSpecError(
                "Mermaid 流程图首行应为 `flowchart TD` / `graph LR` 等（方向限 TB/TD/BT/RL/LR）"
            )
        if len(lines) < 2:
            raise DiagramSpecError("Mermaid 流程图只有头部、没有节点或连线")
        if re.search(r"<\s*script\b", normalized, re.IGNORECASE):
            raise DiagramSpecError("Mermaid 源码不得包含 <script> 标签")
        _check_mermaid_balance(normalized)
    elif header == "sequenceDiagram":
        if len(lines) < 2:
            raise DiagramSpecError("Mermaid 时序图只有头部、没有参与者或消息")
    elif re.fullmatch(
        r"(?:classDiagram(?:-v2)?|stateDiagram(?:-v2)?|erDiagram|gantt|pie|journey|"
        r"mindmap|timeline|gitGraph|quadrantChart|requirementDiagram|C4Context|C4Container|"
        r"C4Component|C4Dynamic|C4Deployment)(?:\s+.*)?",
        header,
    ):
        if len(lines) < 2:
            raise DiagramSpecError("Mermaid 图表只有类型声明、没有图形内容")
    else:
        raise DiagramSpecError(
            "未识别的 Mermaid 首行。支持 flowchart/graph、sequenceDiagram 及常见 Mermaid 图表类型"
        )
    return normalized


def _strip_dot_strings_and_comments(source: str) -> str:
    """Replace DOT strings/comments with spaces, preserving structure."""
    out: list[str] = []
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        if char == '"':
            index += 1
            while index < length:
                if source[index] == "\\":
                    index += 2
                    continue
                if source[index] == '"':
                    index += 1
                    break
                index += 1
            else:
                raise DiagramSpecError("DOT 源码存在未闭合的双引号")
            out.append('""')
            continue
        if source.startswith("//", index):
            newline = source.find("\n", index)
            if newline == -1:
                break
            out.append("\n")
            index = newline + 1
            continue
        if source.startswith("/*", index):
            closing = source.find("*/", index + 2)
            if closing == -1:
                raise DiagramSpecError("DOT 源码存在未闭合的 /* ... */ 注释")
            out.append(" ")
            index = closing + 2
            continue
        if char == "#" and (index == 0 or source[index - 1] == "\n"):
            newline = source.find("\n", index)
            if newline == -1:
                break
            out.append("\n")
            index = newline + 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def validate_dot(source: str) -> str:
    normalized = _normalize_source(source)
    structural = _strip_dot_strings_and_comments(normalized)
    header = re.match(
        r"^\s*(?:strict\s+)?(?:di)?graph(?:\s+(?:[A-Za-z_][A-Za-z0-9_]*|-?\d+(?:\.\d+)?|\"\"))?\s*\{",
        structural,
    )
    if not header:
        raise DiagramSpecError(
            "DOT 源码必须以 `digraph [ID] {` 或 `graph [ID] {`（可带 strict）开头"
        )
    depth = 0
    closing_index: int | None = None
    for index in range(header.end() - 1, len(structural)):
        char = structural[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                raise DiagramSpecError("DOT 源码出现多余的 }")
            if depth == 0:
                closing_index = index
                break
    if closing_index is None:
        raise DiagramSpecError("DOT 源码最外层大括号未闭合")
    trailing = structural[closing_index + 1 :].strip()
    if trailing not in {"", ";"}:
        raise DiagramSpecError("DOT 最外层 } 之后存在多余内容")
    body = structural[header.end() : closing_index]
    if not re.sub(r"[\s;]+", "", body):
        raise DiagramSpecError("DOT 图只有空壳，没有节点、连线或属性")
    return normalized


def validate_source(source: str, source_format: str) -> str:
    if source_format == "mermaid":
        return validate_mermaid(source)
    if source_format == "dot":
        return validate_dot(source)
    raise DiagramSpecError(f"不支持的 source_format：{source_format!r}")


def extract_mermaid_fence(markdown: str) -> str:
    """Extract the first fenced ```mermaid / ~~~mermaid block from Markdown."""
    if not isinstance(markdown, str):
        raise DiagramSpecError("Markdown 内容必须是文本")
    text = markdown.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    marker: str | None = None
    language = ""
    collected: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if marker is None:
            opening = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
            if not opening:
                continue
            marker = opening.group(1)
            info = opening.group(2).strip()
            language = info.split()[0].lower() if info else ""
            collected = []
            continue
        if stripped and set(stripped) == {marker[0]} and len(stripped) >= len(marker):
            if language == "mermaid":
                if not any(item.strip() for item in collected):
                    raise DiagramSpecError("Markdown 中的 mermaid 围栏为空")
                return "\n".join(collected)
            marker = None
            language = ""
            collected = []
            continue
        if language == "mermaid":
            collected.append(line)
    if marker is not None and language == "mermaid":
        raise DiagramSpecError("Markdown 中的 mermaid 围栏未闭合")
    raise DiagramSpecError("未找到 ```mermaid 或 ~~~mermaid 围栏代码块")


def _load_json_spec(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise DiagramSpecError(f"无法读取 JSON 文件 {path}：{exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DiagramSpecError(
            f"JSON 解析失败：{path} 第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}"
        ) from exc
    return validate_spec(data)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise DiagramSpecError(f"无法读取源码文件 {path}：{exc}") from exc
    except UnicodeDecodeError as exc:
        raise DiagramSpecError(f"源码文件不是有效的 UTF-8 文本：{path}") from exc


def _output_format_for(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in {".mmd", ".mermaid"}:
        return "mermaid"
    if suffix in {".dot", ".gv"}:
        return "dot"
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="读取 Mermaid/DOT 源码或 diagram JSON 规格，预检后输出可渲染源码。"
    )
    parser.add_argument("input", type=Path, help=".mmd / .mermaid / .dot / .gv / .json 或含 mermaid 围栏的 .md / .txt")
    parser.add_argument("-o", "--output", type=Path, help="输出源码路径（扩展名须与格式一致）；省略则写 stdout")
    parser.add_argument("--check-only", action="store_true", help="只做静态预检，不写出源码")
    return parser


def _emit_source(text: str) -> None:
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        # Pipes on legacy codepages: still emit clean UTF-8 bytes.
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is None:
            raise
        buffer.write(text.encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        suffix = args.input.suffix.lower()
        title = args.input.name
        diagram_type = "(plain source)"
        figure_id = args.input.stem
        if suffix == ".json":
            spec = _load_json_spec(args.input)
            source_format = spec["source_format"]
            source = validate_source(spec["source"], source_format)
            title = spec["title"]
            diagram_type = spec["diagram_type"]
            figure_id = spec["figure_id"]
        elif suffix in {".mmd", ".mermaid"}:
            source_format = "mermaid"
            source = validate_mermaid(_read_text(args.input))
        elif suffix in {".dot", ".gv"}:
            source_format = "dot"
            source = validate_dot(_read_text(args.input))
        elif suffix in {".md", ".txt"}:
            source_format = "mermaid"
            source = validate_mermaid(extract_mermaid_fence(_read_text(args.input)))
        else:
            raise DiagramSpecError(
                "不支持的输入扩展名；请提供 .mmd/.mermaid、.dot/.gv、含 mermaid 围栏的 .md/.txt 或 diagram .json 规格"
            )
        if args.check_only:
            print(
                f"预检通过：{title}（format={source_format}, diagram_type={diagram_type}, "
                f"figure_id={figure_id}；静态检查，不替代完整渲染器）"
            )
            return 0
        output_text = source.rstrip() + "\n"
        if args.output is None:
            _emit_source(output_text)
            return 0
        output_format = _output_format_for(args.output)
        if output_format is None:
            raise DiagramSpecError("输出路径扩展名必须是 .mmd/.mermaid（Mermaid）或 .dot/.gv（DOT）")
        if output_format != source_format:
            raise DiagramSpecError(
                f"输出格式 {output_format} 与源码格式 {source_format} 不一致，拒绝生成误导性文件"
            )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(output_text)
        print(f"已输出可渲染源码：{args.output}（format={source_format}, diagram_type={diagram_type}）")
        return 0
    except DiagramSpecError as exc:
        print(f"源码/规格错误：{exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"文件读写失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
