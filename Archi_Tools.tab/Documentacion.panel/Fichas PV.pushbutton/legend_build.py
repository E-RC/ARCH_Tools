# -*- coding: UTF-8 -*-
"""Fichas PV: construye o actualiza la leyenda de un tipo. Se llama dentro de una transaccion abierta."""
from System.Collections.Generic import List
from Autodesk.Revit import DB

import fichas_logic as L
import owner
from revit_read import eid

FT_CM = 30.48
VIEW_FRONT = -7  # Elevation : Front (spike T1). -1, -2, -11 y -12 lanzan SEHException: nunca usarlos
VIEW_PLAN = -8   # Floor Plan
# Tamanos en papel. Cada uno vive en un tipo propio de Fichas PV, que se crea si no existe y
# se respeta si el usuario lo cambia: (nombre del tipo, mm).
BUBBLE_TEXT = (u"Fichas PV burbuja 4mm", 4.0)
NAME_TEXT = (u"Fichas PV nombre 3mm", 3.0)
SMALL_TEXT = (u"Fichas PV texto 2.5mm", 2.5)   # NPT, junto a las cotas
DIM_TYPE = (u"Fichas PV cotas 2.5mm", 2.5)
ARCHIPLAN_DIM = u"ARCH-DIM-02-CALIBRI-2.0MM-NEGRO"  # cota de Archiplan; DIM_TYPE si no esta
BUBBLE_MIN_RADIUS_CM = 0.6
BUBBLE_MARGIN_CM = 0.15   # holgura entre el texto y el circulo
AXIS_LINE_STYLE = u"ARCH-LN-01-SEG-XS-NE"  # ejes de montantes y travesanos: negro, grosor 1, segmentado
LOAD_LINE_STYLE = u"ARCH-LN-01-SEG-XS-RO"  # linea de 95 cm: roja, grosor 1, segmentada
WIDTH_TOLERANCE_CM = 10.0
PANE_TOLERANCE_CM = 2.0  # cortes entre panos: separaciones o traslapos menores que esto no cuentan
GLASS_WORDS = (u"vidrio", u"glass", u"cristal")
LEVEL_HALF_CM, LEVEL_H_CM, LEVEL_GAP_CM = 0.2, 0.3, 0.08  # simbolo de nivel (papel): triangulo y texto encima  # Ruling T1: si el parametro difiere de la caja en mas que esto, manda la caja


class FichaError(Exception):
    pass


def _paper(cm, scale):
    """cm de papel -> pies de modelo en una vista a esta escala."""
    return cm / FT_CM * scale


def find_seed(doc):
    """(leyenda, componente) para copiar; prefiere uno que no sea de Fichas PV. (None, None) si no hay."""
    comps = list(DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_LegendComponents)
                 .WhereElementIsNotElementType())
    comps.sort(key=lambda c: owner.read_mark(c)[0] is not None)
    for comp in comps:
        view = doc.GetElement(comp.OwnerViewId)
        if view is not None and view.ViewType == DB.ViewType.Legend:
            return view, comp
    return None, None


def _is_component(element):
    return element.Category is not None and eid(element.Category.Id) == int(DB.BuiltInCategory.OST_LegendComponents)


def find_fichas(doc):
    """{UniqueId del tipo: (leyenda, componente de elevacion)} de las fichas ya creadas."""
    out = {}
    for e in owner.owned(doc, owner.ITEM):
        if _is_component(e) and e.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT_VIEW).AsInteger() == VIEW_FRONT:
            out[owner.read_mark(e)[1]] = (doc.GetElement(e.OwnerViewId), e)
    return out


def legend_contents(doc):
    """{id de leyenda: set(ids de tipo)} de los componentes de leyenda de cada leyenda, propios o puestos a mano."""
    out = {}
    for comp in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_LegendComponents)             .WhereElementIsNotElementType():
        type_id = comp.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT).AsElementId()
        out.setdefault(eid(comp.OwnerViewId), set()).add(eid(type_id))
    return out


