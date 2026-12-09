# -*- coding: UTF-8 -*-
"""Geometria de Revit que comparten varios botones (IronPython 2.7)."""
from Autodesk.Revit import DB


def sort_curves(curves, tol=1e-6):
    """Ordena y ORIENTA las curvas en una cadena continua.

    Encadena emparejando extremos (con tolerancia) y revierte las que vienen
    al reves, de modo que GetEndPoint(1) de cada curva coincida con
    GetEndPoint(0) de la siguiente. No modifica la lista recibida.

    Devuelve (cadena_ordenada, n_segmentos_no_conectados).
    """
    remaining = list(curves)
    if not remaining:
        return [], 0
    chain = [remaining.pop(0)]

    progress = True
    while remaining and progress:
        progress = False
        end_pt = chain[-1].GetEndPoint(1)
        start_pt = chain[0].GetEndPoint(0)
        for i, c in enumerate(remaining):
            c0, c1 = c.GetEndPoint(0), c.GetEndPoint(1)
            if c0.IsAlmostEqualTo(end_pt, tol):
                chain.append(remaining.pop(i)); progress = True; break
            if c1.IsAlmostEqualTo(end_pt, tol):
                chain.append(remaining.pop(i).CreateReversed()); progress = True; break
            if c1.IsAlmostEqualTo(start_pt, tol):
                chain.insert(0, remaining.pop(i)); progress = True; break
            if c0.IsAlmostEqualTo(start_pt, tol):
                chain.insert(0, remaining.pop(i).CreateReversed()); progress = True; break

    return chain, len(remaining)


def extract_solids(geom_element):
    """Todos los solidos con volumen de un GeometryElement, entrando en las instancias."""
    solids = []
    if geom_element is None:
        return solids
    for geom_obj in geom_element:
        if isinstance(geom_obj, DB.Solid):
            if geom_obj.Faces.Size > 0 and geom_obj.Volume > 0:
                solids.append(geom_obj)
        elif isinstance(geom_obj, DB.GeometryInstance):
            solids.extend(extract_solids(geom_obj.GetInstanceGeometry()))
    return solids
