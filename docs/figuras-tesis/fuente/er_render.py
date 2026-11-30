"""Supabase-style ER rendering (dark and light) to SVG and draw.io from one geometry."""

from __future__ import annotations

from dataclasses import dataclass

from core import (DioPage, Port, Rect, Router, E, W, esc, font_face_css, rounded_path, snap,
                  svg_data_uri, text_w)
from er_model import (AREAS, FOOT_H, FOOT_PX, HEAD_PX, HEADER_H, NAME_PX, NAME_X, ROW_H, TYPE_PX,
                      Col, Table)

THEMES = {
    "oscuro": dict(canvas="#121212", dots="#262626", area_fill="#161616", area_stroke="#2c2c2c",
                   area_label="#8a8a8a", card="#1c1c1c", card_stroke="#333333", head="#262626",
                   head_text="#f2f2f2", name="#e6e6e6", type="#8f8f8f", sep="#2a2a2a", icon="#b4b4b4",
                   key="#e6e6e6", edge="#7a7a7a", badge="#8f8f8f", ghost_stroke="#555555",
                   foot="#8f8f8f", legend_text="#bdbdbd"),
    "claro": dict(canvas="#ffffff", dots=None, area_fill="#fafafa", area_stroke="#e2e2e6",
                  area_label="#6b6b73", card="#ffffff", card_stroke="#cfcfd5", head="#f2f2f4",
                  head_text="#111114", name="#1f1f23", type="#6b6b73", sep="#ececf0", icon="#55555c",
                  key="#1f1f23", edge="#8e8e98", badge="#6b6b73", ghost_stroke="#a8a8b0",
                  foot="#6b6b73", legend_text="#3f3f46"),
}

KEY_SVG = ('<path d="m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4"/>'
           '<path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/>')
LINK_SVG = ('<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
            '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>')
FONT = "Inter, Helvetica, Arial, sans-serif"
DIO_FONT = "Inter"