def destination_legends(doc, category):
    """Leyendas que pueden recibir fichas de `category`, por nombre: las de Fichas PV de esa categoria y las hechas
    a mano (sin marca). Se excluyen solo las de Fichas PV de la otra categoria (cada leyenda tiene una escala)."""
    found = [v for v in DB.FilteredElementCollector(doc).OfClass(DB.View)
             if v.ViewType == DB.ViewType.Legend and not v.IsTemplate
             and owner.read_mark(v)[1] in (None, category)]
    return sorted(found, key=lambda v: v.Name)


def is_own(view):
    return owner.read_mark(view)[0] == owner.LEGEND


def new_legend(doc, seed, name, scale, category):
    legend = doc.GetElement(seed[0].Duplicate(DB.ViewDuplicateOption.Duplicate))  # sale sin componentes (spike T1)
    owner.mark(legend, owner.LEGEND, category)
    _rename(legend, name)
    legend.Scale = scale
    return legend


def _items(doc, legend, uid):
    return [e for e in owner.owned(doc, owner.ITEM, legend.Id) if owner.read_mark(e)[1] == uid]


def _union(boxes):
    boxes = [b for b in boxes if b is not None]
    if not boxes:
        return None
    return (min(b.Min.X for b in boxes), min(b.Min.Y for b in boxes),
            max(b.Max.X for b in boxes), max(b.Max.Y for b in boxes))


def content_box(doc, legend):
    """(xmin, ymin, xmax, ymax) de todo lo que hay en la leyenda (propio o a mano), o None si esta vacia."""
    return _union([e.get_BoundingBox(legend) for e in DB.FilteredElementCollector(doc, legend.Id)
                   if e.Id != legend.Id])


def ficha_box(doc, legend, uid):
    return _union([e.get_BoundingBox(legend) for e in _items(doc, legend, uid)])


def ficha_npt(doc, legend, uid):
    """Altura del NPT de una ficha, desde su texto "NPT" (sobre el simbolo de nivel o, en fichas viejas, a media
    altura de la linea), o None."""
    for e in _items(doc, legend, uid):
        if isinstance(e, DB.TextNote) and e.Text.strip() == u"NPT":
            if e.VerticalAlignment == DB.VerticalTextAlignment.Bottom:
                return e.Coord.Y - _paper(LEVEL_H_CM + LEVEL_GAP_CM, legend.Scale)
            return e.Coord.Y
    return None


def _panes(doc, legend, comp):
    """(vidrios, solidos) del componente vistos de frente: cajas (x0, x1, y0, y1) desde su esquina inferior
    izquierda, en pies. Los vidrios se reconocen por el nombre o la clase del material (vidrio, glass, cristal)."""
    opts = DB.Options()
    opts.View = legend
    box = comp.get_BoundingBox(legend)
    found, solids = [], []

    def glassy(solid):
        for f in solid.Faces:
            m = doc.GetElement(f.MaterialElementId)
            if m is not None and any(w in (m.Name + u" " + (m.MaterialClass or u"")).lower() for w in GLASS_WORDS):
                return True
        return False

    def walk(geo):
        for g in geo:
            if isinstance(g, DB.GeometryInstance):
                walk(g.GetInstanceGeometry())
            elif isinstance(g, DB.Solid) and g.Volume > 0:
                pts = [p for e in g.Edges for p in e.Tessellate()]
                if not pts:  # solidos sin aristas (curvos cerrados): no sirven de borde
                    continue
                xs, ys = [p.X - box.Min.X for p in pts], [p.Y - box.Min.Y for p in pts]
                solids.append((min(xs), max(xs), min(ys), max(ys)))
                if glassy(g):
                    found.append(solids[-1])
    walk(comp.get_Geometry(opts))
    return found, solids


def move_ficha(doc, legend, uid, dx, dy):
    ids = List[DB.ElementId]([e.Id for e in _items(doc, legend, uid)])
    DB.ElementTransformUtils.MoveElements(doc, ids, DB.XYZ(dx, dy, 0))


def _rename(view, name):
    for candidate in (name, name + u" (Fichas PV)"):
        try:
            view.Name = candidate
            return
        except Exception:
            continue


