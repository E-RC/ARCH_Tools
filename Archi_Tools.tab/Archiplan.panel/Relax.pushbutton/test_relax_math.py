# -*- coding: utf-8 -*-
"""Self-check de relax_math.py y relax_levels.py. Correr con CPython:  python test_relax_math.py"""
import math
import random

import relax_gags as G
import relax_levels as LV
import relax_math as M


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


def test_poligono_regular_tiene_radio_constante():
    pts = M.regular_polygon(6, 10.0, 0.3)
    assert len(pts) == 6
    assert all(close(math.hypot(x, y), 10.0) for x, y in pts)


def test_casco_de_paleta_cabe_en_su_caja():
    pts = M.paddle_hull(112.0, 14.0)
    assert min(x for x, _ in pts) == 0.0 and max(x for x, _ in pts) == 112.0
    assert min(y for _, y in pts) == 0.0 and max(y for _, y in pts) == 14.0


def test_cinta_se_afina_hasta_la_cola():
    pts = [(100.0 - 5 * i, 50.0) for i in range(10)]  # bola yendo hacia +x
    poly = M.ribbon(pts, 6.0)
    assert len(poly) == 20
    # cabeza: ancho total 12 en vertical; cola: ancho 0
    assert close(abs(poly[0][1] - poly[-1][1]), 12.0)
    assert close(poly[9][1], poly[10][1])


def test_cinta_quieta_o_corta_no_falla():
    assert M.ribbon([(1.0, 1.0), (1.0, 1.0)], 5.0) == []
    poly = M.ribbon([(1.0, 1.0)] * 5, 5.0)  # sin direccion: ancho cero, sin division por cero
    assert len(poly) == 10


def test_chispas_frenan_y_mueren():
    rnd = random.Random(1)
    sparks = M.burst(0.0, 0.0, 20, "k", speed=(3.0, 3.0), life=(10.0, 10.0), rnd=rnd)
    assert len(sparks) == 20
    v0 = math.hypot(sparks[0][2], sparks[0][3])
    sparks = M.step_sparks(sparks, 1.0)
    assert len(sparks) == 20
    assert math.hypot(sparks[0][2], sparks[0][3]) < v0
    for _ in range(12):
        sparks = M.step_sparks(sparks, 1.0)
    assert sparks == []


def test_abanico_respeta_el_angulo():
    rnd = random.Random(2)
    up = -math.pi / 2
    for s in M.burst(0.0, 0.0, 50, "k", angle=up, spread=0.5, rnd=rnd):
        a = math.atan2(s[3], s[2])
        assert abs(a - up) <= 0.25 + 1e-9


def test_segmento_apunta_contra_la_velocidad():
    x0, y0, x1, y1 = M.spark_segment([10.0, 10.0, 2.0, 0.0, 5, 5, "k"])
    assert (x0, y0) == (10.0, 10.0) and x1 < x0 and y1 == y0


def test_chispas_rebotan_dentro_del_marco():
    s = M.new_spark(98.0, 50.0, 0.0, 5.0, 30, "k")  # va hacia +x, el muro esta en 100
    out = M.step_sparks([s], 1.0, bounds=(0.0, 0.0, 100.0, 100.0))
    assert len(out) == 1
    x, _, vx, _ = out[0][:4]
    assert x <= 100.0 and vx < 0  # quedo dentro y ahora va hacia -x
    assert abs(vx) < 5.0 * M.SPARK_FRICTION  # perdio velocidad en el rebote


def test_combo_multiplica_y_tiene_techo():
    assert M.combo_boost(0) == 1.0 and M.combo_boost(1) == 1.0
    assert M.combo_boost(3) > M.combo_boost(2)
    assert M.combo_boost(50) == M.combo_boost(11) == 2.5


def test_gags_no_repiten_la_anterior():
    g = G.Gags(random.Random(4))
    for event in G.GAGS:
        prev = None
        for _ in range(30):
            cur = g.pick(event)
            assert cur in G.GAGS[event] and cur != prev
            prev = cur


def test_titulos_de_nivel_nunca_se_acaban():
    assert G.level_title(1) == G.LEVEL_TITLES[0]
    n = len(G.LEVEL_TITLES)
    assert G.level_title(n) == G.LEVEL_TITLES[-1]
    assert G.level_title(n + 1) != G.level_title(n + 2)
    assert set(G.POWERUP_GAGS) == {"E", "M", "L", "S"}


def test_ease_out_acotado():
    assert M.ease_out(-1) == 0.0 and M.ease_out(2) == 1.0 and M.ease_out(0.5) == 0.75


def test_niveles_validos_y_repetibles():
    for level in range(1, 10):
        cells = LV.build_pattern(level)
        assert cells, level
        assert all(0 <= c < LV.COLS and 0 <= r < LV.ROWS for c, r in cells), level
        assert set(cells.values()) <= {"ring", "letter", "swoosh"}, level
        assert cells == LV.build_pattern(level), level  # semilla fija por nivel


if __name__ == "__main__":
    n = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
    print("OK: {0} pruebas".format(n))
