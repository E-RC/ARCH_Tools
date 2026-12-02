# -*- coding: UTF-8 -*-
"""Fichas PV: lectura del modelo y escritura de DES y MLN en el tipo (no abre transacciones)."""
import System
from Autodesk.Revit import DB

FT_CM = 30.48
GUIDS = {
    "tag": "4d90af81-197a-4c1f-a142-c0592d52694f",  # ARCH_Especificacion_TAG
    "des": "13ced8f7-2ea6-44f6-985a-9b84ddf8a866",  # ARCH_Especificacion_DES
    "mln": "5421c0ca-5e5b-46b2-8b42-0bb5b615c533",  # ARCH_Especificacion_MLN
}
PARAM_NAMES = {"tag": u"ARCH_Especificacion_TAG", "des": u"ARCH_Especificacion_DES", "mln": u"ARCH_Especificacion_MLN"}
_CATS = (("doors", DB.BuiltInCategory.OST_Doors, DB.BuiltInParameter.DOOR_WIDTH, DB.BuiltInParameter.DOOR_HEIGHT),
         ("windows", DB.BuiltInCategory.OST_Windows, DB.BuiltInParameter.WINDOW_WIDTH, DB.BuiltInParameter.WINDOW_HEIGHT))


def eid(element_id):
    try:
        return element_id.Value  # Revit 2024+
    except AttributeError:
        return element_id.IntegerValue


def _text(element, key):
    p = element.get_Parameter(System.Guid(GUIDS[key]))
    return (p.AsString() or u"") if p is not None else u""


def _cm(element, *bips):
    for bip in bips:
        p = element.get_Parameter(bip)
        if p is not None and p.HasValue and p.AsDouble() > 0:
            return round(p.AsDouble() * FT_CM, 1)
    return 0.0


def _name(element):
    return DB.Element.Name.__get__(element)


def read_rows(doc):
    """(filas, saltados): una fila por tipo de puerta o ventana con ejemplares puestos."""
    rows, skipped = [], []
    for category, bic, w_bip, h_bip in _CATS:
        counts, sills = {}, {}
        for inst in DB.FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType():
            key = eid(inst.GetTypeId())
            counts[key] = counts.get(key, 0) + 1
            p = inst.get_Parameter(DB.BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)
            sills.setdefault(key, set()).add(round(p.AsDouble() * FT_CM, 1) if p is not None and p.HasValue else None)
        for key, count in counts.items():
            typ = doc.GetElement(DB.ElementId(key))
            if not isinstance(typ, DB.FamilySymbol):
                skipped.append((_name(typ) if typ else str(key), u"no es un tipo de familia cargable"))
                continue
            sill = sills[key]
            rows.append({
                "uid": typ.UniqueId, "type_id": key, "category": category,
                "tag": _type_mark(typ) or _text(typ, "tag").strip(),
                "des": _text(typ, "des").strip(), "mln": _text(typ, "mln").strip(),
                "type_name": _name(typ), "family_name": typ.Family.Name, "count": count,
                "width_cm": _cm(typ, w_bip, DB.BuiltInParameter.FAMILY_WIDTH_PARAM),
                "height_cm": _cm(typ, h_bip, DB.BuiltInParameter.FAMILY_HEIGHT_PARAM),
                # Ruling T1: antepecho comun a todos los ejemplares, si lo hay (el tipo no lo trae)
                "sill_cm": list(sill)[0] if category == "windows" and len(sill) == 1 and None not in sill else None,
                # el antepecho mas bajo decide el aviso de sobrecarga (lado seguro si varia entre ejemplares)
                "min_sill_cm": min([s for s in sill if s is not None] or [None]) if category == "windows" else None,
                "include": True, "plan": False})
    return rows, skipped


def write_specs(doc, row):
    """Escribe en el tipo el nombre (DES) y las especificaciones (MLN) de la fila. Abre la transaccion quien llama."""
    typ = doc.GetElement(DB.ElementId(row["type_id"]))
    for key in ("des", "mln"):
        p = typ.get_Parameter(System.Guid(GUIDS[key]))
        if p is None or p.IsReadOnly:
            raise ValueError(u"%s no está vinculado o es de solo lectura" % PARAM_NAMES[key])
        p.Set(row[key])


def _type_mark(typ):
    """El codigo de la ficha sale de Type Mark (ARCH_Especificacion_TAG queda de respaldo)."""
    p = typ.get_Parameter(DB.BuiltInParameter.ALL_MODEL_TYPE_MARK)
    return ((p.AsString() or u"") if p is not None else u"").strip()


def missing_params(doc):
    """Nombres de ARCH_Especificacion DES/MLN que no estan vinculados a Puertas y a Ventanas.
    TAG no se exige: el codigo sale de Type Mark y TAG es solo respaldo."""
    out = []
    for key in ("des", "mln"):
        spe = DB.SharedParameterElement.Lookup(doc, System.Guid(GUIDS[key]))
        binding = doc.ParameterBindings.get_Item(spe.GetDefinition()) if spe is not None else None
        cats = [eid(c.Id) for c in binding.Categories] if binding is not None else []
        if not all(int(bic) in cats for _, bic, _, _ in _CATS):
            out.append(PARAM_NAMES[key])
    return out