def _component(doc, seed, legend, row, direction, existing=None):
    """Componente de la ficha: reutiliza el de la corrida anterior (asi sobreviven las cotas que el usuario
    le agrego) o copia uno nuevo desde la semilla."""
    comp = existing
    if comp is None:
        ids = List[DB.ElementId]()
        ids.Add(seed[1].Id)
        comp = doc.GetElement(list(DB.ElementTransformUtils.CopyElements(
            seed[0], ids, legend, DB.Transform.Identity, DB.CopyPasteOptions()))[0])
        owner.mark(comp, owner.ITEM, row["uid"])
    ok = comp.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT).Set(DB.ElementId(row["type_id"]))
    ok = ok and comp.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT_VIEW).Set(direction)
    doc.Regenerate()
    box = comp.get_BoundingBox(legend)
    if not ok or box is None:
        raise FichaError(u"Revit no acepta este tipo como componente de leyenda")
    return comp, box


def _move(doc, element, dx, dy):
    DB.ElementTransformUtils.MoveElement(doc, element.Id, DB.XYZ(dx, dy, 0))


def _named_type(doc, cls, name):
    for t in DB.FilteredElementCollector(doc).OfClass(cls):
        if DB.Element.Name.__get__(t) == name:
            return t.Id
    return None


def _own_type(doc, cls, group, spec):
    """Id del tipo `spec` = (nombre, mm) de la clase `cls` (TextNoteType o DimensionType): el que ya existe con ese
    nombre o, si no, una copia del tipo por defecto de `group` con ese alto de texto."""
    name, mm = spec
    for t in DB.FilteredElementCollector(doc).OfClass(cls):
        if DB.Element.Name.__get__(t) == name:
            return t.Id
    new = doc.GetElement(doc.GetDefaultElementTypeId(group)).Duplicate(name)
    new.get_Parameter(DB.BuiltInParameter.TEXT_SIZE).Set(mm / 304.8)
    return new.Id


def _load_style(doc):
    """Estilo de la linea de 95 cm: el de Archiplan; si no esta, otra linea roja de grosor 1 segmentada; si
    tampoco hay, None (linea por defecto)."""
    other = None
    solid = DB.LinePatternElement.GetSolidPatternId()
    proj = DB.GraphicsStyleType.Projection
    for sub in doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines).SubCategories:
        if sub.Name == LOAD_LINE_STYLE:
            return sub.GetGraphicsStyle(proj)
        c = sub.LineColor
        if (other is None and c.IsValid and c.Red > 150 and c.Green < 100 and c.Blue < 100
                and sub.GetLineWeight(proj) == 1 and sub.GetLinePatternId(proj) != solid):
            other = sub.GetGraphicsStyle(proj)
    return other


def _style(doc, name):
    """Estilo de linea por nombre, o None (linea por defecto) si el proyecto no lo tiene."""
    for sub in doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines).SubCategories:
        if sub.Name == name:
            return sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
    return None


def _invisible_style(doc):
    """Estilo de linea <Invisible lines> (subcategoria OST_InvisibleLines de Lineas)."""
    target = int(DB.BuiltInCategory.OST_InvisibleLines)
    for style in DB.FilteredElementCollector(doc).OfClass(DB.GraphicsStyle):
        cat = style.GraphicsStyleCategory
        if cat is not None and eid(cat.Id) == target and style.GraphicsStyleType == DB.GraphicsStyleType.Projection:
            return style
    raise FichaError(u"No encuentro el estilo de línea <Invisible lines>")


