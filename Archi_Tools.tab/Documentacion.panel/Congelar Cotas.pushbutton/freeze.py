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


def eid(element_id):
    """Valor entero de un ElementId: .Value desde Revit 2024; .IntegerValue ya no existe en 2026."""
    try:
        return element_id.Value
    except AttributeError:
        return element_id.IntegerValue


def blocked(doc, el):
    """Motivo por el que no se puede editar el elemento en un modelo compartido, o None.
    Revit no falla al editarlo: falla al confirmar la transaccion y deshace todo."""
    if not doc.IsWorkshared:
        return None
    if DB.WorksharingUtils.GetCheckoutStatus(doc, el.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        return u"otro usuario lo tiene tomado"
    if DB.WorksharingUtils.GetModelUpdatesStatus(doc, el.Id) == DB.ModelUpdatesStatus.UpdatedInCentral:
        return u"cambió en el modelo central (sincroniza primero)"
    return None


def boundaries(centers_values):
    """Posiciones de los puntos de control a lo largo de la linea de cota, desde (centro, valor)
    de cada tramo, en el orden de los tramos (que puede ir en contra de la direccion de la linea)."""
    sign = -1.0 if len(centers_values) > 1 and centers_values[1][0] < centers_values[0][0] else 1.0
    first_c, first_v = centers_values[0]
    return [first_c - sign * first_v / 2.0] + [c + sign * v / 2.0 for c, v in centers_values]


assert boundaries([(5.0, 10.0)]) == [0.0, 10.0]
assert boundaries([(5.0, 10.0), (12.0, 4.0)]) == [0.0, 10.0, 14.0]
assert boundaries([(12.0, 4.0), (5.0, 10.0)]) == [14.0, 10.0, 0.0]


def orient(ts, known):
    """Invierte ts si las posiciones conocidas [(indice de referencia, t)] calzan mejor al reves
    (una cota de un tramo no dice hacia donde van sus referencias)."""
    n = len(ts) - 1
    fwd = sum(abs(t - ts[i]) for i, t in known)
    rev = sum(abs(t - ts[n - i]) for i, t in known)
    return ts[::-1] if rev < fwd else ts


assert orient([0.0, 10.0], [(0, 10.0)]) == [10.0, 0.0]
assert orient([0.0, 10.0], [(1, 10.0)]) == [0.0, 10.0]
assert orient([0.0, 10.0], []) == [0.0, 10.0]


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
    tick = dim_type.get_Parameter(DB.BuiltInParameter.DIM_LEADER_ARROWHEAD)
    arrow = doc.GetElement(tick.AsElementId()) if tick else None
    p = arrow.get_Parameter(DB.BuiltInParameter.ARROW_SIZE) if arrow else None
    if p and p.AsDouble() > 0:
        size = p.AsDouble()
    return size * max(view.Scale, 1) * MARK_FACTOR


def _on_plane(view, p):
    n = view.ViewDirection
    return p - n.Multiply((p - view.Origin).DotProduct(n))


def _known_t(el, o, d):
    """Posicion a lo largo de la linea de cota de una referencia que se mantiene, o None."""
    curve = None
    if isinstance(el, DB.Grid):
        curve = el.Curve
    elif isinstance(el, DB.DetailCurve):
        curve = el.GeometryCurve
    elif isinstance(el, DB.ReferencePlane):
        return (el.BubbleEnd - o).DotProduct(d)
    if isinstance(curve, DB.Line) and abs(curve.Direction.DotProduct(d)) < 1e-6:
        return (curve.GetEndPoint(0) - o).DotProduct(d)
    return None


def control_points(doc, dim):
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
    known = []
    for i, ref in enumerate(dim.References):
        t = _known_t(doc.GetElement(ref), o, d)
        if t is not None and i < len(ts):
            known.append((i, t))
    return [o + d.Multiply(t) for t in orient(ts, known)]


def needs_freeze(doc, dim, keep=KEEP_TYPES):
    """keep: tipos cuyas referencias se mantienen; () congela tambien ejes, niveles y planos."""
    for ref in dim.References:
        el = doc.GetElement(ref)
        if not isinstance(el, keep) and not isinstance(el, DB.DetailCurve):
            return True
    return False


def _text_sources(dim):
    return list(dim.Segments) if dim.NumberOfSegments > 0 else [dim]


def freeze_dimension(doc, view, dim, style, created, keep=KEEP_TYPES):
    """Crea la cota congelada y borra la original; agrega a `created` los ids de las lineas nuevas.
    Devuelve la cota nueva. Lanza si no se puede."""
    if dim.DimensionShape != DB.DimensionShape.Linear:
        raise ValueError(u"no es lineal")
    reason = blocked(doc, dim)
    if reason:
        raise ValueError(reason)
    pts = control_points(doc, dim)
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
        if isinstance(el, keep):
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


def freeze_all(doc, view, dims, style, keep=KEEP_TYPES):
    """Congela cada cota en su propia subtransaccion.
    Devuelve (congeladas, [(id, motivo)], [ids de lineas nuevas])."""
    done, failed, created = 0, [], []
    for dim in dims:
        dim_id = dim.Id
        marks = []
        st = DB.SubTransaction(doc)
        st.Start()
        try:
            freeze_dimension(doc, view, dim, style, marks, keep)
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
    return u"(%d)" % eid(view.Id)


def _clean(name):
    # caracteres que Revit no acepta en nombres de tipo
    return u"".join(u"_" if ch in u"\\:{}[]|;<>?`~" else ch for ch in name)


assert _clean(u"Planta [1]: a") == u"Planta _1__ a"


def find_group(doc, view):
    """Grupo de cotas congeladas de la vista, o None. Si no hay uno con el id de la vista, acepta uno
    copiado desde otra (copiar las cotas con su grupo deja el nombre de la vista de origen)."""
    tag = _group_tag(view)
    copied = None
    for g in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Group):
        if g.OwnerViewId != view.Id:
            continue
        name = type_name(g.GroupType)
        if name.startswith(GROUP_PREFIX):
            if name.endswith(tag):
                return g
            copied = copied or g
    return copied


