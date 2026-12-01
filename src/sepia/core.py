"""Create flowcharts from Python, or run this file to open the desktop editor."""

from __future__ import annotations

import json
import os
from collections import deque
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont


DEFAULT_COLORS = {
    "start": ("#b8e7dd", "#c6efc1"),
    "end": ("#b8e7dd", "#c6efc1"),
    "process": ("#d1ebfa", "#a9d8f6"),
    "decision": ("#ffe2b6", "#ffd0a5"),
    "input_output": ("#e4d7f8", "#d2c4f2"),
    "document": ("#fff2bd", "#ffe4a3"),
    "subprocess": ("#cce8f6", "#a8d7f0"),
    "database": ("#f8dce9", "#edc5e0"),
    "preparation": ("#ffdfc5", "#ffcaab"),
    "connector": ("#c5ece6", "#b6e6d6"),
}
KINDS = tuple(DEFAULT_COLORS)


def _validate_color(color: str) -> str:
    if not isinstance(color, str) or len(color) != 7 or color[0] != "#":
        raise ValueError("Colors must be in #RRGGBB format.")
    try:
        int(color[1:], 16)
    except ValueError as exc:
        raise ValueError("Colors must be in #RRGGBB format.") from exc
    return color.lower()


@dataclass
class Block:
    id: str
    kind: str
    text: str


@dataclass
class Connection:
    source: str
    target: str
    label: str = ""


@dataclass
class Flowchart:
    blocks: list[Block] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    colors: dict[str, tuple[str, str]] = field(
        default_factory=lambda: DEFAULT_COLORS.copy()
    )
    title: str = ""

    def add_block(self, id: str, kind: str, text: str) -> Block:
        if not isinstance(id, str) or not id.strip():
            raise ValueError("A block ID is required.")
        if any(block.id == id for block in self.blocks):
            raise ValueError(f"Block ID {id!r} already exists.")
        if kind not in KINDS:
            raise ValueError(f"Unknown block type: {kind!r}.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Block text is required.")
        block = Block(id, kind, text)
        self.blocks.append(block)
        return block

    def connect(self, source: str, target: str, label: str = "") -> Connection:
        ids = {block.id for block in self.blocks}
        if source not in ids or target not in ids:
            raise ValueError("Both connection endpoints must be existing block IDs.")
        if not isinstance(label, str):
            raise ValueError("The connection label must be text.")
        edge = Connection(source, target, label)
        self.connections.append(edge)
        return edge

    def set_colors(self, kind: str, top: str, bottom: str) -> None:
        if kind not in KINDS:
            raise ValueError(f"Unknown block type: {kind!r}.")
        self.colors[kind] = (_validate_color(top), _validate_color(bottom))

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "title": self.title,
            "blocks": [vars(block).copy() for block in self.blocks],
            "connections": [vars(edge).copy() for edge in self.connections],
            "colors": {kind: list(colors) for kind, colors in self.colors.items()},
        }

    @classmethod
    def from_dict(cls, data: dict) -> Flowchart:
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("Unsupported or invalid flowchart file.")
        chart = cls()
        try:
            title = data.get("title", "")
            if not isinstance(title, str):
                raise ValueError("The chart title must be text.")
            chart.title = title
            for kind, colors in data.get("colors", {}).items():
                if not isinstance(colors, (list, tuple)) or len(colors) != 2:
                    raise ValueError(f"Expected two colors for {kind!r}.")
                chart.set_colors(kind, colors[0], colors[1])
            for block in data["blocks"]:
                chart.add_block(block["id"], block["kind"], block["text"])
            for edge in data["connections"]:
                chart.connect(edge["source"], edge["target"], edge.get("label", ""))
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"Invalid flowchart file: {exc}") from exc
        return chart

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: str | Path) -> Flowchart:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def export(self, path: str | Path) -> None:
        path = Path(path)
        if path.suffix.lower() not in (".svg", ".png"):
            raise ValueError("Export filename must end in .svg or .png.")
        renderer = Renderer(self)
        if path.suffix.lower() == ".svg":
            path.write_text(renderer.svg(), encoding="utf-8")
        else:
            renderer.image().save(path, format="PNG")

    def render_svg(self) -> str:
        return Renderer(self).svg()

    def render_png(self) -> bytes:
        output = BytesIO()
        Renderer(self).image().save(output, format="PNG")
        return output.getvalue()

    def render_preview(self) -> Image.Image:
        return Renderer(self).image()


