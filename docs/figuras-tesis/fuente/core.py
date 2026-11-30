"""Shared drawing core: text metrics, orthogonal router, SVG and draw.io writers."""

from __future__ import annotations

import base64
import heapq
import html
import os
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from PIL import ImageFont

FONTS = Path(os.environ["FIG_FONTS"])
_font_cache: dict = {}


def font(family: str, weight: int, size: float):
    key = (family, weight, size)
    if key not in _font_cache:
        name = {"Inter": f"inter-{weight}.ttf", "Arimo": f"arimo-{weight}.ttf"}[family]
        _font_cache[key] = ImageFont.truetype(str(FONTS / name), size=round(size * 10))
    return _font_cache[key]


def text_w(s: str, family="Inter", weight=400, size=12.0) -> float:
    return font(family, weight, size).getlength(s) / 10


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def snap(v: float, g: int = 8) -> int:
    return int(-(-v // g) * g)


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def r(self):
        return self.x + self.w

    @property
    def b(self):
        return self.y + self.h


# ---------------------------------------------------------------- router
E, S, W, N = 0, 1, 2, 3
DX = {E: (1, 0), S: (0, 1), W: (-1, 0), N: (0, -1)}


@dataclass
class Port:
    x: float  # point on the box side
    y: float
    out: int  # direction leaving the box
    cost: float = 0.0
    info: object = None


class Router:
    """Grid A* with bend, overlap and crossing penalties; edges of the same group may share."""

    def __init__(self, width, height, obstacles, g=8, margin=12, bend=5.0, overlap=12.0, cross=3.0):
        self.g, self.margin = g, margin
        self.nx, self.ny = int(width // g) + 2, int(height // g) + 2
        self.blocked = bytearray(self.nx * self.ny)
        for r in obstacles:
            x0 = max(0, int((r.x - margin) // g) + 1)
            x1 = min(self.nx - 1, int((r.r + margin) // g))
            y0 = max(0, int((r.y - margin) // g) + 1)
            y1 = min(self.ny - 1, int((r.b + margin) // g))
            for yy in range(y0, y1 + 1):
                for xx in range(x0, x1 + 1):
                    if r.x - margin < xx * g < r.r + margin and r.y - margin < yy * g < r.b + margin:
                        self.blocked[yy * self.nx + xx] = 1
        self.hocc: dict[int, set] = {}
        self.vocc: dict[int, set] = {}
        self.bend, self.overlap, self.cross = bend, overlap, cross

    def _node(self, p: Port, stub: int):
        dx, dy = DX[p.out]
        return int(round(p.x / self.g)) + dx * stub, int(round(p.y / self.g)) + dy * stub

    def route(self, starts: list[Port], goals: list[Port], group, stub=2):
        nx = self.nx
        gnodes = {}
        for gp in goals:
            gx, gy = self._node(gp, stub)
            gnodes[(gx, gy)] = gp
        gl = list(gnodes)
        minx = min(p[0] for p in gl); maxx = max(p[0] for p in gl)
        miny = min(p[1] for p in gl); maxy = max(p[1] for p in gl)

        def h(x, y):
            return max(minx - x, 0, x - maxx) + max(miny - y, 0, y - maxy)

        import itertools
        tick = itertools.count()
        best = {}
        heap = []
        prev = {}
        for sp in starts:
            sx, sy = self._node(sp, stub)
            st = (sx, sy, sp.out)
            c = sp.cost
            if best.get(st, 1e18) > c:
                best[st] = c
                prev[st] = ("start", sp)
                heapq.heappush(heap, (c + h(sx, sy), c, next(tick), st))
        found = None
        while heap:
            f, c, _, st = heapq.heappop(heap)
            if c > best.get(st, 1e18):
                continue
            if st[0] == "goal":
                found = st
                break
            x, y, d = st
            if (x, y) in gnodes:
                gp = gnodes[(x, y)]
                arrive = (gp.out + 2) % 4
                extra = gp.cost + (0 if d == arrive else self.bend * (2 if d == gp.out else 1))
                key = ("goal", x, y)
                if best.get(key, 1e18) > c + extra:
                    best[key] = c + extra
                    prev[key] = st
                    heapq.heappush(heap, (c + extra, c + extra, next(tick), key))
            for nd in (E, S, W, N):
                if nd == (d + 2) % 4:
                    continue
                ddx, ddy = DX[nd]
                xx, yy = x + ddx, y + ddy
                if not (0 <= xx < nx and 0 <= yy < self.ny):
                    continue
                idx = yy * nx + xx
                if self.blocked[idx] and (xx, yy) not in gnodes:
                    continue
                cost = 1.0
                if nd != d:
                    cost += self.bend
                same, perp = (self.hocc, self.vocc) if nd in (E, W) else (self.vocc, self.hocc)
                s = same.get(idx)
                if s and (s - {group}):
                    cost += self.overlap
                p_ = perp.get(idx)
                if p_ and (p_ - {group}):
                    cost += self.cross
                nst = (xx, yy, nd)
                nc = c + cost
                if nc < best.get(nst, 1e18):
                    best[nst] = nc
                    prev[nst] = st
                    heapq.heappush(heap, (nc + h(xx, yy), nc, next(tick), nst))
        if not found:
            raise RuntimeError(f"no route for {group}")
        # rebuild
        _, gx, gy = found
        gp = gnodes[(gx, gy)]
        st = prev[found]
        nodes = []
        while True:
            nodes.append(st)
            pv = prev[st]
            if pv[0] == "start":
                sp = pv[1]
                break
            st = pv
        nodes.reverse()
        g = self.g
        pts = [(sp.x, sp.y)]
        for (x, y, d) in nodes:
            pts.append((x * g, y * g))
        pts.append((gp.x, gp.y))
        # fix first/last stub so they stay perpendicular to the side
        for i, (x, y, d) in enumerate(nodes):
            idx = y * nx + x
            (self.hocc if d in (E, W) else self.vocc).setdefault(idx, set()).add(group)
            if i + 1 < len(nodes) and nodes[i + 1][2] != d:
                nd = nodes[i + 1][2]
                (self.hocc if nd in (E, W) else self.vocc).setdefault(idx, set()).add(group)
        return simplify(pts), sp, gp, best[found]


def simplify(pts):
    res = []
    for p in pts:
        if res and abs(res[-1][0] - p[0]) < 1e-6 and abs(res[-1][1] - p[1]) < 1e-6:
            continue
        res.append(p)
    changed = True
    while changed:
        changed = False
        for i in range(1, len(res) - 1):
            a, b, c = res[i - 1], res[i], res[i + 1]
            if (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1]):
                del res[i]
                changed = True
                break
    return res


def rounded_path(pts, r=6.0):
    if len(pts) < 2:
        return ""
    d = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        (ax, ay), (bx, by), (cx, cy) = pts[i - 1], pts[i], pts[i + 1]
        l1 = abs(bx - ax) + abs(by - ay)
        l2 = abs(cx - bx) + abs(cy - by)
        rr = min(r, l1 / 2, l2 / 2)
        ux, uy = ((bx - ax) / l1, (by - ay) / l1) if l1 else (0, 0)
        vx, vy = ((cx - bx) / l2, (cy - by) / l2) if l2 else (0, 0)
        d.append(f"L{bx - ux * rr:.1f},{by - uy * rr:.1f}")
        d.append(f"Q{bx:.1f},{by:.1f} {bx + vx * rr:.1f},{by + vy * rr:.1f}")
    d.append(f"L{pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    return " ".join(d)


# ---------------------------------------------------------------- draw.io
@dataclass
class DioPage:
    name: str
    width: float
    height: float
    background: str | None = None
    cells: list[str] = field(default_factory=list)
    _n: int = 0

    def nid(self, prefix="c"):
        self._n += 1
        return f"{prefix}{self._n}"

    def vertex(self, value, style, x, y, w, h, parent="1", cid=None):
        cid = cid or self.nid()
        self.cells.append(
            f'<mxCell id="{cid}" value="{esc(value)}" style="{esc(style)}" vertex="1" parent="{parent}">'
            f'<mxGeometry x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" as="geometry"/></mxCell>'
        )
        return cid

    def edge(self, style, source, target, points, value="", parent="1", src_pt=None, tgt_pt=None, cid=None):
        cid = cid or self.nid("e")
        pts = "".join(f'<mxPoint x="{x:.1f}" y="{y:.1f}"/>' for x, y in points)
        extra = ""
        if src_pt:
            extra += f'<mxPoint x="{src_pt[0]:.1f}" y="{src_pt[1]:.1f}" as="sourcePoint"/>'
        if tgt_pt:
            extra += f'<mxPoint x="{tgt_pt[0]:.1f}" y="{tgt_pt[1]:.1f}" as="targetPoint"/>'
        s = f' source="{source}"' if source else ""
        t = f' target="{target}"' if target else ""
        self.cells.append(
            f'<mxCell id="{cid}" value="{esc(value)}" style="{esc(style)}" edge="1" parent="{parent}"{s}{t}>'
            f'<mxGeometry relative="1" as="geometry">{extra}<Array as="points">{pts}</Array></mxGeometry></mxCell>'
        )
        return cid

    def xml(self, idx):
        bg = f' background="{self.background}"' if self.background else ""
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(self.cells)
        return (
            f'<diagram id="p{idx}" name="{esc(self.name)}"><mxGraphModel dx="0" dy="0" grid="0" gridSize="8" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1" '
            f'pageWidth="{self.width:.0f}" pageHeight="{self.height:.0f}" math="0" shadow="0"{bg}>'
            f"<root>{body}</root></mxGraphModel></diagram>"
        )


def write_drawio(path: Path, pages: list[DioPage]):
    body = "".join(p.xml(i) for i, p in enumerate(pages))
    path.write_text(
        f'<mxfile host="risqit-figuras" agent="generar.py" version="24.7.17" type="device">{body}</mxfile>\n',
        encoding="utf-8",
    )


def svg_data_uri(svg: str) -> str:
    return "data:image/svg+xml," + base64.b64encode(svg.encode()).decode()


def font_face_css(families: list[tuple[str, int, str]]) -> str:
    """Embed the fonts so the SVG renders the same anywhere."""
    out = []
    for fam, weight, style in families:
        name = {"Inter": f"inter-{weight}.ttf", "Arimo": f"arimo-{weight}{'-italic' if style == 'italic' else ''}.ttf"}[fam]
        data = base64.b64encode((FONTS / name).read_bytes()).decode()
        out.append(
            f"@font-face{{font-family:'{fam}';font-weight:{weight};font-style:{style};"
            f"src:url(data:font/ttf;base64,{data}) format('truetype');}}"
        )
    return "".join(out)


def export_png(svg_path: Path, png_path: Path, width_px: int):
    import cairosvg

    cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), output_width=width_px, dpi=300)
    # stamp 300 dpi in the PNG so word processors size it for print
    from PIL import Image

    im = Image.open(png_path)
    im.save(png_path, dpi=(300, 300), optimize=True)