def icon_svg(paths: str, color: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')


@dataclass
class Placed:
    t: Table
    x: int
    y: int
    ghost: bool = False

    @property
    def rect(self):
        return Rect(self.x, self.y, self.t.w, self.t.h)


def ghost_of(t: Table, area_label: str) -> Table:
    pk = [c for c in t.cols if c.pk]
    g = Table(t.name, pk)
    g.foot_lines = [f"(ver {area_label})"]
    g.w = max(snap(text_w(t.name, weight=600, size=HEAD_PX) + 40), snap(NAME_X + text_w(pk[0].name, weight=500) + 20 + text_w(pk[0].type, size=TYPE_PX) + 12), 200)
    g.h = snap(HEADER_H + ROW_H + FOOT_H + 12)
    return g


def area_of(table: str) -> str:
    for k, (_, names) in AREAS.items():
        if table in names:
            return k
    raise KeyError(table)


class ERPage:
    def __init__(self, name, tables, fks, enums, layout, enum_layout, legend_xy, size, areas=None):
        """layout: {table: (x, y)}; tables not in `areas` are drawn as ghosts."""
        self.name = name
        self.W, self.H = size
        self.areas = areas or list(AREAS)
        self.placed: dict[str, Placed] = {}
        for tn, (x, y) in layout.items():
            a = area_of(tn)
            if a in self.areas:
                self.placed[tn] = Placed(tables[tn], x, y)
            else:
                self.placed[tn] = Placed(ghost_of(tables[tn], AREAS[a][0]), x, y, ghost=True)
        self.enums = {n: (enums[n], x, y) for n, (x, y) in enum_layout.items()}
        self.legend_xy = legend_xy
        self.fks = [f for f in fks if f.table in self.placed and f.ref in self.placed
                    and not self.placed[f.table].ghost]
        self.area_rects = {}
        for a in self.areas:
            members = [p for n, p in self.placed.items() if not p.ghost and area_of(n) == a]
            if not members:
                continue
            x0 = min(p.x for p in members) - 24
            y0 = min(p.y for p in members) - 48
            x1 = max(p.x + p.t.w for p in members) + 24
            y1 = max(p.y + p.t.h for p in members) + 24
            self.area_rects[a] = Rect(x0, y0, x1 - x0, y1 - y0)
        en = list(self.enums.values())
        if en:
            x0 = min(x for _, x, _ in en) - 24
            y0 = min(y for _, _, y in en) - 48
            x1 = max(x + e.w for e, x, _ in en) + 24
            y1 = max(y + e.h for e, _, y in en) + 24
            self.area_rects["enums"] = Rect(x0, y0, x1 - x0, y1 - y0)
        self._route()

    # ------------------------------------------------------------ routing
    def _route(self):
        obstacles = [p.rect for p in self.placed.values()]
        obstacles += [Rect(x, y, e.w, e.h) for e, x, y in self.enums.values()]
        lx, ly = self.legend_xy
        obstacles.append(Rect(lx, ly, LEGEND_W, LEGEND_H))
        router = Router(self.W, self.H, obstacles, g=8, margin=12, bend=4.0, overlap=14.0, cross=3.0)

        def ports(p: Placed, col: str):
            r = p.rect
            yy = p.y + p.t.row_y(col)
            return [Port(r.x, yy, W, info="L"), Port(r.r, yy, E, info="R")]

        order = sorted(self.fks, key=lambda f: abs(self.placed[f.table].x - self.placed[f.ref].x)
                       + abs(self.placed[f.table].y - self.placed[f.ref].y))
        self.routes = []
        for f in order:
            src, dst = self.placed[f.table], self.placed[f.ref]
            pts, sp, gp, cost = router.route(ports(src, f.col), ports(dst, f.refcol), group=(f.ref, f.refcol))
            self.routes.append((f, pts, sp.info, gp.info))
        self.crossings = self._count_crossings()

    def _count_crossings(self):
        segs = []
        for i, (f, pts, *_r) in enumerate(self.routes):
            for a, b in zip(pts, pts[1:]):
                segs.append((i, f.ref, a, b))
        n = 0
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                (ia, ra, a1, a2), (ib, rb, b1, b2) = segs[i], segs[j]
                if ia == ib or ra == rb:
                    continue
                h1, h2 = a1[1] == a2[1], b1[1] == b2[1]
                if h1 == h2:
                    continue
                hs, vs = ((a1, a2), (b1, b2)) if h1 else ((b1, b2), (a1, a2))
                y = hs[0][1]
                x = vs[0][0]
                if min(hs[0][0], hs[1][0]) < x < max(hs[0][0], hs[1][0]) and min(vs[0][1], vs[1][1]) < y < max(vs[0][1], vs[1][1]):
                    n += 1
        return n

    # ------------------------------------------------------------ SVG
    def svg(self, theme: str) -> str:
        T = THEMES[theme]
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.W}" height="{self.H}" '
             f'viewBox="0 0 {self.W} {self.H}" font-family="{FONT}">',
             f'<style>{font_face_css([("Inter", 400, "normal"), ("Inter", 500, "normal"), ("Inter", 600, "normal")])}</style>']
        if T["dots"]:
            o.append(f'<defs><pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse">'
                     f'<circle cx="1" cy="1" r="1" fill="{T["dots"]}"/></pattern></defs>')
        o.append(f'<rect width="100%" height="100%" fill="{T["canvas"]}"/>')
        if T["dots"]:
            o.append('<rect width="100%" height="100%" fill="url(#dots)"/>')
        for a, r in self.area_rects.items():
            label = "Tipos enumerados" if a == "enums" else AREAS[a][0]
            o.append(f'<rect x="{r.x}" y="{r.y}" width="{r.w}" height="{r.h}" rx="12" fill="{T["area_fill"]}" '
                     f'stroke="{T["area_stroke"]}" stroke-width="1"/>')
            o.append(f'<text x="{r.x + 20}" y="{r.y + 28}" font-size="12" font-weight="600" letter-spacing="0.8" '
                     f'fill="{T["area_label"]}">{esc(label.upper())}</text>')
        for f, pts, *_ in self.routes:
            o.append(f'<path d="{rounded_path(pts[::-1], 6)}" fill="none" stroke="{T["edge"]}" stroke-width="1.25" '
                     f'stroke-dasharray="5 4"/>')
            for (x, y) in (pts[0], pts[-1]):
                o.append(f'<circle cx="{x}" cy="{y}" r="2.6" fill="{T["edge"]}"/>')
        for p in self.placed.values():
            o += self._svg_card(p, T)
        for e, x, y in self.enums.values():
            o += self._svg_enum(e, x, y, T)
        o += self._svg_legend(T)
        o.append("</svg>")
        return "\n".join(o)

    def _svg_icon(self, kind, x, y, color, size=13):
        s = size / 24
        paths = KEY_SVG if kind == "key" else LINK_SVG
        return (f'<g transform="translate({x},{y}) scale({s:.4f})" fill="none" stroke="{color}" stroke-width="2.2" '
                f'stroke-linecap="round" stroke-linejoin="round">{paths}</g>')

    def _svg_diamond(self, cx, cy, filled, color, r=4.2):
        pts = f"{cx},{cy - r} {cx + r},{cy} {cx},{cy + r} {cx - r},{cy}"
        return (f'<polygon points="{pts}" fill="{color if filled else "none"}" stroke="{color}" '
                f'stroke-width="1.2" stroke-linejoin="round"/>')

    def _svg_card(self, p: Placed, T):
        t, x, y = p.t, p.x, p.y
        o = [f'<g>']
        dash = ' stroke-dasharray="4 3"' if p.ghost else ""
        o.append(f'<rect x="{x}" y="{y}" width="{t.w}" height="{t.h}" rx="7" fill="{T["card"]}" '
                 f'stroke="{T["ghost_stroke"] if p.ghost else T["card_stroke"]}" stroke-width="1"{dash}/>')
        o.append(f'<path d="M{x},{y + HEADER_H} V{y + 7} Q{x},{y} {x + 7},{y} H{x + t.w - 7} Q{x + t.w},{y} '
                 f'{x + t.w},{y + 7} V{y + HEADER_H} Z" fill="{T["head"]}"/>')
        o.append(f'<line x1="{x}" y1="{y + HEADER_H}" x2="{x + t.w}" y2="{y + HEADER_H}" stroke="{T["card_stroke"]}"/>')
        o.append(f'<text x="{x + 14}" y="{y + 23}" font-size="{HEAD_PX}" font-weight="600" fill="{T["head_text"]}">'
                 f'{esc(t.name)}</text>')
        for i, c in enumerate(t.cols):
            ry = y + HEADER_H + ROW_H * i
            cy = ry + ROW_H / 2
            if i:
                o.append(f'<line x1="{x + 1}" y1="{ry}" x2="{x + t.w - 1}" y2="{ry}" stroke="{T["sep"]}"/>')
            if c.pk:
                o.append(self._svg_icon("key", x + 11, cy - 6.5, T["key"]))
            elif c.fk:
                o.append(self._svg_icon("link", x + 11, cy - 6.5, T["icon"]))
            o.append(self._svg_diamond(x + 34, cy, c.notnull, T["icon"]))
            o.append(f'<text x="{x + NAME_X}" y="{cy + 4.2}" font-size="{NAME_PX}" '
                     f'font-weight="{500 if c.pk else 400}" fill="{T["name"]}">{esc(c.name)}</text>')
            o.append(f'<text x="{x + t.w - 12}" y="{cy + 3.8}" font-size="{TYPE_PX}" text-anchor="end" '
                     f'fill="{T["type"]}">{esc(c.type)}</text>')
            if c.unique:
                bx = x + t.w - 12 - text_w(c.type, size=TYPE_PX) - 28
                o.append(f'<rect x="{bx:.1f}" y="{cy - 7}" width="22" height="14" rx="3" fill="none" '
                         f'stroke="{T["badge"]}" stroke-width="0.9"/>')
                o.append(f'<text x="{bx + 11:.1f}" y="{cy + 3}" font-size="8" font-weight="600" text-anchor="middle" '
                         f'fill="{T["badge"]}">UQ</text>')
        lines = getattr(t, "foot_lines", [])
        if lines:
            fy = y + HEADER_H + ROW_H * len(t.cols)
            o.append(f'<line x1="{x + 1}" y1="{fy}" x2="{x + t.w - 1}" y2="{fy}" stroke="{T["card_stroke"]}"/>')
            for j, ln in enumerate(lines):
                o.append(f'<text x="{x + 12}" y="{fy + 18 + FOOT_H * j}" font-size="{FOOT_PX}" '
                         f'font-style="normal" fill="{T["foot"]}" xml:space="preserve">{esc(ln)}</text>')
        o.append("</g>")
        return o

    def _svg_enum(self, e, x, y, T):
        o = [f'<rect x="{x}" y="{y}" width="{e.w}" height="{e.h}" rx="7" fill="{T["card"]}" stroke="{T["card_stroke"]}"/>',
             f'<path d="M{x},{y + HEADER_H} V{y + 7} Q{x},{y} {x + 7},{y} H{x + e.w - 7} Q{x + e.w},{y} '
             f'{x + e.w},{y + 7} V{y + HEADER_H} Z" fill="{T["head"]}"/>',
             f'<line x1="{x}" y1="{y + HEADER_H}" x2="{x + e.w}" y2="{y + HEADER_H}" stroke="{T["card_stroke"]}"/>',
             f'<text x="{x + 14}" y="{y + 23}" font-size="{HEAD_PX}" font-weight="600" fill="{T["head_text"]}">{esc(e.name)}</text>',
             f'<text x="{x + e.w - 12}" y="{y + 22}" font-size="9" font-weight="600" letter-spacing="0.8" '
             f'text-anchor="end" fill="{T["type"]}">ENUM</text>']
        per = -(-len(e.values) // e.ncols)
        for i, v in enumerate(e.values):
            cx = x + (i // per) * e.colw
            cy = y + HEADER_H + 4 + 22 * (i % per) + 11
            o.append(f'<circle cx="{cx + 16}" cy="{cy}" r="2" fill="{T["icon"]}"/>')
            o.append(f'<text x="{cx + 26}" y="{cy + 4}" font-size="{NAME_PX}" fill="{T["name"]}">{esc(v)}</text>')
        return o

    def _svg_legend(self, T):
        x, y = self.legend_xy
        o = [f'<rect x="{x}" y="{y}" width="{LEGEND_W}" height="{LEGEND_H}" rx="8" fill="{T["card"]}" stroke="{T["card_stroke"]}"/>']
        items = legend_items()
        for i, (kind, label) in enumerate(items):
            ix = x + 16 + (i % 3) * 196
            iy = y + 22 + (i // 3) * 26
            o.append(self._legend_icon(kind, ix, iy, T))
            o.append(f'<text x="{ix + 24}" y="{iy + 4}" font-size="11" fill="{T["legend_text"]}">{esc(label)}</text>')
        return o

    def _legend_icon(self, kind, ix, iy, T):
        if kind in ("key", "link"):
            return self._svg_icon(kind, ix + 1, iy - 6.5, T["key"] if kind == "key" else T["icon"])
        if kind == "nn":
            return self._svg_diamond(ix + 8, iy, True, T["icon"])
        if kind == "null":
            return self._svg_diamond(ix + 8, iy, False, T["icon"])
        if kind == "uq":
            return (f'<rect x="{ix - 2}" y="{iy - 7}" width="22" height="14" rx="3" fill="none" stroke="{T["badge"]}" stroke-width="0.9"/>'
                    f'<text x="{ix + 9}" y="{iy + 3}" font-size="8" font-weight="600" text-anchor="middle" fill="{T["badge"]}">UQ</text>')
        if kind == "edge":
            return (f'<line x1="{ix - 2}" y1="{iy}" x2="{ix + 18}" y2="{iy}" stroke="{T["edge"]}" stroke-width="1.25" stroke-dasharray="5 4"/>'
                    f'<circle cx="{ix - 2}" cy="{iy}" r="2.6" fill="{T["edge"]}"/><circle cx="{ix + 18}" cy="{iy}" r="2.6" fill="{T["edge"]}"/>')
        raise KeyError(kind)

    # ------------------------------------------------------------ draw.io
    def dio(self, theme: str) -> DioPage:
        T = THEMES[theme]
        pg = DioPage(self.name, self.W, self.H, background=T["canvas"])
        F = f"fontFamily={DIO_FONT};"
        for a, r in self.area_rects.items():
            label = "Tipos enumerados" if a == "enums" else AREAS[a][0]
            pg.vertex(label.upper(), f"rounded=1;arcSize=12;absoluteArcSize=1;whiteSpace=wrap;html=1;fillColor={T['area_fill']};"
                      f"strokeColor={T['area_stroke']};verticalAlign=top;align=left;spacingLeft=16;spacingTop=10;"
                      f"fontSize=12;fontStyle=1;fontColor={T['area_label']};{F}", r.x, r.y, r.w, r.h)
        rowid = {}
        card_ids = {}
        for p in self.placed.values():
            rowid.update(self._dio_card(pg, p, T, F, card_ids))
        for f, pts, si, gi in self.routes:
            src = rowid[(f.table, f.col)]
            dst = rowid[(f.ref, f.refcol)]
            style = (f"endArrow=oval;startArrow=oval;endFill=1;startFill=1;endSize=5;startSize=5;html=1;rounded=1;"
                     f"dashed=1;dashPattern=5 4;strokeWidth=1.25;strokeColor={T['edge']};edgeStyle=none;"
                     f"exitX={0 if si == 'L' else 1};exitY=0.5;exitDx=0;exitDy=0;exitPerimeter=0;"
                     f"entryX={0 if gi == 'L' else 1};entryY=0.5;entryDx=0;entryDy=0;entryPerimeter=0;")
            pg.edge(style, src, dst, pts[1:-1])
        for e, x, y in self.enums.values():
            self._dio_enum(pg, e, x, y, T, F)
        self._dio_legend(pg, T, F)
        return pg

    def _dio_card(self, pg, p: Placed, T, F, card_ids):
        t = p.t
        ids = {}
        dash = "dashed=1;" if p.ghost else ""
        cid = pg.vertex("", f"rounded=1;arcSize=7;absoluteArcSize=1;html=1;container=1;collapsible=0;recursiveResize=0;"
                        f"fillColor={T['card']};strokeColor={T['ghost_stroke'] if p.ghost else T['card_stroke']};{dash}",
                        p.x, p.y, t.w, t.h)
        card_ids[t.name] = cid
        pg.vertex(t.name, f"rounded=1;arcSize=7;absoluteArcSize=1;html=1;fillColor={T['head']};strokeColor=none;"
                  f"align=left;spacingLeft=14;fontSize={HEAD_PX};fontStyle=1;fontColor={T['head_text']};{F}"
                  f"connectable=0;movable=0;", 0, 0, t.w, HEADER_H, parent=cid)
        pg.vertex("", f"line;strokeColor={T['card_stroke']};html=1;connectable=0;movable=0;", 0, HEADER_H - 0.5, t.w, 1, parent=cid)
        key_img = svg_data_uri(icon_svg(KEY_SVG, T["key"]))
        link_img = svg_data_uri(icon_svg(LINK_SVG, T["icon"]))
        for i, c in enumerate(t.cols):
            ry = HEADER_H + ROW_H * i
            if i:
                pg.vertex("", f"line;strokeColor={T['sep']};html=1;connectable=0;movable=0;", 1, ry - 0.5, t.w - 2, 1, parent=cid)
            rid = pg.vertex(c.name, f"text;html=1;align=left;verticalAlign=middle;spacingLeft={NAME_X - 2};"
                            f"fontSize={NAME_PX};fontColor={T['name']};{F}fontStyle={0};strokeColor=none;fillColor=none;"
                            f"movable=0;resizable=0;", 0, ry, t.w, ROW_H, parent=cid)
            ids[(t.name, c.name)] = rid
            pg.vertex(c.type, f"text;html=1;align=right;verticalAlign=middle;spacingRight=10;fontSize={TYPE_PX};"
                      f"fontColor={T['type']};{F}strokeColor=none;fillColor=none;connectable=0;movable=0;",
                      t.w - 150, ry, 150, ROW_H, parent=cid)
            if c.pk or c.fk:
                pg.vertex("", f"shape=image;image={key_img if c.pk else link_img};imageAspect=0;connectable=0;movable=0;",
                          11, ry + ROW_H / 2 - 6.5, 13, 13, parent=cid)
            pg.vertex("", f"rhombus;html=1;fillColor={T['icon'] if c.notnull else 'none'};strokeColor={T['icon']};"
                      f"strokeWidth=1.2;connectable=0;movable=0;", 30, ry + ROW_H / 2 - 4.2, 8.4, 8.4, parent=cid)
            if c.unique:
                bx = t.w - 12 - text_w(c.type, size=TYPE_PX) - 28
                pg.vertex("UQ", f"rounded=1;arcSize=3;absoluteArcSize=1;html=1;fillColor=none;strokeColor={T['badge']};"
                          f"fontSize=8;fontStyle=1;fontColor={T['badge']};{F}connectable=0;movable=0;",
                          bx, ry + ROW_H / 2 - 7, 22, 14, parent=cid)
        lines = getattr(t, "foot_lines", [])
        if lines:
            fy = HEADER_H + ROW_H * len(t.cols)
            pg.vertex("", f"line;strokeColor={T['card_stroke']};html=1;connectable=0;movable=0;", 1, fy - 0.5, t.w - 2, 1, parent=cid)
            for j, ln in enumerate(lines):
                pg.vertex(ln.replace("    ", "    "), f"text;html=1;align=left;verticalAlign=middle;spacingLeft=10;fontSize={FOOT_PX};"
                          f"fontColor={T['foot']};{F}strokeColor=none;fillColor=none;connectable=0;movable=0;",
                          0, fy + 4 + FOOT_H * j, t.w, FOOT_H, parent=cid)
        return ids

    def _dio_enum(self, pg, e, x, y, T, F):
        cid = pg.vertex("", f"rounded=1;arcSize=7;absoluteArcSize=1;html=1;container=1;collapsible=0;recursiveResize=0;"
                        f"fillColor={T['card']};strokeColor={T['card_stroke']};", x, y, e.w, e.h)
        pg.vertex(e.name, f"rounded=1;arcSize=7;absoluteArcSize=1;html=1;fillColor={T['head']};strokeColor=none;align=left;"
                  f"spacingLeft=14;fontSize={HEAD_PX};fontStyle=1;fontColor={T['head_text']};{F}connectable=0;movable=0;",
                  0, 0, e.w, HEADER_H, parent=cid)
        pg.vertex("ENUM", f"text;html=1;align=right;spacingRight=12;fontSize=9;fontStyle=1;fontColor={T['type']};{F}"
                  f"strokeColor=none;fillColor=none;connectable=0;movable=0;", e.w - 80, 0, 80, HEADER_H, parent=cid)
        pg.vertex("", f"line;strokeColor={T['card_stroke']};html=1;connectable=0;movable=0;", 0, HEADER_H - 0.5, e.w, 1, parent=cid)
        per = -(-len(e.values) // e.ncols)
        for i, v in enumerate(e.values):
            cx = (i // per) * e.colw
            cy = HEADER_H + 4 + 22 * (i % per)
            pg.vertex("", f"ellipse;fillColor={T['icon']};strokeColor=none;connectable=0;movable=0;", cx + 14, cy + 9, 4, 4, parent=cid)
            pg.vertex(v, f"text;html=1;align=left;verticalAlign=middle;spacingLeft=24;fontSize={NAME_PX};fontColor={T['name']};{F}"
                      f"strokeColor=none;fillColor=none;connectable=0;movable=0;", cx, cy, e.colw, 22, parent=cid)

    def _dio_legend(self, pg, T, F):
        x, y = self.legend_xy
        cid = pg.vertex("", f"rounded=1;arcSize=8;absoluteArcSize=1;html=1;container=1;collapsible=0;fillColor={T['card']};"
                        f"strokeColor={T['card_stroke']};", x, y, LEGEND_W, LEGEND_H)
        key_img = svg_data_uri(icon_svg(KEY_SVG, T["key"]))
        link_img = svg_data_uri(icon_svg(LINK_SVG, T["icon"]))
        for i, (kind, label) in enumerate(legend_items()):
            ix = 16 + (i % 3) * 196
            iy = 22 + (i // 3) * 26
            if kind in ("key", "link"):
                pg.vertex("", f"shape=image;image={key_img if kind == 'key' else link_img};connectable=0;", ix + 1, iy - 6.5, 13, 13, parent=cid)
            elif kind in ("nn", "null"):
                pg.vertex("", f"rhombus;fillColor={T['icon'] if kind == 'nn' else 'none'};strokeColor={T['icon']};strokeWidth=1.2;connectable=0;",
                          ix + 3.8, iy - 4.2, 8.4, 8.4, parent=cid)
            elif kind == "uq":
                pg.vertex("UQ", f"rounded=1;arcSize=3;absoluteArcSize=1;html=1;fillColor=none;strokeColor={T['badge']};fontSize=8;"
                          f"fontStyle=1;fontColor={T['badge']};{F}connectable=0;", ix - 2, iy - 7, 22, 14, parent=cid)
            elif kind == "edge":
                pg.edge(f"endArrow=oval;startArrow=oval;endFill=1;startFill=1;endSize=5;startSize=5;html=1;dashed=1;dashPattern=5 4;"
                        f"strokeWidth=1.25;strokeColor={T['edge']};", None, None, [], parent=cid,
                        src_pt=(ix - 2, iy), tgt_pt=(ix + 18, iy))
            pg.vertex(label, f"text;html=1;align=left;verticalAlign=middle;fontSize=11;fontColor={T['legend_text']};{F}"
                      f"strokeColor=none;fillColor=none;connectable=0;", ix + 22, iy - 9, 172, 18, parent=cid)


LEGEND_W, LEGEND_H = 608, 72


def legend_items():
    return [("key", "Clave primaria"), ("link", "Clave foránea"), ("uq", "Valor único (UNIQUE)"),
            ("nn", "NOT NULL"), ("null", "Admite NULL"), ("edge", "De la FK a la PK que referencia")]