class _Pen(object):
    """Dibuja en la leyenda y marca todo como propio."""

    def __init__(self, doc, legend, uid, origin):
        self.doc, self.view, self.uid, self.scale = doc, legend, uid, legend.Scale
        self.ox, self.oy = origin
        self.text_type = doc.GetDefaultElementTypeId(DB.ElementTypeGroup.TextNoteType)  # especificaciones
        # referencias de las cotas: negro segmentado de Archiplan (las invisibles se ven grises); si no esta, invisibles
        self.invisible = _style(doc, AXIS_LINE_STYLE) or _invisible_style(doc)
        T, G = DB.TextNoteType, DB.ElementTypeGroup
        self.bubble = _own_type(doc, T, G.TextNoteType, BUBBLE_TEXT)
        self.name = _own_type(doc, T, G.TextNoteType, NAME_TEXT)
        self.small = _own_type(doc, T, G.TextNoteType, SMALL_TEXT)
        self.dim_type = (_named_type(doc, DB.DimensionType, ARCHIPLAN_DIM)
                         or _own_type(doc, DB.DimensionType, G.LinearDimensionType, DIM_TYPE))

    def type_h(self, type_id):
        """Alto de la letra de un tipo de texto, en pies de modelo."""
        return self.doc.GetElement(type_id).get_Parameter(DB.BuiltInParameter.TEXT_SIZE).AsDouble() * self.scale

    def p(self, cm):
        return _paper(cm, self.scale)

    def xyz(self, x, y):
        """Coordenadas de la ficha (elevacion con su esquina inferior izquierda en 0, 0) a la leyenda."""
        return DB.XYZ(x + self.ox, y + self.oy, 0)

    def _own(self, element):
        owner.mark(element, owner.ITEM, self.uid)
        return element

    def line(self, x0, y0, x1, y1, invisible=False, style=None):
        curve = self.doc.Create.NewDetailCurve(self.view, DB.Line.CreateBound(self.xyz(x0, y0), self.xyz(x1, y1)))
        if invisible or style is not None:
            curve.LineStyle = self.invisible if invisible else style
        return self._own(curve)

    def circle(self, cx, cy, radius):
        arc = DB.Arc.Create(self.xyz(cx, cy), radius, 0.0, 2 * 3.14159265358979, DB.XYZ.BasisX, DB.XYZ.BasisY)
        return self._own(self.doc.Create.NewDetailCurve(self.view, arc))

    def text(self, x, y, value, center=False, bold=False, middle=False, type_id=None, width=None, bottom=False):
        """Texto con su punto de insercion en (x, y): arriba a la izquierda, o al centro con center/middle.
        Con width (pies de modelo) el texto se ajusta en varias lineas a ese ancho."""
        opts = DB.TextNoteOptions(type_id or self.text_type)
        if center:
            opts.HorizontalAlignment = DB.HorizontalTextAlignment.Center
        if middle:
            opts.VerticalAlignment = DB.VerticalTextAlignment.Middle
        if bottom:
            opts.VerticalAlignment = DB.VerticalTextAlignment.Bottom
        if width:
            note = DB.TextNote.Create(self.doc, self.view.Id, self.xyz(x, y), width / self.scale, value, opts)
        else:
            note = DB.TextNote.Create(self.doc, self.view.Id, self.xyz(x, y), value, opts)
        if bold:
            formatted = note.GetFormattedText()
            formatted.SetBoldStatus(True)
            note.SetFormattedText(formatted)
        return self._own(note)

    def level(self, x, y, label):
        """Simbolo de nivel como en 503.1: triangulo con la punta en (x, y) y el texto encima."""
        s, t = self.p(LEVEL_HALF_CM), self.p(LEVEL_H_CM)
        self.line(x - s, y + t, x + s, y + t)
        self.line(x - s, y + t, x, y)
        self.line(x, y, x + s, y + t)
        self.text(x, y + t + self.p(LEVEL_GAP_CM), label, center=True, bottom=True, type_id=self.small)

    def size(self, element):
        """(ancho, alto) de un elemento ya dibujado, en pies de modelo."""
        self.doc.Regenerate()
        box = element.get_BoundingBox(self.view)
        return box.Max.X - box.Min.X, box.Max.Y - box.Min.Y

    def dim(self, lines, x0, y0, x1, y1):
        """Cota (en cadena si hay mas de dos lineas, en orden) sobre la recta (x0, y0)-(x1, y1)."""
        through = DB.Line.CreateBound(self.xyz(x0, y0), self.xyz(x1, y1))
        refs = DB.ReferenceArray()
        for line in lines:
            refs.Append(line.GeometryCurve.Reference)
        return self._own(self.doc.Create.NewDimension(self.view, through, refs,
                                                             self.doc.GetElement(self.dim_type)))


def _width_label_cm(row, box_w_cm):
    param = row["width_cm"]
    if param > 0 and abs(param - box_w_cm) <= WIDTH_TOLERANCE_CM:
        return param
    return box_w_cm


