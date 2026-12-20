#!/usr/bin/env python3
"""Render an honest pitch heatmap (or a clearly watermarked conceptual map).

Contract highlights:
- Coordinates use a 105 m x 68 m pitch, origin bottom-left, y upwards.
- `attacking_direction=right_to_left` is flipped to a left-to-right view.
- Real/synthetic coordinate specs require a non-empty points array.
- Conceptual specs (no coordinates) require --allow-conceptual, never run KDE,
  and always carry a prominent "非真实数据" watermark.
- Synthetic coordinate specs always carry "合成演示数据｜非真实数据".

Only the Python standard library is needed for --check-only. Rendering lazily
imports numpy and matplotlib; no network access and no data are fetched.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_RUNTIME = 1
EXIT_SPEC = 2
EXIT_DEPENDENCY = 3

SCHEMA_VERSION = "3.0.0"
FIGURE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PITCH_LENGTH = 105.0
PITCH_WIDTH = 68.0

SYNTHETIC_WATERMARK = "合成演示数据｜非真实数据"
CONCEPTUAL_WATERMARK = "非真实数据｜概念热区，非真实坐标数据"


class SpecError(ValueError):
    """The JSON spec violates the visualisation contract."""


class DependencyError(RuntimeError):
    """A rendering dependency or required font is unavailable."""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _require_object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SpecError(f"{where} 必须是 JSON 对象")
    return value


def _require_keys(
    obj: dict[str, Any],
    *,
    required: set[str] | None = None,
    allowed: set[str] | None = None,
    where: str,
) -> None:
    if required:
        missing = sorted(required - set(obj))
        if missing:
            raise SpecError(f"{where} 缺少必需字段：{', '.join(missing)}")
    if allowed is not None:
        extra = sorted(set(obj) - allowed)
        if extra:
            raise SpecError(f"{where} 含未允许字段：{', '.join(extra)}")


def _require_text(value: Any, where: str, max_len: int = 20000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{where} 必须是非空字符串")
    if len(value) > max_len:
        raise SpecError(f"{where} 超过最大长度 {max_len}")
    return value


def _validate_provenance(value: Any) -> dict[str, Any]:
    prov = _require_object(value, "provenance")
    _require_keys(
        prov,
        required={"type", "data_sources", "evidence_grade", "description"},
        allowed={"type", "data_sources", "evidence_grade", "description"},
        where="provenance",
    )
    if prov["type"] not in {"observed", "synthetic_demo", "conceptual"}:
        raise SpecError("provenance.type 必须是 observed / synthetic_demo / conceptual")
    sources = prov["data_sources"]
    if not isinstance(sources, list) or not (1 <= len(sources) <= 32):
        raise SpecError("provenance.data_sources 必须是 1–32 项的数组")
    for index, item in enumerate(sources):
        _require_text(item, f"provenance.data_sources[{index}]")
    if len(set(sources)) != len(sources):
        raise SpecError("provenance.data_sources 不允许重复项")
    if prov["evidence_grade"] not in {"A", "B", "C", "D"}:
        raise SpecError("provenance.evidence_grade 必须是 A/B/C/D")
    _require_text(prov["description"], "provenance.description")
    return prov


def _validate_limitations(value: Any) -> None:
    if not isinstance(value, list) or not (1 <= len(value) <= 64):
        raise SpecError("limitations 必须是 1–64 项的非空数组")
    for index, item in enumerate(value):
        _require_text(item, f"limitations[{index}]")
    if len(set(value)) != len(value):
        raise SpecError("limitations 不允许重复项")


def _validate_pitch(value: Any) -> None:
    pitch = _require_object(value, "pitch")
    _require_keys(
        pitch,
        required={
            "length",
            "width",
            "unit",
            "coordinate_system",
            "origin",
            "attacking_direction",
        },
        allowed={
            "length",
            "width",
            "unit",
            "coordinate_system",
            "origin",
            "attacking_direction",
        },
        where="pitch",
    )
    expected = {
        "length": 105,
        "width": 68,
        "unit": "m",
        "coordinate_system": "pitch_105x68_m",
        "origin": "bottom_left",
    }
    for key, expected_value in expected.items():
        if pitch[key] != expected_value:
            raise SpecError(f"pitch.{key} 必须为 {expected_value!r}")
    if pitch["attacking_direction"] not in {"left_to_right", "right_to_left"}:
        raise SpecError("pitch.attacking_direction 必须是 left_to_right 或 right_to_left")


def _validate_sample(value: Any) -> dict[str, Any]:
    sample = _require_object(value, "sample")
    allowed = {
        "n_events",
        "n_matches",
        "minutes",
        "period",
        "competition",
        "team_context",
        "event_filter",
        "basis_note",
    }
    _require_keys(sample, allowed=allowed, where="sample")
    for key in ("period", "competition", "team_context", "basis_note"):
        if key in sample:
            _require_text(sample[key], f"sample.{key}", 240)
    if "event_filter" in sample:
        _require_text(sample["event_filter"], "sample.event_filter")
    if "n_events" in sample and (not _is_int(sample["n_events"]) or sample["n_events"] < 1):
        raise SpecError("sample.n_events 必须是 ≥ 1 的整数")
    if "n_matches" in sample and (not _is_int(sample["n_matches"]) or sample["n_matches"] < 1):
        raise SpecError("sample.n_matches 必须是 ≥ 1 的整数")
    if "minutes" in sample and (not _is_number(sample["minutes"]) or sample["minutes"] <= 0):
        raise SpecError("sample.minutes 必须是 > 0 的有限数值")
    return sample


def _validate_kde(value: Any) -> dict[str, Any]:
    kde = _require_object(value, "kde")
    _require_keys(
        kde,
        required={"enabled", "bandwidth", "grid_x", "grid_y"},
        allowed={"enabled", "bandwidth", "grid_x", "grid_y"},
        where="kde",
    )
    if not isinstance(kde["enabled"], bool):
        raise SpecError("kde.enabled 必须是布尔值")
    if not _is_number(kde["bandwidth"]) or not (0 < kde["bandwidth"] <= PITCH_LENGTH):
        raise SpecError("kde.bandwidth 必须是 (0, 105] 内的有限数值（单位：米）")
    if not _is_int(kde["grid_x"]) or not (20 <= kde["grid_x"] <= 240):
        raise SpecError("kde.grid_x 必须是 20–240 的整数")
    if not _is_int(kde["grid_y"]) or not (12 <= kde["grid_y"] <= 160):
        raise SpecError("kde.grid_y 必须是 12–160 的整数")
    return kde


def _validate_color(value: Any) -> dict[str, Any]:
    color = _require_object(value, "color")
    _require_keys(
        color,
        required={"map", "scale", "vmin", "vmax", "invert"},
        allowed={"map", "scale", "vmin", "vmax", "invert"},
        where="color",
    )
    _require_text(color["map"], "color.map", 240)
    if color["scale"] not in {"linear", "quantile"}:
        raise SpecError("color.scale 必须是 linear 或 quantile")
    if not _is_number(color["vmin"]) or color["vmin"] < 0:
        raise SpecError("color.vmin 必须是 ≥ 0 的有限数值")
    vmax = color["vmax"]
    if vmax is not None and (not _is_number(vmax) or vmax <= 0):
        raise SpecError("color.vmax 必须是 > 0 的有限数值或 null")
    if vmax is not None and vmax <= color["vmin"]:
        raise SpecError("color.vmax 必须大于 color.vmin")
    if not isinstance(color["invert"], bool):
        raise SpecError("color.invert 必须是布尔值")
    return color


def _validate_points(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise SpecError("data.points 必须是非空坐标点数组；无坐标请使用 conceptual 模式")
    points: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        where = f"data.points[{index}]"
        point = _require_object(item, where)
        _require_keys(
            point,
            required={"x", "y"},
            allowed={"x", "y", "weight"},
            where=where,
        )
        x, y = point["x"], point["y"]
        if not _is_number(x) or not (0 <= float(x) <= PITCH_LENGTH):
            raise SpecError(f"{where}.x 必须是 [0, 105] 内的有限数值")
        if not _is_number(y) or not (0 <= float(y) <= PITCH_WIDTH):
            raise SpecError(f"{where}.y 必须是 [0, 68] 内的有限数值")
        if "weight" in point and (not _is_number(point["weight"]) or point["weight"] <= 0):
            raise SpecError(f"{where}.weight 必须是 > 0 的有限数值")
        points.append(point)
    return points


def _validate_zones(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not (1 <= len(value) <= 64):
        raise SpecError("data.zones 必须是 1–64 项的非空数组")
    zones: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(value):
        where = f"data.zones[{index}]"
        zone = _require_object(item, where)
        _require_keys(
            zone,
            required={"id", "label", "x0", "x1", "y0", "y1", "level"},
            allowed={"id", "label", "x0", "x1", "y0", "y1", "level", "note"},
            where=where,
        )
        zid = _require_text(zone["id"], f"{where}.id", 96)
        if not FIGURE_ID_RE.fullmatch(zid):
            raise SpecError(f"{where}.id 只能含字母、数字、点、下划线和连字符")
        if zid in seen_ids:
            raise SpecError(f"{where}.id 重复：{zid}")
        seen_ids.add(zid)
        _require_text(zone["label"], f"{where}.label", 240)
        for key in ("x0", "x1"):
            if not _is_number(zone[key]) or not (0 <= float(zone[key]) <= PITCH_LENGTH):
                raise SpecError(f"{where}.{key} 必须是 [0, 105] 内的有限数值")
        for key in ("y0", "y1"):
            if not _is_number(zone[key]) or not (0 <= float(zone[key]) <= PITCH_WIDTH):
                raise SpecError(f"{where}.{key} 必须是 [0, 68] 内的有限数值")
        if float(zone["x1"]) <= float(zone["x0"]):
            raise SpecError(f"{where} 必须满足 x0 < x1")
        if float(zone["y1"]) <= float(zone["y0"]):
            raise SpecError(f"{where} 必须满足 y0 < y1")
        if not _is_int(zone["level"]) or not (1 <= zone["level"] <= 5):
            raise SpecError(f"{where}.level 必须是 1–5 的整数")
        if "note" in zone:
            _require_text(zone["note"], f"{where}.note")
        zones.append(zone)
    return zones


def validate_spec(spec: Any, *, allow_conceptual: bool = False) -> dict[str, Any]:
    """Validate the heatmap contract without requiring optional dependencies."""
    spec = _require_object(spec, "规格根")
    _require_keys(
        spec,
        required={
            "schema_version",
            "figure_id",
            "figure_type",
            "title",
            "provenance",
            "pitch",
            "sample",
            "data",
            "kde",
            "color",
            "limitations",
        },
        allowed={
            "schema_version",
            "figure_id",
            "figure_type",
            "title",
            "subtitle",
            "watermark",
            "provenance",
            "pitch",
            "sample",
            "data",
            "kde",
            "color",
            "limitations",
        },
        where="规格根",
    )
    if spec["schema_version"] != SCHEMA_VERSION:
        raise SpecError(f"schema_version 必须为 {SCHEMA_VERSION}")
    figure_id = _require_text(spec["figure_id"], "figure_id", 96)
    if not FIGURE_ID_RE.fullmatch(figure_id):
        raise SpecError("figure_id 只能含字母、数字、点、下划线和连字符，且以字母/数字开头")
    if spec["figure_type"] != "heatmap":
        raise SpecError("figure_type 必须为 heatmap；逻辑图请使用 render_diagram.py")
    _require_text(spec["title"], "title", 240)
    for key in ("subtitle", "watermark"):
        if key in spec:
            _require_text(spec[key], key, 240)
    prov = _validate_provenance(spec["provenance"])
    _validate_pitch(spec["pitch"])
    sample = _validate_sample(spec["sample"])
    data = _require_object(spec["data"], "data")
    mode = data.get("mode")
    if mode == "coordinates":
        if prov["type"] not in {"observed", "synthetic_demo"}:
            raise SpecError("coordinates 模式的 provenance.type 必须是 observed 或 synthetic_demo")
        for key in ("n_events", "n_matches", "minutes", "period", "competition", "team_context"):
            if key not in sample:
                raise SpecError(f"coordinates 模式的 sample 缺少必需字段：{key}")
        _require_keys(data, required={"mode", "points"}, allowed={"mode", "points"}, where="data")
        points = _validate_points(data["points"])
        if sample["n_events"] != len(points):
            raise SpecError(
                f"sample.n_events={sample['n_events']} 与 len(points)={len(points)} 不一致"
            )
    elif mode == "conceptual":
        if prov["type"] != "conceptual":
            raise SpecError("conceptual 模式的 provenance.type 必须是 conceptual")
        for key in ("period", "basis_note"):
            if key not in sample:
                raise SpecError(f"conceptual 模式的 sample 缺少必需字段：{key}")
        _require_keys(data, required={"mode", "zones"}, allowed={"mode", "zones"}, where="data")
        _validate_zones(data["zones"])
        if not allow_conceptual:
            raise SpecError(
                "无坐标的概念热区默认拒绝：请提供真实/合成坐标，或显式添加 --allow-conceptual；"
                "此时只会生成带“非真实数据”水印的概念图，不生成真实热图"
            )
    else:
        raise SpecError("data.mode 必须是 coordinates 或 conceptual")

    kde = _validate_kde(spec["kde"])
    if mode == "conceptual" and kde["enabled"]:
        raise SpecError("概念热区不得启用 KDE：kde.enabled 必须为 false")
    _validate_color(spec["color"])
    _validate_limitations(spec["limitations"])
    return spec


def _load_spec(path: Path) -> Any:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SpecError(f"无法读取规格文件 {path}：{exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SpecError(
            f"JSON 解析失败：{path} 第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}"
        ) from exc


def _required_watermark(spec: dict[str, Any]) -> str | None:
    prov_type = spec["provenance"]["type"]
    if prov_type == "observed":
        return None
    base = SYNTHETIC_WATERMARK if prov_type == "synthetic_demo" else CONCEPTUAL_WATERMARK
    custom = spec.get("watermark")
    if custom and custom != base and base not in custom and custom not in base:
        combined = f"{base}｜{custom}"
        return combined if len(combined) <= 34 else base
    return custom if custom and base in custom and len(custom) <= 34 else base


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _configure_font() -> str:
    """Pick a CJK-capable font so titles/watermarks are not tofu boxes."""
    from matplotlib import font_manager, rcParams

    candidates = [
        "Microsoft YaHei",
        "Microsoft YaHei UI",
        "PingFang SC",
        "Hiragino Sans GB",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "WenQuanYi Zen Hei",
        "SimHei",
        "Arial Unicode MS",
    ]
    available = {font.name for font in font_manager.fontManager.ttflist}
    chosen = next((name for name in candidates if name in available), None)
    if chosen is None:
        windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        for filename in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
            font_path = windir / "Fonts" / filename
            if font_path.exists():
                try:
                    font_manager.fontManager.addfont(str(font_path))
                    chosen = font_manager.FontProperties(fname=str(font_path)).get_name()
                    break
                except Exception:  # corrupted/unreadable font: try the next candidate
                    continue
    if chosen is None:
        raise DependencyError(
            "未找到可渲染中文文本的字体（如 Microsoft YaHei / Noto Sans CJK SC）。"
            "请安装中文字体后重试，避免水印与标题显示为缺字方块。"
        )
    rcParams["font.family"] = "sans-serif"
    rcParams["font.sans-serif"] = [chosen, "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False
    return chosen


def _draw_pitch(ax: Any, line_color: str = "#263238") -> None:
    from matplotlib.patches import Arc, Circle, Rectangle

    style = {"edgecolor": line_color, "facecolor": "none", "linewidth": 1.15, "alpha": 0.78, "zorder": 4}
    ax.add_patch(Rectangle((0, 0), 105, 68, **style))
    ax.plot([52.5, 52.5], [0, 68], color=line_color, linewidth=1.15, alpha=0.78, zorder=4)
    ax.add_patch(Circle((52.5, 34), 9.15, **style))
    ax.plot([52.5], [34], marker="o", markersize=3.2, color=line_color, alpha=0.78, zorder=4)
    for side in (0, 1):
        goal_x = 0.0 if side == 0 else 105.0
        box_x = 0.0 if side == 0 else 105.0 - 16.5
        six_x = 0.0 if side == 0 else 105.0 - 5.5
        goal_box_x = -1.8 if side == 0 else 105.0
        spot_x = 11.0 if side == 0 else 94.0
        theta1, theta2 = (-53.0, 53.0) if side == 0 else (127.0, 233.0)
        ax.add_patch(Rectangle((box_x, 13.84), 16.5, 40.32, **style))
        ax.add_patch(Rectangle((six_x, 24.84), 5.5, 18.32, **style))
        ax.add_patch(Rectangle((goal_box_x, 30.34), 1.8, 7.32, **style))
        ax.add_patch(Arc((spot_x, 34.0), 18.3, 18.3, theta1=theta1, theta2=theta2, color=line_color, linewidth=1.15, alpha=0.78, zorder=4))
        ax.plot([spot_x], [34.0], marker="o", markersize=2.6, color=line_color, alpha=0.78, zorder=4)
        del goal_x  # only used via the explicit geometry above
    for arc in (
        dict(xy=(0, 0), theta1=0, theta2=90),
        dict(xy=(105, 0), theta1=90, theta2=180),
        dict(xy=(105, 68), theta1=180, theta2=270),
        dict(xy=(0, 68), theta1=270, theta2=360),
    ):
        ax.add_patch(
            Arc(
                arc["xy"],
                2.0,
                2.0,
                theta1=arc["theta1"],
                theta2=arc["theta2"],
                color=line_color,
                linewidth=1.0,
                alpha=0.78,
                zorder=4,
            )
        )
    ax.annotate(
        "",
        xy=(67.5, -3.1),
        xytext=(37.5, -3.1),
        arrowprops={"arrowstyle": "-|>", "color": "#37474f", "lw": 1.5},
        zorder=5,
    )
    ax.text(
        52.5,
        -4.7,
        "进攻方向 →（坐标已统一为从左向右）",
        ha="center",
        va="top",
        fontsize=8.5,
        color="#37474f",
        zorder=5,
    )
    ax.set_xlim(-3.0, 108.0)
    ax.set_ylim(-7.3, 69.5)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")


def _render(spec: dict[str, Any], output: Path, dpi: int) -> str:
    try:
        import numpy as np
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import colors as mcolors
        from matplotlib.cm import ScalarMappable
        from matplotlib.patches import Rectangle
    except ImportError as exc:
        raise DependencyError(
            f"渲染需要 matplotlib 与 numpy：{exc}。请先运行 "
            'python -m pip install "matplotlib>=3.7" "numpy>=1.24"，'
            "或使用 --check-only 只校验规格。"
        ) from exc

    _configure_font()
    cmap_name = spec["color"]["map"]
    try:
        cmap = matplotlib.colormaps.get_cmap(cmap_name)
    except (ValueError, KeyError) as exc:
        raise SpecError(f"未知的 color.map：{cmap_name!r}（应为 matplotlib colormap 名）") from exc
    if spec["color"]["invert"]:
        cmap = cmap.reversed()

    fig = plt.figure(figsize=(12, 9.2), dpi=dpi, facecolor="#f7f7f1")
    ax = fig.add_axes([0.055, 0.165, 0.835, 0.635])
    ax.set_facecolor("#eef1ea")
    watermark = _required_watermark(spec)
    color_cfg = spec["color"]
    kde_cfg = spec["kde"]
    data = spec["data"]
    mode = data["mode"]

    mesh = None
    if mode == "coordinates":
        raw_points = data["points"]
        xs = np.array([float(point["x"]) for point in raw_points], dtype=float)
        ys = np.array([float(point["y"]) for point in raw_points], dtype=float)
        weights = np.array([float(point.get("weight", 1.0)) for point in raw_points], dtype=float)
        if spec["pitch"]["attacking_direction"] == "right_to_left":
            xs = PITCH_LENGTH - xs
        grid_x, grid_y = kde_cfg["grid_x"], kde_cfg["grid_y"]
        xi = np.linspace(0.0, PITCH_LENGTH, grid_x)
        yi = np.linspace(0.0, PITCH_WIDTH, grid_y)
        grid_xv, grid_yv = np.meshgrid(xi, yi)
        if kde_cfg["enabled"]:
            bandwidth = float(kde_cfg["bandwidth"])
            field = np.zeros_like(grid_xv, dtype=float)
            chunk_size = 256
            for start in range(0, len(xs), chunk_size):
                end = min(start + chunk_size, len(xs))
                dx = grid_xv[None, :, :] - xs[start:end, None, None]
                dy = grid_yv[None, :, :] - ys[start:end, None, None]
                kernel = np.exp(-(dx * dx + dy * dy) / (2.0 * bandwidth * bandwidth))
                field += np.tensordot(weights[start:end], kernel, axes=(0, 0))
        else:
            histogram, _, _ = np.histogram2d(
                xs,
                ys,
                bins=[grid_x, grid_y],
                range=[[0.0, PITCH_LENGTH], [0.0, PITCH_WIDTH]],
                weights=weights,
            )
            field = histogram.T
        peak = float(field.max())
        if not math.isfinite(peak) or peak <= 0:
            raise RuntimeError("无法从坐标点得到正的密度/频数场")
        normalized = field / peak
        vmin = float(color_cfg["vmin"])
        if color_cfg["vmax"] is not None:
            vmax = float(color_cfg["vmax"])
        elif color_cfg["scale"] == "quantile":
            vmax = float(np.quantile(normalized, 0.95))
        else:
            vmax = 1.0
        if vmax <= vmin:
            raise SpecError(
                f"有效色标上限 vmax={vmax:.4g} 必须大于 vmin={vmin:.4g}；"
                "请降低 color.vmin 或显式设置合理的 color.vmax"
            )
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax, clip=True)
        ax.set_facecolor(cmap(norm(vmin)))
        mesh = ax.pcolormesh(grid_xv, grid_yv, normalized, cmap=cmap, norm=norm, shading="auto", zorder=1, rasterized=True)
        rgba_low = cmap(norm(vmin))
        luminance = 0.2126 * rgba_low[0] + 0.7152 * rgba_low[1] + 0.0722 * rgba_low[2]
        _draw_pitch(ax, "#f8fafc" if luminance < 0.40 else "#1f2d2b")
        cbar_label = (
            "相对 KDE 密度（峰值归一化）" if kde_cfg["enabled"] else "相对频数（峰值归一化）"
        )
        cbar = fig.colorbar(mesh, ax=ax, fraction=0.033, pad=0.015, shrink=0.86)
        cbar.set_label(cbar_label, fontsize=9)
        cbar.ax.tick_params(labelsize=8.5)
    else:
        norm = mcolors.Normalize(vmin=1, vmax=5, clip=True)
        _draw_pitch(ax, "#1f2d2b")
        for zone in data["zones"]:
            level = int(zone["level"])
            width = float(zone["x1"]) - float(zone["x0"])
            height = float(zone["y1"]) - float(zone["y0"])
            alpha = min(1.0, 0.24 + 0.16 * level)
            ax.add_patch(
                Rectangle(
                    (float(zone["x0"]), float(zone["y0"])),
                    width,
                    height,
                    facecolor=cmap(norm(level)),
                    edgecolor="#4e342e",
                    linewidth=0.9,
                    alpha=alpha,
                    zorder=2,
                )
            )
            ax.text(
                float(zone["x0"]) + width / 2.0,
                float(zone["y0"]) + height / 2.0,
                f"{zone['label']}\n等级 {level}",
                ha="center",
                va="center",
                fontsize=8.5,
                color="#1b1b1b",
                linespacing=1.15,
                zorder=6,
                bbox={"boxstyle": "round,pad=0.28", "facecolor": "white", "edgecolor": "none", "alpha": 0.68},
            )
        mesh = ScalarMappable(norm=norm, cmap=cmap)
        mesh.set_array([])
        cbar = fig.colorbar(mesh, ax=ax, fraction=0.033, pad=0.015, shrink=0.86, ticks=[1, 2, 3, 4, 5])
        cbar.set_label("概念等级（1 低 → 5 高；非真实数据）", fontsize=9)
        cbar.ax.tick_params(labelsize=8.5)

    title = spec["title"]
    subtitle = spec.get("subtitle")
    fig.text(0.055, 0.968, title, ha="left", va="top", fontsize=18.5, fontweight="bold", color="#16211f")
    if subtitle:
        fig.text(0.055, 0.927, subtitle, ha="left", va="top", fontsize=10.5, color="#3b4a47")
        provenance_y = 0.889
    else:
        provenance_y = 0.924
    prov = spec["provenance"]
    source_text = _shorten("；".join(prov["data_sources"]), 68)
    fig.text(
        0.055,
        provenance_y,
        f"来源：{source_text} ｜ 证据等级：{prov['evidence_grade']} ｜ 规则版本 v{SCHEMA_VERSION}",
        ha="left",
        va="top",
        fontsize=8.8,
        color="#4b5c58",
    )
    sample = spec["sample"]
    if mode == "coordinates":
        mode_label = "KDE" if kde_cfg["enabled"] else "二维频数网格"
        sample_text = (
            f"样本：{sample['n_events']} 个点 · {sample['n_matches']} 场 · {sample['minutes']:g} 分钟"
            f" ｜ {mode_label} ｜ 时期：{sample['period']} ｜ 赛事：{sample['competition']}"
        )
    else:
        sample_text = f"概念热区（非真实数据）｜依据：{sample['basis_note']} ｜ 时期：{sample['period']}"
    fig.text(
        0.055,
        provenance_y - 0.027,
        _shorten(sample_text, 112),
        ha="left",
        va="top",
        fontsize=8.5,
        color="#4b5c58",
    )

    limitation = _shorten(spec["limitations"][0], 112)
    fig.text(0.055, 0.133, f"限定条件：{limitation}", ha="left", va="top", fontsize=8.1, color="#4b5c58")
    fig.text(
        0.055,
        0.041,
        f"player-ablation-evaluator v{SCHEMA_VERSION} · 图规格 {spec['figure_id']} · 完整限制与元数据以 JSON 为准",
        ha="left",
        va="bottom",
        fontsize=7.6,
        color="#65756f",
    )

    if watermark:
        fig.text(
            0.47,
            0.50,
            watermark,
            ha="center",
            va="center",
            rotation=17,
            fontsize=28 if len(watermark) <= 18 else 23,
            fontweight="bold",
            color="#b71c1c",
            alpha=0.34,
            zorder=30,
        )
        badge = "合成演示 · 非真实数据" if prov["type"] == "synthetic_demo" else "概念示意 · 非真实数据"
        fig.text(0.962, 0.965, badge, ha="right", va="top", fontsize=10.5, fontweight="bold", color="#a31515")

    output.parent.mkdir(parents=True, exist_ok=True)
    fmt = output.suffix.lower().lstrip(".")
    try:
        fig.savefig(output, format=fmt, dpi=dpi, facecolor=fig.get_facecolor())
    except Exception as exc:
        raise RuntimeError(f"保存图片失败：{output}：{exc}") from exc
    finally:
        plt.close(fig)
    return watermark or ""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="读取热图 JSON 规格；有坐标时渲染热图，无坐标时默认拒绝或生成带水印概念图。"
    )
    parser.add_argument("spec", type=Path, help="热图 JSON 规格路径")
    parser.add_argument("-o", "--output", type=Path, help="输出 .png 或 .svg 路径")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd(), help="未给 -o 时的输出目录（默认当前目录）")
    parser.add_argument("--check-only", action="store_true", help="只校验规格，不渲染；无需 matplotlib")
    parser.add_argument(
        "--allow-conceptual",
        action="store_true",
        help="明确允许无坐标概念分区图；始终带“非真实数据”水印，绝不计算 KDE",
    )
    parser.add_argument("--dpi", type=int, default=160, help="PNG 渲染 DPI（72–600，默认 160）")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        spec = validate_spec(_load_spec(args.spec), allow_conceptual=args.allow_conceptual)
        if args.check_only:
            note = "；概念图将强制加“非真实数据”水印" if spec["data"]["mode"] == "conceptual" else ""
            print(
                f"规格校验通过：{spec['figure_id']} "
                f"(mode={spec['data']['mode']}, provenance={spec['provenance']['type']}){note}"
            )
            return EXIT_OK
        if not (72 <= args.dpi <= 600):
            raise SpecError("--dpi 必须是 72–600 的整数")
        output = args.output if args.output is not None else args.output_dir / f"{spec['figure_id']}.png"
        if output.suffix.lower() not in {".png", ".svg"}:
            raise SpecError("输出文件扩展名必须是 .png 或 .svg")
        watermark = _render(spec, output, args.dpi)
        message = f"已生成：{output}（mode={spec['data']['mode']}, provenance={spec['provenance']['type']}"
        if watermark:
            message += f", 水印={watermark}"
        print(message + "）")
        return EXIT_OK
    except SpecError as exc:
        print(f"规格错误：{exc}", file=sys.stderr)
        return EXIT_SPEC
    except DependencyError as exc:
        print(f"依赖或字体错误：{exc}", file=sys.stderr)
        return EXIT_DEPENDENCY
    except Exception as exc:
        print(f"渲染失败：{exc}", file=sys.stderr)
        return EXIT_RUNTIME


if __name__ == "__main__":
    raise SystemExit(main())

