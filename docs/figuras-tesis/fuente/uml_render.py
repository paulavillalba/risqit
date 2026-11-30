"""Classic draw.io UML class diagram: SVG and draw.io from one geometry."""

from __future__ import annotations

from core import DioPage, Port, Rect, Router, E, N, S, W, DX, esc, font_face_css, snap, text_w
from uml_model import FAM, HEAD_H, LINE_H, PAD, PX, Rel, UClass, UEnum

FONT = "Arimo, Helvetica, Arial, sans-serif"
INK = "#000000"
PKG_FILL = "#fbfbfb"
PKG_STROKE = "#9a9a9a"

PACKAGES = {
    "acceso": "Acceso y auditoría",
    "modelos": "Modelos y clasificación",
    "alertas": "Alertas",
    "laboratorio": "Laboratorio",
    "sistema": "Sistema",
    "compartidas": "Enumeraciones compartidas",
}
CLASS_PKG = {
    "Perfil": "acceso", "Permiso": "acceso", "PerfilPermiso": "acceso", "Usuario": "acceso",
    "Sesion": "acceso", "RegistroEvento": "acceso",
    "Modelo": "modelos", "MetricaModelo": "modelos", "Solicitud": "modelos", "Clasificacion": "modelos",
    "Alerta": "alertas", "ComentarioAlerta": "alertas", "Retroalimentacion": "alertas",
    "ConjuntoDatos": "laboratorio", "ClaseConjunto": "laboratorio", "Entrenamiento": "laboratorio",
    "ModeloEntrenado": "laboratorio", "ClasificacionConjunto": "laboratorio",
    "Configuracion": "sistema", "Trabajador": "sistema",
    "enumTipoEvento": "acceso", "enumTarea": "modelos", "enumAlcanceMetrica": "modelos", "enumMetrica": "modelos",
    "enumOrigenFlujo": "modelos", "enumEstadoAlerta": "alertas", "enumOrigenRetroalimentacion": "alertas",
    "enumPropositoConjunto": "laboratorio", "enumMotivoEliminacion": "laboratorio",
    "enumClaveConfiguracion": "sistema", "enumTipoTrabajador": "sistema",
    "enumClase": "compartidas", "enumTipoModelo": "compartidas", "enumEstadoTrabajo": "compartidas",
}


class Box:
    def __init__(self, name, kind, obj, x, y, ghost=False, ghost_pkg=""):
        self.name, self.kind, self.obj, self.x, self.y, self.ghost = name, kind, obj, x, y, ghost
        self.ghost_pkg = ghost_pkg
        if ghost:
            self.w = snap(max(text_w(name, FAM, 700, PX + 1), text_w(f"(paquete {ghost_pkg})", FAM, 400, 10)) + 32)
            self.h = 48
        else:
            self.w, self.h = obj.w, obj.h

    @property
    def rect(self):
        return Rect(self.x, self.y, self.w, self.h)


