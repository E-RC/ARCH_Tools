# -*- coding: utf-8 -*-
"""Matematica pura de Relax (sin WPF): formas vectoriales, estela y fisica de chispas.

Se prueba con CPython:  python test_relax_math.py
"""
from __future__ import division
import math
import random

SPARK_FRICTION = 0.93   # fraccion de velocidad que conserva una chispa por frame
SPARK_STREAK = 3.0      # largo del trazo de una chispa = velocidad * este factor
SPARK_BOUNCE = 0.6      # fraccion de velocidad que conserva una chispa al rebotar en el marco
SPARK_MIN_SPEED = 0.15  # bajo esta velocidad la chispa se apaga


def regular_polygon(n, r, rot=0.0):
    """Vertices de un poligono regular de n lados y radio r centrado en el origen."""
    return [(r * math.cos(rot + 2 * math.pi * i / n),
             r * math.sin(rot + 2 * math.pi * i / n)) for i in range(n)]


def paddle_hull(w, h):
    """Casco hexagonal alargado de la paleta (tipo nave), origen en la esquina superior izquierda."""
    k = h * 0.6
    return [(0.0, h * 0.5), (k, 0.0), (w - k, 0.0), (w, h * 0.5), (w - k, h), (k, h)]


def ribbon(points, half_w):
    """Poligono de una cinta que se afina desde points[0] (ancho half_w) hasta el ultimo punto.

    points va del mas nuevo al mas viejo. Devuelve [] si hay menos de 3 puntos.
    """
    n = len(points)
    if n < 3:
        return []
    left, right = [], []
    nx, ny = 0.0, 0.0
    for i in range(n):
        ax, ay = points[max(i - 1, 0)]
        bx, by = points[min(i + 1, n - 1)]
        dx, dy = ax - bx, ay - by
        d = math.sqrt(dx * dx + dy * dy)
        if d > 1e-6:
            nx, ny = -dy / d, dx / d
        w = half_w * (1.0 - i / (n - 1.0))
        x, y = points[i]
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    right.reverse()
    return left + right


def new_spark(x, y, angle, speed, life, key):
    """Chispa como lista mutable: [x, y, vx, vy, vida, vida_max, clave_color]."""
    return [x, y, speed * math.cos(angle), speed * math.sin(angle), life, life, key]


def burst(x, y, n, key, speed=(2.0, 7.0), life=(18.0, 38.0),
          angle=None, spread=2 * math.pi, rnd=random):
    """n chispas desde (x, y). angle None = en todas direcciones; si no, abanico de ancho spread."""
    out = []
    for _ in range(int(n)):
        if angle is None:
            a = rnd.uniform(0.0, 2 * math.pi)
        else:
            a = angle + rnd.uniform(-spread / 2.0, spread / 2.0)
        out.append(new_spark(x, y, a, rnd.uniform(speed[0], speed[1]),
                             rnd.uniform(life[0], life[1]), key))
    return out


def step_sparks(sparks, step, bounds=None):
    """Avanza las chispas step frames (60 fps = 1.0) y devuelve solo las que siguen vivas.

    bounds = (x0, y0, x1, y1): las chispas rebotan en ese marco perdiendo velocidad.
    """
    fr = SPARK_FRICTION ** step
    alive = []
    for s in sparks:
        s[0] += s[2] * step
        s[1] += s[3] * step
        if bounds:
            x0, y0, x1, y1 = bounds
            if s[0] < x0 or s[0] > x1:
                s[0] = 2 * (x0 if s[0] < x0 else x1) - s[0]
                s[2] = -s[2] * SPARK_BOUNCE
                s[3] *= SPARK_BOUNCE
            if s[1] < y0 or s[1] > y1:
                s[1] = 2 * (y0 if s[1] < y0 else y1) - s[1]
                s[3] = -s[3] * SPARK_BOUNCE
                s[2] *= SPARK_BOUNCE
        s[2] *= fr
        s[3] *= fr
        s[4] -= step
        if s[4] > 0 and (abs(s[2]) + abs(s[3])) > SPARK_MIN_SPEED:
            alive.append(s)
    return alive


def spark_segment(s):
    """Segmento (x0, y0, x1, y1) que dibuja la chispa: se alarga con la velocidad."""
    return (s[0], s[1], s[0] - s[2] * SPARK_STREAK, s[1] - s[3] * SPARK_STREAK)


def combo_boost(combo):
    """Multiplicador de chispas por combo (ladrillos seguidos sin tocar la paleta): 1x a 2.5x."""
    return 1.0 + 0.15 * min(max(combo - 1, 0), 10)


def ease_out(t):
    """Curva de salida cuadratica en [0, 1]."""
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) * (1.0 - t)
