# -*- coding: UTF-8 -*-
"""Congelar cotas: reemplaza cada cota lineal asociada al modelo por una igual que mide contra
lineas de detalle cortas puestas en sus puntos de control. Las referencias a ejes, niveles y
planos de referencia se mantienen (no se mueven con los cambios de muros o muebles).

Revit no deja cambiar las referencias de una cota existente: se crea una nueva con el mismo tipo,
la misma linea y los mismos textos (prefijo, sufijo, arriba, abajo, valor reemplazado) y se borra
la original.

Las lineas de cada vista viven en un grupo de detalle "Cotas congeladas - <vista> (<id>)". Al volver
a ejecutar se congelan las cotas nuevas o modificadas, se rehace el grupo con todas las lineas y
se borran las que ya no usa ninguna cota.
"""
from System.Collections.Generic import List
from Autodesk.Revit import DB

GROUP_PREFIX = u"Cotas congeladas - "
KEEP_TYPES = (DB.Grid, DB.Level, DB.ReferencePlane)
DEFAULT_TICK_FT = 2.5 / 304.8  # papel, si el tipo no tiene marca legible
MARK_FACTOR = 2.0  # la linea de control mide el doble de la marca (pedido de Eduardo: 5 mm -> 10 mm)
TEXT_PROPS = ("Prefix", "Suffix", "Above", "Below", "ValueOverride")


def boundaries(centers_values):
    """Posiciones de los puntos de control a lo largo de la linea de cota, desde (centro, valor)
    de cada tramo, en orden."""
    first_c, first_v = centers_values[0]
    return [first_c - first_v / 2.0] + [c + v / 2.0 for c, v in centers_values]


assert boundaries([(5.0, 10.0)]) == [0.0, 10.0]
assert boundaries([(5.0, 10.0), (12.0, 4.0)]) == [0.0, 10.0, 14.0]


def line_styles(doc):
    """Estilos de linea del modelo asignables a lineas de detalle, por nombre (sin los <internos>)."""
    lines = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
    styles = {}
    for sub in lines.SubCategories:
        if not sub.Name.startswith(u"<"):
            styles[sub.Name] = sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
    return styles


def mark_length(doc, view, dim_type):
    """Largo en modelo de la linea de control: MARK_FACTOR x marca de la cota x escala de la vista."""
    size = DEFAULT_TICK_FT
    arrow = doc.GetElement(dim_type.get_Parameter(DB.BuiltInParameter.DIM_LEADER_ARROWHEAD).AsElementId())
    p = arrow.get_Parameter(DB.BuiltInParameter.ARROW_SIZE) if arrow else None
    if p and p.AsDouble() > 0:
        size = p.AsDouble()
    return size * max(view.Scale, 1) * MARK_FACTOR


def _on_plane(view, p):
    n = view.ViewDirection
    return p - n.Multiply((p - view.Origin).DotProduct(n))


def control_points(dim):
    """Puntos de control (sobre la linea de cota) en el orden de dim.References, o None."""
    line = dim.Curve
    o, d = line.Origin, line.Direction
    if dim.NumberOfSegments > 0:
        parts = [(seg.Origin, seg.Value) for seg in dim.Segments]
    else:
        parts = [(dim.Origin, dim.Value)]
    if any(v is None for _, v in parts):
        return None
    ts = boundaries([((c - o).DotProduct(d), v) for c, v in parts])
    return [o + d.Multiply(t) for t in ts]


def needs_freeze(doc, dim):
    for ref in dim.References:
        el = doc.GetElement(ref)
        if not isinstance(el, KEEP_TYPES) and not isinstance(el, DB.DetailCurve):
            return True
    return False


def _text_sources(dim):
    return list(dim.Segments) if dim.NumberOfSegments > 0 else [dim]


def freeze_dimension(doc, view, dim, style, created):
    """Crea la cota congelada y borra la original; agrega a `created` los ids de las lineas nuevas.
    Devuelve la cota nueva. Lanza si no se puede."""
    if dim.DimensionShape != DB.DimensionShape.Linear:
        raise ValueError(u"no es lineal")
    pts = control_points(dim)
    refs = list(dim.References)
    if pts is None or len(pts) != len(refs):
        raise ValueError(u"no se pudieron leer sus puntos de control")
    dim_type = dim.DimensionType
    half = mark_length(doc, view, dim_type) / 2.0
    perp = view.ViewDirection.CrossProduct(dim.Curve.Direction).Normalize()

    new_refs = DB.ReferenceArray()
    marks = []
    for p, ref in zip(pts, refs):
        el = doc.GetElement(ref)
        if isinstance(el, KEEP_TYPES):
            new_refs.Append(DB.Reference(el))  # la referencia copiada de un eje da "Invalid number of references"
            continue
        if isinstance(el, DB.DetailCurve):
            new_refs.Append(ref)
            continue
        c = _on_plane(view, p)
        mark = doc.Create.NewDetailCurve(view, DB.Line.CreateBound(c - perp.Multiply(half), c + perp.Multiply(half)))
        mark.LineStyle = style
        marks.append(mark.Id)
        new_refs.Append(mark.GeometryCurve.Reference)

    new = doc.Create.NewDimension(view, dim.Curve, new_refs, dim_type)
    olds, news = _text_sources(dim), _text_sources(new)
    for src, dst in zip(olds, news):
        for prop in TEXT_PROPS:
            val = getattr(src, prop, None)
            if val:
                setattr(dst, prop, val)
        try:
            if dst.IsTextPositionAdjustable():
                dst.TextPosition = src.TextPosition
        except Exception:
            pass  # la posicion del texto es cosmetica; Revit la recalcula
    new.Pinned = dim.Pinned
    doc.Delete(dim.Id)
    created.extend(marks)
    return new


