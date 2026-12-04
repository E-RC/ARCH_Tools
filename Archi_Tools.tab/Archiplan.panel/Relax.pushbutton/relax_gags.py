# -*- coding: UTF-8 -*-
"""Frases de humor de oficina de arquitectura para Relax. Sin WPF: se prueba con CPython.

Relax se publica en el repo publico: nada de nombres de personas, clientes ni proyectos reales.
"""
import random

GAGS = {
    # aviso falso estilo Revit al perder una bola
    "lost": [
        u"La bola está fuera del plano de trabajo.",
        u"La bola no es visible en la vista actual.",
        u"Hay elementos que se superponen. Puedes ignorar esta advertencia.",
        u"Ctrl+Z no está disponible en este juego.",
        u"La bola se fue al vínculo de estructura.",
        u"No se encontró la bola en el archivo central.",
        u"La paleta no tiene un nivel asociado.",
        u"Elemento eliminado. ¿Estaba en otra vista?",
    ],
    "pause": [
        u"Sincronizando con el archivo central...",
        u"Guardando copia local. No apagues el PC.",
        u"Esperando los comentarios del cliente...",
        u"Cargando familias: 1 de 1.284",
        u"Revit no responde. (Es broma: es pausa.)",
        u"Regenerando el modelo...",
    ],
    "over": [
        u"El cliente pidió volver a la primera versión.",
        u"Proyecto observado por la DOM.",
        u"La entrega era ayer.",
        u"Se cayó el archivo central. No había respaldo.",
        u"Faltó un plano en el expediente.",
    ],
    "win": [
        u"Permiso de edificación aprobado.",
        u"Recepción final otorgada.",
        u"Entregado a tiempo. Nadie lo va a creer.",
        u"Cero advertencias en el modelo.",
        u"Planos firmados y timbrados.",
    ],
    "combo": [
        u"¡Demolición sin permiso!",
        u"¡Eso no estaba en el presupuesto!",
        u"¡Purgar elementos no utilizados!",
        u"¡Ajuste de rasante!",
        u"¡Modo obra gruesa!",
        u"¡Ni la retroexcavadora!",
    ],
}

# subtitulo de cada power-up, bajo su nombre
POWERUP_GAGS = {
    "E": u"Ampliación aprobada",
    "M": u"Pegar alineado: mismo lugar",
    "L": u"Apareció el respaldo",
    "S": u"Plazo extendido",
}

LEVEL_TITLES = [
    u"Anteproyecto",
    u"Proyecto municipal",
    u"Revisión A",
    u"Revisión B",
    u"Revisión C",
    u"Revisión C_final",
    u"Revisión C_final_final",
]


def level_title(level):
    """Nombre de la etapa de cada nivel; despues de la lista, versiones sin fin."""
    if level <= len(LEVEL_TITLES):
        return LEVEL_TITLES[max(level, 1) - 1]
    return u"Revisión C_final_v{0}".format(level - len(LEVEL_TITLES) + 1)


class Gags(object):
    """Elige frases al azar sin repetir la anterior del mismo evento."""

    def __init__(self, rnd=None):
        self.rnd = rnd or random.Random()  # azar propio: no altera el del juego
        self.last = {}

    def pick(self, event):
        options = GAGS[event]
        choices = [g for g in options if g != self.last.get(event)] or options
        text = self.rnd.choice(choices)
        self.last[event] = text
        return text
