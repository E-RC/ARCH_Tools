# -*- coding: UTF-8 -*-
"""Fichas PV: logica pura (sin Revit ni WPF).

Compatible con IronPython 2.7 y verificable con CPython (python test_fichas_logic.py).
Una "fila" es un dict por tipo de puerta o ventana; sus claves estan en test_fichas_logic.r().
"""
import io
import json
import os
import re

_CAT_ORDER = {"doors": 0, "windows": 1}
_NUM = re.compile(r"(\d+)")


def _natural(text):
    return [int(p) if p.isdigit() else p.lower() for p in _NUM.split(text or u"")]


def sort_rows(rows):
    """Puertas antes que ventanas; por TAG en orden natural (P2 antes que P10); sin TAG al final, por nombre."""
    return sorted(rows, key=lambda x: (_CAT_ORDER.get(x["category"], 9), 0 if x["tag"] else 1,
                                       _natural(x["tag"] or x["type_name"])))


def select_rows(rows, categories):
    """Filas a generar: marcadas y de las categorias elegidas ("doors", "windows"), ordenadas."""
    return sort_rows([x for x in rows if x["include"] and x["category"] in categories])


def label_code(row):
    """Lo que va en el circulo del rotulo: el TAG o, si falta, el nombre del tipo."""
    return row["tag"] or row["type_name"]


def duplicate_tags(rows):
    """{tag: [type_name, ...]} de los TAG que usan dos o mas tipos."""
    seen = {}
    for x in rows:
        if x["tag"]:
            seen.setdefault(x["tag"], []).append(x["type_name"])
    return dict((tag, names) for tag, names in seen.items() if len(names) > 1)


def legend_names(rows):
    """{uid: nombre de leyenda}. 'TAG - tipo'; si dos chocan, se agrega '(familia)'."""
    base = {}
    for x in rows:
        code = x["tag"]
        base[x["uid"]] = (code + u" - " + x["type_name"]) if code else x["type_name"]
    counts = {}
    for name in base.values():
        counts[name] = counts.get(name, 0) + 1
    out = {}
    for x in rows:
        name = base[x["uid"]]
        out[x["uid"]] = name + u" (" + x["family_name"] + u")" if counts[name] > 1 else name
    return out


def pack_npt(items, max_w, gap):
    """Fichas en filas de izquierda a derecha que no pasan de max_w (una mas ancha va sola), con el NPT alineado en
    cada fila. items: [(ancho, alto sobre el NPT, alto bajo el NPT)]. Devuelve (x, y del NPT) de cada una: la fila
    de arriba toca y = 0 y las demas bajan (y negativo)."""
    rows, x = [[]], 0.0
    for i, (w, up, down) in enumerate(items):
        if rows[-1] and x + w > max_w:
            rows.append([])
            x = 0.0
        rows[-1].append((i, x))
        x += w + gap
    out, top = [None] * len(items), 0.0
    for row in [r for r in rows if r]:
        npt = top - max(items[i][1] for i, _ in row)
        for i, x in row:
            out[i] = (x, npt)
        top = npt - max(items[i][2] for i, _ in row) - gap
    return out


LOAD_LIMIT_CM = 95.0
LOAD_NOTE = (u"VENTANAS BAJO 95CM CON RESISTENCIA A SOBRECARGA HORIZONTAL SUPERIOR A 50 Kg. X m. LINEAL.")


def _overlap(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def divisions(panes, tol, solids=()):
    """Cortes entre panos vecinos: (xs, ys). panes: [(x0, x1, y0, y1)] de los vidrios; solids: cajas de todos los
    solidos de la familia (marcos, hojas). Entre un pano y su vecino mas cercano (a la derecha o arriba) que lo
    enfrenta en mas de `tol`, el corte va al borde real donde un marco termina y otro empieza (ej. marco de puerta
    junto a un pano fijo); si no hay tal borde (montante de una pieza, hojas correderas traslapadas), al medio del
    espacio, en el eje. Cortes a menos de `tol` uno de otro se juntan."""
    eps = tol * 0.05

    def cuts(lo, hi, side_lo, side_hi):
        found = []
        for a in panes:
            nxt = [b for b in panes if b[lo] >= a[hi] - tol and b is not a
                   and _overlap(a[side_lo], a[side_hi], b[side_lo], b[side_hi]) > tol]
            if not nxt:
                continue
            b = min(nxt, key=lambda b: b[lo])
            mid = (a[hi] + b[lo]) / 2.0
            near = [s for s in solids if s not in panes and _overlap(a[side_lo], a[side_hi], s[side_lo], s[side_hi]) > tol]
            edges = [s[hi] for s in near if a[hi] - eps <= s[hi] <= b[lo] + eps
                     and any(abs(t[lo] - s[hi]) <= eps for t in near if t is not s)]
            found.append(min(edges, key=lambda v: abs(v - mid)) if edges else mid)
        merged = []
        for c in sorted(found):
            if not merged or c - merged[-1] > tol:
                merged.append(c)
        return merged
    return cuts(0, 1, 2, 3), cuts(2, 3, 0, 1)


def needs_load_note(row):
    """Ventana con algun ejemplar de antepecho bajo 95 cm (incluye las que llegan al piso)."""
    low = row.get("min_sill_cm")
    return row["category"] == "windows" and low is not None and low < LOAD_LIMIT_CM


def keep_original_specs(rows):
    """Guarda el nombre y las especificaciones leidos del modelo, para saber despues que se edito."""
    for x in rows:
        x["des0"], x["mln0"] = x["des"], x["mln"]


def spec_changed(row):
    return (row["des"], row["mln"]) != (row.get("des0", row["des"]), row.get("mln0", row["mln"]))


def apply_plan_memory(rows, memory, model_key, key="plan", default=lambda x: x["category"] == "doors"):
    """Pone row[key] desde la memoria del modelo o, si no hay, segun default (planta: puertas si, ventanas no)."""
    mine = memory.get(model_key, {})
    for x in rows:
        x[key] = bool(mine.get(x["uid"], default(x)))


def remember_plan(rows, memory, model_key, key="plan"):
    """Memoria nueva con la marca row[key] de estas filas; no muta la original."""
    new = dict((k, dict(v)) for k, v in memory.items())
    mine = new.setdefault(model_key, {})
    for x in rows:
        mine[x["uid"]] = bool(x[key])
    return new


def load_memory(path):
    """El JSON de memoria; ausente o corrupto da {}."""
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            data = json.loads(f.read())
    except (IOError, OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_memory(path, memory):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    text = json.dumps(memory, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, type(u"")) else text.decode("utf-8"))


def fmt_cm(value):
    """105.0 -> '105'; 80.3 -> '80.3'; 98.04 -> '98'."""
    text = u"%.1f" % round(value, 1)
    return text[:-2] if text.endswith(u".0") else text