def freeze_all(doc, view, dims, style):
    """Congela cada cota en su propia subtransaccion.
    Devuelve (congeladas, [(id, motivo)], [ids de lineas nuevas])."""
    done, failed, created = 0, [], []
    for dim in dims:
        dim_id = dim.Id
        marks = []
        st = DB.SubTransaction(doc)
        st.Start()
        try:
            freeze_dimension(doc, view, dim, style, marks)
            st.Commit()
            done += 1
            created.extend(marks)
        except Exception as ex:
            st.RollBack()
            failed.append((dim_id, u"%s" % ex))
    return done, failed, created


def type_name(element_type):
    # en IronPython, .Name de un ElementType no se resuelve: hay que ir por la propiedad de Element
    return DB.Element.Name.GetValue(element_type)


def _group_tag(view):
    return u"(%d)" % view.Id.IntegerValue


def _clean(name):
    # caracteres que Revit no acepta en nombres de tipo
    return u"".join(u"_" if ch in u"\\:{}[]|;<>?`~" else ch for ch in name)


assert _clean(u"Planta [1]: a") == u"Planta _1__ a"


def find_group(doc, view):
    """Grupo de cotas congeladas de la vista, o None."""
    tag = _group_tag(view)
    for g in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Group):
        name = type_name(g.GroupType)
        if name.startswith(GROUP_PREFIX) and name.endswith(tag):
            return g
    return None


def _referenced_ids(doc, view):
    """{id de elemento referenciado: [cotas lineales de la vista que lo usan]}."""
    ids = {}
    for dim in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Dimension):
        if dim.DimensionShape != DB.DimensionShape.Linear:
            continue
        for ref in dim.References:
            ids.setdefault(ref.ElementId.IntegerValue, []).append(dim)
    return ids


def _fit(doc, view, line, dims):
    """Deja la linea con el largo vigente y, si la usa una sola cota, centrada sobre su linea de cota
    (por si la cota se movio). Se desliza en su propia direccion: el valor de la cota no cambia."""
    curve = line.GeometryCurve
    length = mark_length(doc, view, dims[0].DimensionType)
    mid = curve.Evaluate(0.5, True)
    if len(dims) == 1:
        dl = dims[0].Curve
        mid = _on_plane(view, dl.Origin + dl.Direction.Multiply((mid - dl.Origin).DotProduct(dl.Direction)))
    if abs(curve.Length - length) < 1e-6 and mid.IsAlmostEqualTo(curve.Evaluate(0.5, True)):
        return False
    half = curve.Direction.Multiply(length / 2.0)
    line.GeometryCurve = DB.Line.CreateBound(mid - half, mid + half)
    return True


def regroup(doc, view, new_ids):
    """Rehace el grupo de la vista con sus lineas y las nuevas; borra las que ninguna cota usa.
    Revit no deja agregar miembros a un grupo: se desagrupa y se vuelve a agrupar.
    Devuelve (lineas en el grupo, lineas borradas)."""
    ids = list(new_ids)
    old = find_group(doc, view)
    if old is not None:
        old_type = old.GroupType
        shared = old_type.Groups.Size > 1
        if shared:
            # hay copias del grupo en otras vistas: borrar el tipo las borraria; se renombra y se deja
            DB.Element.Name.SetValue(old_type, DB.Element.Name.GetValue(old_type) + u" copia %d" % old_type.Id.IntegerValue)
        ids += list(old.UngroupMembers())
        if not shared:
            doc.Delete(old_type.Id)
    used = _referenced_ids(doc, view)
    keep, orphans = [], []
    for i in ids:
        line = doc.GetElement(i)
        if line is None:
            continue
        if i.IntegerValue in used:
            keep.append(i)
            _fit(doc, view, line, used[i.IntegerValue])
        else:
            orphans.append(i)
    if orphans:
        doc.Delete(List[DB.ElementId](orphans))
    if keep:
        group = doc.Create.NewGroup(List[DB.ElementId](keep))
        DB.Element.Name.SetValue(group.GroupType, GROUP_PREFIX + _clean(view.Name) + u" " + _group_tag(view))
    return len(keep), len(orphans)