class UMLPage:
    def __init__(self, name, classes, enums, rels, layout, size, packages=None, legend_xy=(0, 0)):
        self.name = name
        self.W, self.H = size
        self.pk = packages or list(PACKAGES)
        self.boxes: dict[str, Box] = {}
        for n, (x, y) in layout.items():
            if n in classes:
                ghost = CLASS_PKG[n] not in self.pk
                self.boxes[n] = Box(n, "class", classes[n], x, y, ghost, PACKAGES[CLASS_PKG[n]])
            else:
                self.boxes[n] = Box(n, "enum", enums[n], x, y)
        self.legend_xy = legend_xy
        self.rels = [r for r in rels if r.a in self.boxes and r.b in self.boxes
                     and not (self.boxes[r.a].ghost and self.boxes[r.b].ghost)
                     and not (r.kind == "dependency" and self.boxes[r.a].ghost)]
        self.pkg_rects = {}
        for p in self.pk:
            mem = [b for b in self.boxes.values() if CLASS_PKG[b.name] == p and not b.ghost]
            if not mem:
                continue
            x0 = min(b.x for b in mem) - 24
            y0 = min(b.y for b in mem) - 56
            x1 = max(b.x + b.w for b in mem) + 24
            y1 = max(b.y + b.h for b in mem) + 24
            self.pkg_rects[p] = Rect(x0, y0, x1 - x0, y1 - y0)
        rects = list(self.pkg_rects.values()) + [b.rect for b in self.boxes.values()]
        bottom = max(r.b for r in rects)
        right = max(r.r for r in rects)
        self.legend_xy = (64, snap(bottom + 32))
        self.W = snap(max(right + 48, 64 + LEGEND_W + 48))
        self.H = snap(self.legend_xy[1] + LEGEND_H + 48)
        self._route()

    # ------------------------------------------------------------ routing
    def _ports(self, b: Box, used, group, avoid_side=None):
        r = b.rect
        out = []
        cx, cy = r.x + r.w / 2, r.y + r.h / 2
        for side in (N, S, E, W):
            if side in (N, S):
                y = r.y if side == N else r.b
                xs = range(int(r.x) + 16, int(r.r) - 15, 8)
                cand = [(x, y) for x in xs]
                L = r.w
            else:
                x = r.x if side == W else r.r
                ys = range(int(r.y) + 16, int(r.b) - 15, 8)
                cand = [(x, y) for y in ys]
                L = r.h
            for (x, y) in cand:
                c = 6 * abs((x - cx) if side in (N, S) else (y - cy)) / max(L, 1)
                u = used.get((x, y))
                if u is not None and u != group:
                    continue
                if u is None:
                    # keep 24 px between distinct ports on the same box
                    if any(abs(px - x) + abs(py - y) < 24 and g != group for (px, py), g in used.items()):
                        continue
                out.append(Port(x, y, side, cost=c, info=(b.name, side)))
        return out

    def _route(self):
        obstacles = [b.rect for b in self.boxes.values()]
        lx, ly = self.legend_xy
        obstacles.append(Rect(lx, ly, LEGEND_W, LEGEND_H))
        router = Router(self.W, self.H, obstacles, g=8, margin=12, bend=4.0, overlap=16.0, cross=3.0)
        used: dict[tuple, object] = {}
        self.routes = []

        def dist(r):
            a, b = self.boxes[r.a], self.boxes[r.b]
            return abs(a.x - b.x) + abs(a.y - b.y)

        prio = {"assoc_class": 0, "composition": 1, "aggregation": 1, "association": 2, "dependency": 3}
        for r in sorted(self.rels, key=lambda r: (prio[r.kind], dist(r))):
            group = ("dep", r.b) if r.kind == "dependency" else (r.a, r.b)
            a_group = ("dep_src", r.a, r.b) if r.kind == "dependency" else group
            starts = self._ports(self.boxes[r.a], used, a_group)
            goals = self._ports(self.boxes[r.b], used, group)
            pts, sp, gp, _ = router.route(starts, goals, group=group)
            used[(sp.x, sp.y)] = a_group
            used[(gp.x, gp.y)] = group
            self.routes.append((r, pts, sp, gp))
        # association class link: from the middle of the Perfil-Permiso line to PerfilPermiso
        self.ac_links = []
        for r, pts, sp, gp in self.routes:
            if r.kind == "assoc_class" and r.note in self.boxes:
                segs = sorted(zip(pts, pts[1:]), key=lambda s: -(abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1])))
                (a, b) = segs[0]
                m = (snap((a[0] + b[0]) / 2), snap((a[1] + b[1]) / 2))
                box = self.boxes[r.note]
                horizontal = a[1] == b[1]
                if horizontal:
                    out = S if box.y > m[1] else N
                else:
                    out = E if box.x > m[0] else W
                start = Port(m[0], m[1], out)
                goals = self._ports(box, used, "ac")
                lp, _, gp2, _ = router.route([start], goals, group="ac", stub=1)
                self.ac_links.append((lp, r))

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _mult_pos(p: Port, offset_along=10, diamond=False):
        """Anchor for a multiplicity label next to a port; returns x, y, text-anchor."""
        along = offset_along + (16 if diamond else 0)
        dx, dy = DX[p.out]
        if p.out in (E, W):
            x = p.x + dx * along
            return x, p.y - 6, "start" if p.out == E else "end"
        return p.x + 6, p.y + dy * along + (10 if p.out == S else -2), "start"

    # ------------------------------------------------------------ SVG
    def svg(self) -> str:
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.W}" height="{self.H}" viewBox="0 0 {self.W} {self.H}" '
             f'font-family="{FONT}" font-size="{PX}">',
             f'<style>{font_face_css([("Arimo", 400, "normal"), ("Arimo", 700, "normal"), ("Arimo", 400, "italic")])}</style>',
             f'<rect width="100%" height="100%" fill="#ffffff"/>']
        for p, r in self.pkg_rects.items():
            label = PACKAGES[p]
            tw = snap(text_w(label, FAM, 700, PX) + 24)
            o.append(f'<path d="M{r.x},{r.y} H{r.x + tw} V{r.y + 24} H{r.r} V{r.b} H{r.x} Z" fill="{PKG_FILL}" stroke="{PKG_STROKE}"/>')
            o.append(f'<line x1="{r.x}" y1="{r.y + 24}" x2="{r.x + tw}" y2="{r.y + 24}" stroke="{PKG_STROKE}"/>')
            o.append(f'<text x="{r.x + 12}" y="{r.y + 16.5}" font-weight="700" fill="#333">{esc(label)}</text>')
        for r, pts, sp, gp in self.routes:
            o += self._svg_rel(r, pts, sp, gp)
        for lp, r in self.ac_links:
            d = " ".join(("M" if i == 0 else "L") + f"{x},{y}" for i, (x, y) in enumerate(lp))
            o.append(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="1" stroke-dasharray="6 4"/>')
        for b in self.boxes.values():
            o += self._svg_box(b)
        o += self._svg_legend()
        o.append("</svg>")
        return "\n".join(o)

    def _svg_rel(self, r: Rel, pts, sp, gp):
        d = " ".join(("M" if i == 0 else "L") + f"{x},{y}" for i, (x, y) in enumerate(pts))
        dash = ' stroke-dasharray="6 4"' if r.kind == "dependency" else ""
        o = [f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="1"{dash}/>']
        if r.kind in ("composition", "aggregation"):
            o.append(self._diamond(sp, filled=r.kind == "composition"))
        if r.kind == "dependency":
            o.append(self._open_arrow(gp))
        if r.kind != "dependency":
            for p, m, dia in ((sp, r.mult_a, r.kind in ("composition", "aggregation")), (gp, r.mult_b, False)):
                x, y, anc = self._mult_pos(p, diamond=dia)
                o.append(f'<text x="{x}" y="{y}" font-size="11" text-anchor="{anc}">{esc(m)}</text>')
        return o

    @staticmethod
    def _diamond(p: Port, filled):
        dx, dy = DX[p.out]
        L, Wd = 16, 5
        tip = (p.x, p.y)
        mid = (p.x + dx * L / 2, p.y + dy * L / 2)
        end = (p.x + dx * L, p.y + dy * L)
        s1 = (mid[0] - dy * Wd, mid[1] + dx * Wd)
        s2 = (mid[0] + dy * Wd, mid[1] - dx * Wd)
        pts = " ".join(f"{x},{y}" for x, y in (tip, s1, end, s2))
        return f'<polygon points="{pts}" fill="{INK if filled else "#ffffff"}" stroke="{INK}" stroke-width="1"/>'

    @staticmethod
    def _open_arrow(p: Port):
        dx, dy = DX[p.out]
        L, Wd = 10, 5
        a = (p.x + dx * L - dy * Wd, p.y + dy * L + dx * Wd)
        b = (p.x + dx * L + dy * Wd, p.y + dy * L - dx * Wd)
        return f'<path d="M{a[0]},{a[1]} L{p.x},{p.y} L{b[0]},{b[1]}" fill="none" stroke="{INK}" stroke-width="1"/>'

    def _svg_box(self, b: Box):
        x, y, w, h = b.x, b.y, b.w, b.h
        if b.ghost:
            return [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#ffffff" stroke="{INK}" stroke-dasharray="4 3"/>',
                    f'<text x="{x + w / 2}" y="{y + 20}" text-anchor="middle" font-weight="700" font-size="{PX + 1}">{esc(b.name)}</text>',
                    f'<text x="{x + w / 2}" y="{y + 37}" text-anchor="middle" font-size="10" fill="#555">(paquete {esc(b.ghost_pkg)})</text>']
        o = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#ffffff" stroke="{INK}"/>']
        if b.kind == "class":
            c: UClass = b.obj
            o.append(f'<text x="{x + w / 2}" y="{y + 18.5}" text-anchor="middle" font-weight="700" font-size="{PX + 1}">{esc(c.name)}</text>')
            o.append(f'<line x1="{x}" y1="{y + HEAD_H}" x2="{x + w}" y2="{y + HEAD_H}" stroke="{INK}"/>')
            for i, a in enumerate(c.attrs):
                o.append(f'<text x="{x + PAD + 2}" y="{y + HEAD_H + PAD + 13 + LINE_H * i}">{esc(a)}</text>')
            oy = y + HEAD_H + c.attr_h
            o.append(f'<line x1="{x}" y1="{oy}" x2="{x + w}" y2="{oy}" stroke="{INK}"/>')
            for i, m in enumerate(c.ops):
                o.append(f'<text x="{x + PAD + 2}" y="{oy + PAD + 13 + LINE_H * i}">{esc(m)}</text>')
        else:
            e: UEnum = b.obj
            o.append(f'<text x="{x + w / 2}" y="{y + 16}" text-anchor="middle" font-size="11">«enumeration»</text>')
            o.append(f'<text x="{x + w / 2}" y="{y + 31}" text-anchor="middle" font-weight="700" font-size="{PX + 1}">{esc(e.name)}</text>')
            o.append(f'<line x1="{x}" y1="{y + 40}" x2="{x + w}" y2="{y + 40}" stroke="{INK}"/>')
            per = -(-len(e.values) // e.ncols)
            for i, v in enumerate(e.values):
                cx = x + (i // per) * e.colw
                o.append(f'<text x="{cx + PAD + 2}" y="{y + 40 + PAD + 13 + LINE_H * (i % per)}">{esc(v)}</text>')
        return o

    def _svg_legend(self):
        x, y = self.legend_xy
        o = [f'<rect x="{x}" y="{y}" width="{LEGEND_W}" height="{LEGEND_H}" fill="#ffffff" stroke="{PKG_STROKE}"/>']
        for i, (kind, label) in enumerate(LEGEND):
            ix = x + 16 + (i % 2) * 400
            iy = y + 22 + (i // 2) * 24
            x2 = ix + 56
            if kind == "dependency":
                o.append(f'<line x1="{ix}" y1="{iy}" x2="{x2}" y2="{iy}" stroke="{INK}" stroke-dasharray="6 4"/>')
                o.append(self._open_arrow(Port(x2, iy, W)))
            elif kind == "assoc_class":
                o.append(f'<line x1="{ix}" y1="{iy - 4}" x2="{x2}" y2="{iy - 4}" stroke="{INK}"/>')
                o.append(f'<line x1="{(ix + x2) / 2}" y1="{iy - 4}" x2="{(ix + x2) / 2}" y2="{iy + 8}" stroke="{INK}" stroke-dasharray="3 2"/>')
            else:
                o.append(f'<line x1="{ix}" y1="{iy}" x2="{x2}" y2="{iy}" stroke="{INK}"/>')
                if kind in ("composition", "aggregation"):
                    o.append(self._diamond(Port(ix, iy, E), kind == "composition"))
            o.append(f'<text x="{x2 + 12}" y="{iy + 4}" font-size="11">{esc(label)}</text>')
        return o

    # ------------------------------------------------------------ draw.io
    def dio(self) -> DioPage:
        pg = DioPage(self.name, self.W, self.H, background="#ffffff")
        F = "fontFamily=Helvetica;"
        for p, r in self.pkg_rects.items():
            label = PACKAGES[p]
            tw = snap(text_w(label, FAM, 700, PX) + 24)
            pg.vertex(label, f"shape=folder;fontStyle=1;spacingTop=4;tabWidth={tw};tabHeight=24;tabPosition=left;html=1;"
                      f"whiteSpace=wrap;verticalAlign=top;align=left;spacingLeft=12;fillColor={PKG_FILL};strokeColor={PKG_STROKE};"
                      f"fontColor=#333333;fontSize=12;{F}", r.x, r.y, r.w, r.h)
        ids = {}
        for b in self.boxes.values():
            ids[b.name] = self._dio_box(pg, b, F)
        for r, pts, sp, gp in self.routes:
            a, bb = self.boxes[r.a], self.boxes[r.b]
            ex, ey = (sp.x - a.x) / a.w, (sp.y - a.y) / a.h
            nx, ny = (gp.x - bb.x) / bb.w, (gp.y - bb.y) / bb.h
            base = (f"html=1;rounded=0;edgeStyle=none;endFill=0;strokeColor={INK};fontSize=11;{F}"
                    f"exitX={ex:.4f};exitY={ey:.4f};exitDx=0;exitDy=0;exitPerimeter=0;"
                    f"entryX={nx:.4f};entryY={ny:.4f};entryDx=0;entryDy=0;entryPerimeter=0;")
            if r.kind == "dependency":
                st = base + "dashed=1;dashPattern=6 4;endArrow=open;endSize=10;startArrow=none;"
            elif r.kind in ("composition", "aggregation"):
                st = base + f"startArrow=diamondThin;startFill={1 if r.kind == 'composition' else 0};startSize=16;endArrow=none;"
            else:
                st = base + "endArrow=none;startArrow=none;"
            eid = pg.edge(st, ids[r.a], ids[r.b], pts[1:-1])
            if r.kind != "dependency":
                for p, m, rel_x, dia in ((sp, r.mult_a, -1, r.kind in ("composition", "aggregation")), (gp, r.mult_b, 1, False)):
                    x, y, anc = self._mult_pos(p, diamond=dia)
                    align = {"start": "left", "end": "right"}[anc]
                    ox, oy = x - p.x, y - p.y - 4
                    pg.cells.append(
                        f'<mxCell id="{pg.nid("m")}" value="{esc(m)}" style="edgeLabel;resizable=0;html=1;align={align};'
                        f'verticalAlign=middle;fontSize=11;{F}labelBackgroundColor=none;" vertex="1" connectable="0" parent="{eid}">'
                        f'<mxGeometry x="{rel_x}" relative="1" as="geometry"><mxPoint x="{ox:.1f}" y="{oy:.1f}" as="offset"/></mxGeometry></mxCell>')
        for lp, r in self.ac_links:
            box = self.boxes[r.note]
            tx, ty = lp[-1]
            pg.edge(f"html=1;rounded=0;edgeStyle=none;dashed=1;dashPattern=6 4;endArrow=none;startArrow=none;strokeColor={INK};"
                    f"entryX={(tx - box.x) / box.w:.4f};entryY={(ty - box.y) / box.h:.4f};entryDx=0;entryDy=0;entryPerimeter=0;",
                    None, ids[r.note], lp[1:-1], src_pt=lp[0])
        self._dio_legend(pg, F)
        return pg

    def _dio_box(self, pg, b: Box, F):
        if b.ghost:
            return pg.vertex(f"<b>{esc(b.name)}</b><br><font style=\"font-size:10px\" color=\"#555555\">(paquete {esc(b.ghost_pkg)})</font>",
                             f"html=1;whiteSpace=wrap;dashed=1;dashPattern=4 3;fillColor=#ffffff;strokeColor={INK};fontSize=13;{F}",
                             b.x, b.y, b.w, b.h)
        sw = ("swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;"
              "horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;marginBottom=0;html=1;"
              f"fillColor=#ffffff;swimlaneFillColor=#ffffff;strokeColor={INK};fontSize=13;{F}")
        txt = (f"text;strokeColor=none;fillColor=none;align=left;verticalAlign=top;spacingLeft=4;spacingRight=4;"
               f"overflow=hidden;rotatable=0;html=1;fontSize=12;{F}spacingTop=0;")
        line = "line;strokeWidth=1;fillColor=none;align=left;verticalAlign=middle;spacingTop=-1;spacingLeft=3;spacingRight=3;rotatable=0;labelPosition=right;points=[];portConstraint=eastwest;"
        if b.kind == "class":
            c: UClass = b.obj
            cid = pg.vertex(c.name, sw + f"startSize={HEAD_H};", b.x, b.y, b.w, b.h)
            pg.vertex("<br>".join(esc(a) for a in c.attrs), txt, 0, HEAD_H, b.w, c.attr_h - 8, parent=cid)
            pg.vertex("", line, 0, HEAD_H + c.attr_h - 8, b.w, 8, parent=cid)
            pg.vertex("<br>".join(esc(m) for m in c.ops), txt, 0, HEAD_H + c.attr_h, b.w, b.h - HEAD_H - c.attr_h, parent=cid)
            return cid
        e: UEnum = b.obj
        cid = pg.vertex(f"<span style=\"font-weight:normal;font-size:11px\">«enumeration»</span><br>{esc(e.name)}",
                        sw + "startSize=40;", b.x, b.y, b.w, b.h)
        per = -(-len(e.values) // e.ncols)
        if e.ncols == 1:
            pg.vertex("<br>".join(esc(v) for v in e.values), txt, 0, 40, b.w, b.h - 40, parent=cid)
        else:
            cols = [e.values[i * per:(i + 1) * per] for i in range(e.ncols)]
            rows = "".join("<tr>" + "".join(f"<td style=\"padding:0 8px 0 0\">{esc(col[i]) if i < len(col) else ''}</td>" for col in cols) + "</tr>"
                           for i in range(per))
            pg.vertex(f"<table style=\"border-collapse:collapse;line-height:{LINE_H}px\">{rows}</table>", txt, 0, 40, b.w, b.h - 40, parent=cid)
        return cid

    def _dio_legend(self, pg, F):
        x, y = self.legend_xy
        cid = pg.vertex("", f"html=1;fillColor=#ffffff;strokeColor={PKG_STROKE};container=1;collapsible=0;", x, y, LEGEND_W, LEGEND_H)
        for i, (kind, label) in enumerate(LEGEND):
            ix = 16 + (i % 2) * 400
            iy = 22 + (i // 2) * 24
            st = f"html=1;rounded=0;endFill=0;strokeColor={INK};"
            if kind == "dependency":
                st += "dashed=1;dashPattern=6 4;endArrow=open;endSize=10;"
            elif kind in ("composition", "aggregation"):
                st += f"startArrow=diamondThin;startFill={1 if kind == 'composition' else 0};startSize=16;endArrow=none;"
            else:
                st += "endArrow=none;"
            yy = iy - 4 if kind == "assoc_class" else iy
            pg.edge(st, None, None, [], parent=cid, src_pt=(ix, yy), tgt_pt=(ix + 56, yy))
            if kind == "assoc_class":
                pg.edge(f"html=1;endArrow=none;dashed=1;dashPattern=3 2;strokeColor={INK};", None, None, [], parent=cid,
                        src_pt=(ix + 28, iy - 4), tgt_pt=(ix + 28, iy + 8))
            pg.vertex(label, f"text;html=1;align=left;verticalAlign=middle;fontSize=11;{F}strokeColor=none;fillColor=none;",
                      ix + 66, iy - 9, 320, 18, parent=cid)


LEGEND = [
    ("association", "Asociación (multiplicidad en cada extremo)"),
    ("composition", "Composición: la parte se borra con el todo"),
    ("aggregation", "Agregación: colección mapeada, sin borrado en cascada"),
    ("dependency", "Dependencia: atributo del tipo enumerado"),
    ("assoc_class", "Clase de asociación"),
]
LEGEND_W, LEGEND_H = 800, 22 + 24 * 3