def _font(size: int) -> ImageFont.FreeTypeFont:
    # Prefer widely available Unicode-capable system fonts.
    candidates = [
        Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts" / "arial.ttf",
        Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts" / "seguisym.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    raise RuntimeError("No supported Unicode font found (Arial or DejaVu Sans).")


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}".strip()
            if font.getlength(candidate) <= width:
                current = candidate
                continue
            if current:
                lines.append(current)
            current = ""
            for char in word:
                if current and font.getlength(current + char) > width:
                    lines.append(current)
                    current = ""
                current += char
        lines.append(current)
    return lines or [""]


class Renderer:
    FONT_SIZE = 16
    BLOCK_WIDTH = 240
    GAP_X = 70
    GAP_Y = 100
    MARGIN = 45
    TITLE_SIZE = 30
    TITLE_LINE_HEIGHT = 42
    CORNER_RADIUS = 16

    def __init__(self, chart: Flowchart):
        if not chart.blocks:
            raise ValueError("Add at least one block before exporting or previewing.")
        self.chart = chart
        self.font = _font(self.FONT_SIZE)
        self.label_font = _font(14)
        if not isinstance(chart.title, str):
            raise ValueError("The chart title must be text.")
        self.title_font = _font(self.TITLE_SIZE)
        self.title_lines = []
        self.edge_lines = [_wrap(edge.label, self.label_font, 180)
                           for edge in chart.connections]
        self.gap_y = max(self.GAP_Y, max(
            (len(lines) * 18 + 60 for lines in self.edge_lines), default=0
        ))
        self.lines = {}
        self.sizes = {}
        for block in chart.blocks:
            width = 56 if block.kind == "connector" else self.BLOCK_WIDTH
            text_width = 44 if block.kind == "connector" else 140 if block.kind == "decision" else 185
            lines = _wrap(block.text, self.font, text_width)
            height = 56 if block.kind == "connector" else max(80, len(lines) * 22 + 36)
            if block.kind == "decision":
                height = max(120, len(lines) * 40 + 48)
            self.lines[block.id] = lines
            self.sizes[block.id] = (width, height)
        self.positions, self.width, self.height, self.levels, self.row_bounds = self._layout()
        self.routes = self._routes()

    def _layout(self):
        ids = [block.id for block in self.chart.blocks]
        outgoing = {id: [] for id in ids}
        incoming = {id: 0 for id in ids}
        for edge in self.chart.connections:
            outgoing[edge.source].append(edge.target)
            incoming[edge.target] += 1
        # Remove depth-first back edges before assigning levels. This keeps
        # joins below all of their forward predecessors, even in cyclic charts.
        roots = [id for id in ids if incoming[id] == 0]
        states = {id: 0 for id in ids}
        forward = {id: [] for id in ids}
        for root in roots + ids:
            if states[root]:
                continue
            states[root] = 1
            stack = [(root, iter(outgoing[root]))]
            while stack:
                node, targets = stack[-1]
                target = next(targets, None)
                if target is None:
                    states[node] = 2
                    stack.pop()
                elif states[target] != 1:
                    forward[node].append(target)
                    if states[target] == 0:
                        states[target] = 1
                        stack.append((target, iter(outgoing[target])))
        forward_incoming = {id: 0 for id in ids}
        for targets in forward.values():
            for target in targets:
                forward_incoming[target] += 1
        levels = {id: 0 for id in ids}
        queue = deque(id for id in ids if forward_incoming[id] == 0)
        while queue:
            node = queue.popleft()
            for target in forward[node]:
                levels[target] = max(levels[target], levels[node] + 1)
                forward_incoming[target] -= 1
                if forward_incoming[target] == 0:
                    queue.append(target)
        rows = {}
        for id in ids:
            rows.setdefault(levels[id], []).append(id)
        content_width = max(
            sum(self.sizes[id][0] for id in row) + (len(row) - 1) * self.GAP_X
            for row in rows.values()
        )
        positions = {}
        row_bounds = {}
        y = self.MARGIN
        if self.chart.title.strip():
            self.title_lines = _wrap(self.chart.title, self.title_font, content_width)
            y += len(self.title_lines) * self.TITLE_LINE_HEIGHT + 30
        for level in sorted(rows):
            row = rows[level]
            row_width = (
                sum(self.sizes[id][0] for id in row)
                + (len(row) - 1) * self.GAP_X
            )
            x = self.MARGIN + (content_width - row_width) / 2
            row_height = max(self.sizes[id][1] for id in row)
            row_bounds[level] = (y, y + row_height)
            for id in row:
                positions[id] = (x, y + (row_height - self.sizes[id][1]) / 2)
                x += self.sizes[id][0] + self.GAP_X
            y += row_height + self.gap_y
        # Reserve a separate outside lane for each long or backward connection.
        outside = len({
            self._outside_key(index, edge, levels)
            for index, edge in enumerate(self.chart.connections)
            if levels[edge.target] != levels[edge.source] + 1
        })
        width = self.MARGIN * 2 + content_width + outside * 24 + (30 if outside else 0)
        if any(edge.label for edge in self.chart.connections):
            width += 100
        bottom_padding = self.gap_y // 2 if outside else 0
        return positions, int(width), int(y - self.gap_y + self.MARGIN + bottom_padding), levels, row_bounds

    @staticmethod
    def _outside_key(index, edge, levels):
        if not edge.label and levels[edge.target] <= levels[edge.source]:
            return ("return", edge.target, levels[edge.source])
        return ("edge", index)

    def _routes(self):
        routes = []
        outside_lanes = {}
        content_right = max(
            self.positions[id][0] + self.sizes[id][0] for id in self.positions
        )
        for index, (edge, lines) in enumerate(zip(self.chart.connections, self.edge_lines)):
            sx, sy = self.positions[edge.source]
            tx, ty = self.positions[edge.target]
            sw, sh = self.sizes[edge.source]
            tw, _ = self.sizes[edge.target]
            start = (sx + sw / 2, sy + sh)
            end = (tx + tw / 2, ty)
            if self.levels[edge.target] == self.levels[edge.source] + 1:
                mid = (self.row_bounds[self.levels[edge.source]][1]
                       + self.row_bounds[self.levels[edge.target]][0]) / 2
                points = [start, (start[0], mid), (end[0], mid), end]
                label_at = ((start[0] + end[0]) / 2, mid - 7 - (len(lines) - 1) * 9)
                if start[0] == end[0] and edge.label:
                    label_width = max(self.label_font.getlength(line) for line in lines)
                    label_at = (start[0] + label_width / 2 + 10, label_at[1])
            else:
                key = self._outside_key(index, edge, self.levels)
                if key not in outside_lanes:
                    outside_lanes[key] = content_right + 30 + len(outside_lanes) * 24
                lane = outside_lanes[key]
                exit_y = self.row_bounds[self.levels[edge.source]][1] + self.gap_y / 2
                entry_y = self.row_bounds[self.levels[edge.target]][0] - 25
                source_has_right_neighbor = any(
                    self.levels[id] == self.levels[edge.source]
                    and self.positions[id][0] > sx
                    for id in self.positions
                )
                if (self.levels[edge.target] > self.levels[edge.source] + 1
                        and not source_has_right_neighbor):
                    source_block = next(block for block in self.chart.blocks
                                        if block.id == edge.source)
                    side_x = sx + sw - (12.5 if source_block.kind == "input_output" else 0)
                    start = (side_x, sy + sh / 2)
                    points = [start, (lane, start[1]), (lane, entry_y),
                              (end[0], entry_y), end]
                    label_at = ((start[0] + lane) / 2,
                                start[1] - 7 - (len(lines) - 1) * 9)
                else:
                    points = [start, (start[0], exit_y), (lane, exit_y),
                              (lane, entry_y), (end[0], entry_y), end]
                    label_at = ((start[0] + lane) / 2, exit_y - 7 - (len(lines) - 1) * 9)
            routes.append((edge, points, label_at, "\n".join(lines)))
        return routes

    def _shape(self, block: Block):
        x, y = self.positions[block.id]
        w, h = self.sizes[block.id]
        kind = block.kind
        if kind in ("start", "end"):
            return "capsule", (x, y, x + w, y + h)
        if kind == "connector":
            return "ellipse", (x, y, x + w, y + h)
        if kind == "decision":
            return "polygon", [(x + w / 2, y), (x + w, y + h / 2),
                               (x + w / 2, y + h), (x, y + h / 2)]
        if kind == "input_output":
            return "polygon", [(x + 25, y), (x + w, y), (x + w - 25, y + h), (x, y + h)]
        if kind == "preparation":
            return "polygon", [(x + 30, y), (x + w - 30, y), (x + w, y + h / 2),
                               (x + w - 30, y + h), (x + 30, y + h), (x, y + h / 2)]
        if kind == "document":
            return "polygon", [(x, y), (x + w, y), (x + w, y + h - 10),
                               (x + w * .75, y + h), (x + w * .5, y + h - 10),
                               (x + w * .25, y + h), (x, y + h - 10)]
        if kind in ("process", "subprocess"):
            return "rounded_rect", (x, y, x + w, y + h)
        return "rect", (x, y, x + w, y + h)

    def _radius(self, shape, block):
        if shape == "capsule":
            return min(self.sizes[block.id]) / 2
        return self.CORNER_RADIUS

    def image(self) -> Image.Image:
        image = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for index, line in enumerate(self.title_lines):
            draw.text((self.MARGIN, self.MARGIN + index * self.TITLE_LINE_HEIGHT),
                      line, fill="#17283c", font=self.title_font, anchor="la")
        for edge, points, label, wrapped_label in self.routes:
            draw.line(points, fill="#46546b", width=2, joint="curve")
            ex, ey = points[-1]
            draw.polygon([(ex, ey), (ex - 6, ey - 11), (ex + 6, ey - 11)], fill="#46546b")
            if edge.label:
                draw.multiline_text(label, wrapped_label, font=self.label_font,
                                    fill="#273447", anchor="ms", align="center")
        for block in self.chart.blocks:
            shape, coords = self._shape(block)
            pillow_shape = ("rounded_rectangle" if shape in ("capsule", "rounded_rect")
                            else "rectangle" if shape == "rect" else shape)
            x, y = self.positions[block.id]
            w, h = self.sizes[block.id]
            mask = Image.new("L", image.size, 0)
            mask_draw = ImageDraw.Draw(mask)
            options = {"radius": self._radius(shape, block)} if pillow_shape == "rounded_rectangle" else {}
            if block.kind == "database":
                ellipse_height = min(24, h / 3)
                mask_draw.rectangle(
                    (x, y + ellipse_height / 2, x + w, y + h - ellipse_height / 2),
                    fill=255,
                )
                mask_draw.ellipse(
                    (x, y, x + w, y + ellipse_height),
                    fill=255,
                )
                mask_draw.ellipse(
                    (x, y + h - ellipse_height, x + w, y + h),
                    fill=255,
                )
            else:
                getattr(mask_draw, pillow_shape)(coords, fill=255, **options)
            left, right = self.chart.colors[block.kind]
            a = tuple(bytes.fromhex(left[1:]))
            b = tuple(bytes.fromhex(right[1:]))
            gradient = Image.new("RGBA", image.size)
            gd = ImageDraw.Draw(gradient)
            for step in range(int(w) + 1):
                t = step / w
                color = tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3)) + (255,)
                gd.line((x + step, y, x + step, y + h), fill=color)
            image.paste(gradient, (0, 0), mask)
            draw = ImageDraw.Draw(image)
            self._image_details(draw, block)
            lines = self.lines[block.id]
            first_y = y + h / 2 - (len(lines) - 1) * 11
            for index, line in enumerate(lines):
                draw.text((x + w / 2, first_y + index * 22), line,
                          fill="#17283c", font=self.font, anchor="mm")
        return image

    def _image_details(self, draw, block):
        x, y = self.positions[block.id]
        w, h = self.sizes[block.id]
        if block.kind == "subprocess":
            for offset in (15, w - 15):
                draw.line((x + offset, y, x + offset, y + h), fill="#60768b", width=2)
        elif block.kind == "database":
            ellipse_height = min(24, h / 3)
            draw.ellipse((x, y, x + w, y + ellipse_height), outline="#60768b", width=2)
            draw.arc(
                (x, y + h - ellipse_height, x + w, y + h),
                0,
                180,
                fill="#60768b",
                width=2,
            )

    def svg(self) -> str:
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}">',
            "<defs>",
        ]
        for index, block in enumerate(self.chart.blocks):
            left, right = self.chart.colors[block.kind]
            parts.append(
                f'<linearGradient id="g{index}" x1="0%" y1="0%" x2="100%" y2="0%">'
                f'<stop offset="0%" stop-color="{left}"/>'
                f'<stop offset="100%" stop-color="{right}"/></linearGradient>'
            )
        parts.append("</defs>")
        ascent, _ = self.title_font.getmetrics()
        for index, line in enumerate(self.title_lines):
            parts.append(
                f'<text x="{self.MARGIN}" y="{self.MARGIN + ascent + index * self.TITLE_LINE_HEIGHT}" '
                f'fill="#17283c" font-family="Arial, DejaVu Sans, sans-serif" '
                f'font-size="{self.TITLE_SIZE}">{escape(line)}</text>'
            )
        for edge, points, label, wrapped_label in self.routes:
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            parts.append(f'<polyline points="{path}" fill="none" stroke="#46546b" stroke-width="2"/>')
            ex, ey = points[-1]
            parts.append(f'<polygon points="{ex},{ey} {ex-6},{ey-11} {ex+6},{ey-11}" fill="#46546b"/>')
            if edge.label:
                parts.append(self._svg_text(label[0], label[1], wrapped_label, 14))
        for index, block in enumerate(self.chart.blocks):
            shape, coords = self._shape(block)
            style = f'fill="url(#g{index})"'
            x, y = self.positions[block.id]
            w, h = self.sizes[block.id]
            if block.kind == "database":
                ellipse_height = min(24, h / 3)
                parts.append(
                    f'<rect x="{x}" y="{y+ellipse_height/2}" width="{w}" '
                    f'height="{h-ellipse_height}" {style}/>'
                )
                parts.append(
                    f'<ellipse cx="{x+w/2}" cy="{y+ellipse_height/2}" '
                    f'rx="{w/2}" ry="{ellipse_height/2}" {style}/>'
                )
                parts.append(
                    f'<ellipse cx="{x+w/2}" cy="{y+h-ellipse_height/2}" '
                    f'rx="{w/2}" ry="{ellipse_height/2}" {style}/>'
                )
            elif shape == "polygon":
                points = " ".join(f"{px},{py}" for px, py in coords)
                parts.append(f'<polygon points="{points}" {style}/>')
            elif shape == "ellipse":
                parts.append(f'<ellipse cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}" {style}/>')
            else:
                radius = self._radius(shape, block) if shape in ("capsule", "rounded_rect") else 0
                parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" {style}/>')
            if block.kind == "subprocess":
                for offset in (15, w - 15):
                    parts.append(f'<line x1="{x+offset}" y1="{y}" x2="{x+offset}" y2="{y+h}" stroke="#60768b" stroke-width="2"/>')
            elif block.kind == "database":
                ellipse_height = min(24, h / 3)
                parts.append(
                    f'<ellipse cx="{x+w/2}" cy="{y+ellipse_height/2}" '
                    f'rx="{w/2}" ry="{ellipse_height/2}" fill="none" '
                    'stroke="#60768b" stroke-width="2"/>'
                )
                parts.append(
                    f'<path d="M {x} {y+h-ellipse_height/2} '
                    f'A {w/2} {ellipse_height/2} 0 0 0 {x+w} {y+h-ellipse_height/2}" '
                    'fill="none" stroke="#60768b" stroke-width="2"/>'
                )
            first_y = y + h / 2 - (len(self.lines[block.id]) - 1) * 11 + 5
            for line_index, line in enumerate(self.lines[block.id]):
                parts.append(self._svg_text(x + w / 2, first_y + line_index * 22, line, 16))
        parts.append("</svg>")
        return "\n".join(parts)

    @staticmethod
    def _svg_text(x, y, text, size):
        # Preserve multiline edge labels without interpreting them as markup.
        lines = text.split("\n")
        spans = "".join(
            f'<tspan x="{x}" dy="{0 if i == 0 else size + 3}">{escape(line)}</tspan>'
            for i, line in enumerate(lines)
        )
        return (f'<text x="{x}" y="{y}" text-anchor="middle" fill="#17283c" '
                f'font-family="Arial, DejaVu Sans, sans-serif" font-size="{size}">{spans}</text>')


_Renderer = Renderer
