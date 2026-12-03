# -*- coding: utf-8 -*-
"""Self-check de fichas_logic.py. Correr con CPython:  python test_fichas_logic.py"""
import io
import itertools
import os
import tempfile

import fichas_logic as L

_ids = itertools.count(1)


def r(category, tag, type_name=u"T", family_name=u"F"):
    n = next(_ids)
    return {"uid": u"uid-%d" % n, "type_id": n, "category": category, "tag": tag, "des": u"", "mln": u"",
            "type_name": type_name, "family_name": family_name, "count": 1, "width_cm": 90.0,
            "height_cm": 210.0, "sill_cm": None, "include": True, "plan": False}


# --- Tarea 2: filas, orden, TAG repetidos y nombres ---

def test_ordena_por_categoria_y_tag_natural():
    rows = [r("windows", u"V2"), r("doors", u"P10"), r("doors", u"P2"), r("doors", u"P1")]
    assert [x["tag"] for x in L.sort_rows(rows)] == [u"P1", u"P2", u"P10", u"V2"]


def test_sin_tag_usa_nombre_y_va_al_final():
    rows = [r("doors", u"", type_name=u"Zeta"), r("doors", u"P1")]
    out = L.sort_rows(rows)
    assert out[-1]["type_name"] == u"Zeta"
    assert L.label_code(out[-1]) == u"Zeta" and L.label_code(out[0]) == u"P1"


def test_tag_repetido_se_informa_con_sus_tipos():
    rows = [r("doors", u"P1", type_name=u"A"), r("doors", u"P1", type_name=u"B"), r("doors", u"P2")]
    assert L.duplicate_tags(rows) == {u"P1": [u"A", u"B"]}


def test_nombre_de_leyenda_unico_aunque_se_repitan_tag_y_tipo():
    a = r("doors", u"P1", type_name=u"90x210", family_name=u"Puerta simple")
    b = r("doors", u"P1", type_name=u"90x210", family_name=u"Puerta RF")
    names = L.legend_names([a, b])
    assert names[a["uid"]] == u"P1 - 90x210 (Puerta simple)"
    assert names[b["uid"]] == u"P1 - 90x210 (Puerta RF)"
    assert L.legend_names([a])[a["uid"]] == u"P1 - 90x210"


def test_ancho_en_cm_sin_decimales_innecesarios():
    assert L.fmt_cm(105.0) == u"105" and L.fmt_cm(80.3) == u"80.3" and L.fmt_cm(98.04) == u"98"


# --- Acomodo de fichas en la leyenda ---

def test_acomoda_en_filas_que_no_pasan_el_ancho():
    # ancho maximo 10, separacion 1: caben dos de 4 por fila; la fila mide lo que la mas alta
    got = L.pack_npt([(4.0, 2.0, 0.5), (4.0, 3.0, 1.0), (4.0, 2.0, 0.5)], 10.0, 1.0)
    assert got == [(0.0, -3.0), (5.0, -3.0), (0.0, -7.0)]  # NPT comun por fila; la 2a fila parte bajo la mas baja


def test_ficha_mas_ancha_que_el_maximo_va_sola():
    assert L.pack_npt([(12.0, 2.0, 1.0), (3.0, 2.0, 1.0)], 10.0, 1.0) == [(0.0, -2.0), (0.0, -6.0)]


def test_solo_genera_las_categorias_elegidas():
    rows = [r("windows", u"V1"), r("doors", u"P2"), r("doors", u"P1")]
    rows[2]["include"] = False
    assert [x["tag"] for x in L.select_rows(rows, {"doors"})] == [u"P2"]
    assert [x["tag"] for x in L.select_rows(rows, {"doors", "windows"})] == [u"P2", u"V1"]
    assert L.select_rows(rows, set()) == []


def test_divisiones_entre_panos_al_eje():
    # V8 medida en Revit: fijo a la izquierda; a la derecha, fijo abajo y abatible arriba (cm)
    v8 = [(5.0, 70.0, 5.0, 220.0), (80.0, 160.0, 5.0, 95.0), (85.0, 155.0, 110.0, 215.0)]
    assert L.divisions(v8, 2.0) == ([75.0], [102.5])
    # corredera de dos hojas: un corte vertical, ninguno horizontal
    assert L.divisions([(9.0, 86.5, 19.0, 232.0), (93.5, 171.0, 19.0, 232.0)], 2.0) == ([90.0], [])
    assert L.divisions([(5.0, 95.0, 5.0, 95.0)], 2.0) == ([], [])