def _referenced_ids(doc, view):
    """{id de elemento referenciado: [cotas lineales de la vista que lo usan]}."""
    ids = {}
    for dim in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Dimension):
        if dim.DimensionShape != DB.DimensionShape.Linear:
            continue
        for ref in dim.References:
            ids.setdefault(eid(ref.ElementId), []).append(dim)
    return ids


def _fit(doc, view, line, dims):
    """Deja la linea con el largo vigente y, si la usa una sola cota, centrada sobre su linea de cota
    (por si la cota se movio). Se desliza en su propia direccion: el valor de la cota no cambia."""
    curve = line.GeometryCurve
    length = mark_length(doc, view, dims[0].DimensionType)
    cur = curve.Evaluate(0.5, True)
    mid = cur
    if len(dims) == 1:
        dl = dims[0].Curve
        p = dl.Origin + dl.Direction.Multiply((mid - dl.Origin).DotProduct(dl.Direction))
        # al plano de la linea, no al de la vista: una linea copiada desde otra vista sigue en su plano
        n = view.ViewDirection
        mid = p - n.Multiply((p - cur).DotProduct(n))
    if abs(curve.Length - length) < 1e-6 and mid.IsAlmostEqualTo(cur):
        return False
    half = curve.Direction.Multiply(length / 2.0)
    line.GeometryCurve = DB.Line.CreateBound(mid - half, mid + half)
    return True


def _rename_as_copy(group_type):
    DB.Element.Name.SetValue(group_type, type_name(group_type) + u" copia %d" % eid(group_type.Id))


def _free_name(doc, name):
    """Libera un nombre de tipo de grupo: borra el tipo que lo usa si no tiene instancias (quedo
    al borrar el grupo a mano) o lo renombra si las tiene. Si no, renombrar el grupo nuevo falla
    en cada ejecucion."""
    for gt in list(DB.FilteredElementCollector(doc).OfClass(DB.GroupType)):
        if type_name(gt) == name:
            if gt.Groups.Size:
                _rename_as_copy(gt)
            else:
                doc.Delete(gt.Id)


def regroup(doc, view, new_ids):
    """Rehace el grupo de la vista con sus lineas y las nuevas; borra las que ninguna cota usa.
    Revit no deja agregar miembros a un grupo: se desagrupa y se vuelve a agrupar.
    Devuelve (lineas en el grupo, lineas borradas)."""
    ids = list(new_ids)
    old = find_group(doc, view)
    if old is not None:
        old_type = old.GroupType
        # con copias del grupo en otras vistas, borrar el tipo las borraria: se deja (_free_name lo
        # renombra si choca con el nombre de esta vista)
        shared = old_type.Groups.Size > 1
        ids += list(old.UngroupMembers())
        if not shared:
            doc.Delete(old_type.Id)
        elif doc.GetElement(old.Id) is not None:
            doc.Delete(old.Id)  # con el tipo compartido, Revit deja la instancia vacia en la vista
    used = _referenced_ids(doc, view)
    keep, orphans = [], []
    for i in ids:
        line = doc.GetElement(i)
        if line is None:
            continue
        if not isinstance(line, DB.DetailCurve):
            keep.append(i)  # algo que el usuario metio al grupo: se conserva tal cual
        elif eid(i) in used:
            keep.append(i)
            _fit(doc, view, line, used[eid(i)])
        else:
            orphans.append(i)
    if orphans:
        doc.Delete(List[DB.ElementId](orphans))
    if keep:
        group = doc.Create.NewGroup(List[DB.ElementId](keep))
        name = GROUP_PREFIX + _clean(view.Name) + u" " + _group_tag(view)
        _free_name(doc, name)
        DB.Element.Name.SetValue(group.GroupType, name)
    return len(keep), len(orphans)
