# -*- coding: utf-8 -*-
"""Patrones de ladrillos de Relax (logica pura, sin WPF).

Nivel 1: logo ARCHIPLAN. Niveles siguientes: disposiciones clasicas
que rotan y se endurecen progresivamente. Prueba: python test_relax_math.py
"""
from __future__ import division
import math
import random

COLS, ROWS = 23, 13


def _pattern_logo():
    """Logo ARCHIPLAN: anillo + letra A + swoosh rojo."""
    cells = {}
    for r in range(ROWS):
        for c in range(COLS):
            # coordenadas normalizadas [-1, 1] centradas en la grilla
            x = (c + 0.5) / COLS * 2.0 - 1.0
            y = (r + 0.5) / ROWS * 2.0 - 1.0
            d = math.sqrt(x * x + y * y)
            kind = None

            # anillo exterior
            if 0.80 <= d <= 1.0:
                kind = "ring"

            # letra A (dentro del anillo)
            if d < 0.80:
                apex_y, base_y = -0.52, 0.58
                if apex_y <= y <= base_y:
                    t = (y - apex_y) / (base_y - apex_y)
                    half = t * 0.44
                    if abs(abs(x) - half) <= 0.115:          # piernas
                        kind = "letter"
                    elif 0.16 <= y <= 0.32 and abs(x) < half:  # travesano
                        kind = "letter"

            # swoosh rojo: cinta diagonal que cruza el logo (encima de todo)
            fy = 0.22 - 0.25 * x
            if abs(y - fy) <= 0.13:
                kind = "swoosh"

            if kind:
                cells[(c, r)] = kind
    return cells


def _pattern_rows():
    """Filas horizontales clasicas."""
    cells = {}
    kinds = ["swoosh", "ring", "letter", "ring", "letter", "ring", "letter", "ring"]
    for r in range(8):
        for c in range(COLS):
            cells[(c, r)] = kinds[r]
    return cells


def _pattern_pyramid():
    """Piramide centrada."""
    cells = {}
    for r in range(10):
        half = int(round((r + 1) / 10.0 * (COLS / 2.0)))
        for c in range(COLS // 2 - half, COLS // 2 + half + 1):
            if 0 <= c < COLS:
                cells[(c, r)] = "ring" if r % 2 else "letter"
    return cells


def _pattern_checker():
    """Damero con bandas de color."""
    cells = {}
    for r in range(10):
        for c in range(COLS):
            if (c + r) % 2 == 0:
                if r < 2:
                    cells[(c, r)] = "swoosh"
                elif r < 6:
                    cells[(c, r)] = "ring"
                else:
                    cells[(c, r)] = "letter"
    return cells


def _pattern_diamond():
    """Diamante con nucleo resistente."""
    cells = {}
    for r in range(12):
        for c in range(COLS):
            d = abs(c - COLS // 2) / (COLS / 2.0) + abs(r - 5.5) / 6.0
            if d <= 1.0:
                if d < 0.35:
                    cells[(c, r)] = "swoosh"
                elif d < 0.7:
                    cells[(c, r)] = "letter"
                else:
                    cells[(c, r)] = "ring"
    return cells


def _pattern_zigzag():
    """Franjas diagonales."""
    cells = {}
    for r in range(9):
        for c in range(COLS):
            if (c + r * 2) % 8 < 5:
                stripe = (c + r * 2) // 8
                cells[(c, r)] = "ring" if stripe % 2 else "letter"
    return cells


def _pattern_fortress():
    """Muralla superior + torres con pasillos."""
    cells = {}
    for c in range(COLS):
        cells[(c, 0)] = "swoosh"
        cells[(c, 1)] = "ring"
    for c in range(COLS):
        if c % 4 != 3:
            for r in range(3, 9):
                cells[(c, r)] = "letter" if r % 2 else "ring"
    return cells


def build_pattern(level):
    """Devuelve dict {(col, fila): tipo} para el nivel pedido."""
    if level <= 1:
        return _pattern_logo()
    gens = [_pattern_rows, _pattern_pyramid, _pattern_checker,
            _pattern_diamond, _pattern_zigzag, _pattern_fortress]
    cells = gens[(level - 2) % len(gens)]()
    # dificultad: mas ladrillos rojos resistentes (2 golpes) a mayor nivel;
    # semilla fija por nivel para que cada nivel sea siempre igual
    rnd = random.Random(level * 7919)
    hard = min(0.08 + 0.06 * level, 0.55)
    for key in list(cells.keys()):
        if rnd.random() < hard:
            cells[key] = "swoosh"
    return cells