def test_divisiones_al_borde_real_de_los_marcos():
    # P1 medida en Revit: marco de puerta 0-100 junto al marco del fijo 100-331.5 -> 100, no el medio (97.25)
    panes = [(10.5, 89.5, 8.5, 219.5), (105.0, 326.5, 5.0, 225.0)]
    solids = [(0.0, 100.0, 0.0, 230.0), (2.0, 98.0, 0.0, 228.0), (100.0, 331.5, 0.0, 230.0)] + panes
    assert L.divisions(panes, 2.0, solids) == ([100.0], [])
    # V1 corredera: hojas traslapadas, sin borde comun -> al medio
    panes = [(9.0, 86.5, 19.0, 232.0), (93.5, 171.0, 19.0, 232.0)]
    solids = [(0.0, 180.0, 10.0, 241.0), (2.0, 93.5, 12.0, 239.0), (86.5, 178.0, 12.0, 239.0)] + panes
    assert L.divisions(panes, 2.0, solids) == ([90.0], [])


def test_aviso_de_sobrecarga_bajo_95():
    v = r("windows", u"V1")
    assert not L.needs_load_note(v)  # sin antepecho legible
    for low, expected in ((0.0, True), (94.9, True), (95.0, False), (120.0, False)):
        v["min_sill_cm"] = low
        assert L.needs_load_note(v) == expected, low
    p = r("doors", u"P1")
    p["min_sill_cm"] = 0.0
    assert not L.needs_load_note(p)


def test_especificacion_editada_se_detecta():
    a, b = r("doors", u"P1"), r("doors", u"P2")
    L.keep_original_specs([a, b])
    a["mln"] = u"MARCO ALUMINIO"
    assert L.spec_changed(a) and not L.spec_changed(b)
    a["mln"] = u""
    assert not L.spec_changed(a)


# --- Tarea 4: memoria de la marca de planta ---

def test_planta_por_defecto_segun_categoria():
    rows = [r("doors", u"P1"), r("windows", u"V1")]
    L.apply_plan_memory(rows, {}, u"m")
    assert rows[0]["plan"] is True and rows[1]["plan"] is False


def test_planta_recordada_por_tipo_y_modelo():
    pv = r("windows", u"PV1")
    pv["plan"] = True
    mem = L.remember_plan([pv], {}, u"m")
    fresh = r("windows", u"PV1")
    fresh["uid"] = pv["uid"]
    L.apply_plan_memory([fresh], mem, u"m")
    assert fresh["plan"] is True
    other = r("windows", u"PV1")
    other["uid"] = pv["uid"]
    L.apply_plan_memory([other], mem, u"otro modelo")
    assert other["plan"] is False


def test_marca_de_95_por_defecto_y_recordada():
    v, p = r("windows", u"V1"), r("doors", u"P1")
    v["min_sill_cm"] = 40.0
    L.apply_plan_memory([v, p], {}, u"m", "load", L.needs_load_note)
    assert v["load"] is True and p["load"] is False
    v["load"], p["load"] = False, True
    mem = L.remember_plan([v, p], {}, u"m", "load")
    L.apply_plan_memory([v, p], mem, u"m", "load", L.needs_load_note)
    assert v["load"] is False and p["load"] is True and "plan" not in mem[u"m"]


def test_recordar_no_muta_la_memoria_original():
    mem = {u"m": {u"x": False}}
    pv = r("windows", u"PV1")
    pv["plan"] = True
    new = L.remember_plan([pv], mem, u"m")
    assert mem == {u"m": {u"x": False}} and new[u"m"][pv["uid"]] is True and new[u"m"][u"x"] is False


def test_memoria_corrupta_da_vacio():
    path = os.path.join(tempfile.mkdtemp(), "planta.json")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"{no es json")
    assert L.load_memory(path) == {}
    assert L.load_memory(path + ".no-existe") == {}
    L.save_memory(path, {u"m": {u"x": True}})
    assert L.load_memory(path) == {u"m": {u"x": True}}


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  " + name)