def build_ficha(doc, seed, legend, row, existing=None, origin=(0.0, 0.0)):
    """Dibuja la ficha de `row` en `legend`. Si `existing` (su componente de elevacion) se da, la actualiza en su
    lugar; si no, la dibuja en `origin` para acomodarla despues con move_ficha. Devuelve los elementos del usuario
    que Revit borro junto con lo propio (ej. una cota a una linea de la ficha). FichaError si el tipo no sirve."""
    lost = 0
    kept = {}
    if existing is not None:
        doc.Regenerate()  # sin regenerar, el colector por vista no ve lo recien creado y quedaria duplicado
        box = existing.get_BoundingBox(legend)
        if box is not None:
            origin = (box.Min.X, box.Min.Y)  # la ficha se actualiza sin moverse
        mine = _items(doc, legend, row["uid"])
        for e in mine:
            if _is_component(e):
                kept[e.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT_VIEW).AsInteger()] = e
        if VIEW_PLAN in kept and not row["plan"]:
            kept.pop(VIEW_PLAN)
        keep_ids = set(eid(e.Id) for e in kept.values())
        doomed = [e.Id for e in mine if eid(e.Id) not in keep_ids]
        if doomed:
            deleted = doc.Delete(List[DB.ElementId](doomed))
            lost = len(deleted) - len(doomed)  # cotas u otros del usuario que dependian de lo borrado
        if not seed[1].IsValidObject:  # la semilla era parte de lo borrado
            seed = find_seed(doc)
            if seed[0] is None:
                raise FichaError(u"No queda una leyenda semilla con un componente")
    pen = _Pen(doc, legend, row["uid"], origin)
    ox, oy = origin
    windows = row["category"] == "windows"

    elev, box = _component(doc, seed, legend, row, VIEW_FRONT, kept.get(VIEW_FRONT))
    _move(doc, elev, ox - box.Min.X, oy - box.Min.Y)  # elevacion con su esquina inferior izquierda en el origen
    w, h = box.Max.X - box.Min.X, box.Max.Y - box.Min.Y
    if row["plan"]:
        plan, pbox = _component(doc, seed, legend, row, VIEW_PLAN, kept.get(VIEW_PLAN))
        pw = pbox.Max.X - pbox.Min.X
        lift = 3.2 if windows else 1.5  # en ventanas, la planta va sobre las cotas de ancho
        _move(doc, plan, ox + (w - pw) / 2.0 - pbox.Min.X, oy + h + pen.p(lift) - pbox.Min.Y)

    # NPT: en puertas, la base; en ventanas con alfeizar comun, bajo el antepecho. Simbolo de nivel al final
    sill = row["sill_cm"] / FT_CM if windows and row["sill_cm"] else 0.0
    npt = -sill
    pen.line(-pen.p(1.0), npt, w + pen.p(2.4), npt)
    pen.level(w + pen.p(1.8), npt, u"NPT")

    # Cotas sobre lineas de referencia propias (spike T1: referencias de la geometria del componente no probadas)
    def hline(y, style=None):
        return pen.line(0, y, w, y, invisible=style is None, style=style)

    def vline(x, style=None):
        return pen.line(x, 0, x, h, invisible=style is None, style=style)
    left, right, bottom, top = vline(0), vline(w), hline(0), hline(h)
    axis = _style(doc, AXIS_LINE_STYLE)  # ejes de los panos a la vista: negro segmentado
    doc.Regenerate()  # la elevacion ya se movio: su caja y su geometria deben coincidir
    panes, solids = _panes(doc, legend, elev)
    xs, ys = L.divisions(panes, PANE_TOLERANCE_CM / FT_CM, solids)

    # Anchos: divisiones entre panos (al eje del montante) junto a la elevacion y el total afuera. En ventanas van
    # arriba, como en el referente V40/V41; en puertas, abajo, como en 503.1.
    near, far_ = (h + pen.p(1.0), h + pen.p(2.0)) if windows else (npt - pen.p(1.0), npt - pen.p(2.0))
    if xs:
        pen.dim([left] + [vline(x, axis) for x in xs] + [right], 0, near, w, near)
    pen.dim([left, right], 0, far_ if xs else near, w, far_ if xs else near)
    # Altos de los panos (al eje del travesano), a la derecha
    if ys:
        pen.dim([bottom] + [hline(y, axis) for y in ys] + [top], w + pen.p(1.0), 0, w + pen.p(1.0), h)

    # A la izquierda, de adentro hacia afuera: cadena (antepecho, tramos bajo y sobre 95), alto total si la cadena
    # tiene tramos, y 95 desde el NPT
    load = row.get("load", L.needs_load_note(row))  # el usuario la marca o desmarca por tipo en la ventana
    floor = hline(npt) if sill or load else None
    chain = ([floor] if sill else []) + [bottom]
    if load:  # aviso de sobrecarga: linea roja a 95 cm del NPT y la nota justo bajo ella (referente V40/V41)
        limit = npt + L.LOAD_LIMIT_CM / FT_CM
        mark = pen.line(-pen.p(1.0), limit, w + pen.p(1.0), limit, style=_load_style(doc))
        if 0 < limit < h:
            chain.append(mark)
        pen.text(w / 2.0, limit - pen.p(0.15), L.LOAD_NOTE, center=True, type_id=pen.small,
                 width=max(w - pen.p(1.0), pen.p(6.0)))
    chain.append(top)
    pen.dim(chain, -pen.p(1.0), npt, -pen.p(1.0), h)
    column = -pen.p(2.0)
    if len(chain) > 2:
        pen.dim([bottom, top], column, 0, column, h)
        column -= pen.p(1.0)
    if load and sill:  # sin antepecho, el primer tramo de la cadena ya es el 95 desde el NPT
        pen.dim([floor, mark], column, npt, column, limit)
    # shortcut: sin cotas extra de puertas (ancho util, hoja, pilastras); agregar cuando haya familias con ARCH_Hoja_Ancho

    # rotulo: circulo con codigo (y ancho en puertas), nombre en negrita y especificaciones
    # La burbuja crece con el codigo: los textos se escriben centrados en x = 0, se miden, y el circulo y los
    # textos se corren a la derecha en su radio (asi el borde izquierdo del circulo queda en x = 0).
    bubble = pen.bubble
    glyph = pen.type_h(bubble)  # alto de la letra, no de la caja del texto (Revit la mide casi al doble)
    cy = npt - pen.p(2.2 if windows else 3.8)  # fijo bajo el NPT: con el NPT alineado, la fila de rotulos tambien
    if row["category"] == "doors":
        half = glyph * 0.65  # cada linea centrada en su mitad del circulo
        lines = [pen.text(0, cy + half, L.label_code(row), center=True, middle=True, type_id=bubble),
                 pen.text(0, cy - half, L.fmt_cm(_width_label_cm(row, w * FT_CM)), center=True, middle=True,
                          type_id=bubble)]
        widths = [pen.size(t)[0] for t in lines]
        reach = max([((sw / 2.0) ** 2 + (half + glyph / 2.0) ** 2) ** 0.5 for sw in widths])
    else:
        lines = [pen.text(0, cy, L.label_code(row), center=True, middle=True, type_id=bubble)]
        sw = pen.size(lines[0])[0]
        reach = ((sw / 2.0) ** 2 + (glyph / 2.0) ** 2) ** 0.5
    radius = max(pen.p(BUBBLE_MIN_RADIUS_CM), reach + pen.p(BUBBLE_MARGIN_CM))
    for t in lines:
        _move(doc, t, radius, 0)
    cx = radius
    pen.circle(cx, cy, radius)
    if row["category"] == "doors":
        pen.line(cx - radius, cy, cx + radius, cy)
    tx = 2 * radius + pen.p(0.5)
    pen.text(tx, cy, (row["des"] or row["type_name"]).upper(), bold=True, middle=True, type_id=pen.name)
    if row["mln"]:  # bajo el nombre, con su borde superior a 1,5 mm del pie del nombre
        pen.text(tx, cy - pen.type_h(pen.name) / 2.0 - pen.p(0.15), row["mln"])
    doc.Regenerate()
    return lost
