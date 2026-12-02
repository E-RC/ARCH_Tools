# -*- coding: utf-8 -*-
"""Aviso de version nueva en el icono del boton Actualizar (IronPython 2.7 y CPython).

El boton lee aqui el ultimo tag publicado que se vio en GitHub, guardado en un
JSON local, para pintar el icono al cargar sin tocar la red. La consulta a
GitHub corre en segundo plano y solo cuando la cache tiene mas de MAX_AGE.
"""
from __future__ import unicode_literals

import io
import json

from archi_update.versioning import latest_tag, parse_semver

MAX_AGE_SECONDS = 6 * 3600
TAGS_URL = "https://api.github.com/repos/E-RC/ARCH_Tools/tags?per_page=100"


def read_cache(path):
    """{'checked_at': float, 'latest': 'vX.Y.Z'} o None ante cualquier problema."""
    try:
        with io.open(path, encoding="utf-8") as f:
            data = json.load(f)
        checked_at = float(data["checked_at"])
        latest = data["latest"]
    except (IOError, OSError, ValueError, KeyError, TypeError):
        return None
    if parse_semver(latest) is None:
        return None
    return {"checked_at": checked_at, "latest": latest}


def write_cache(path, latest, now):
    text = json.dumps({"checked_at": now, "latest": latest})
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(type("")(text))


def is_fresh(cache, now, max_age=MAX_AGE_SECONDS):
    # Un reloj atrasado (checked_at en el futuro) cuenta como vencido.
    return cache is not None and 0 <= now - cache["checked_at"] < max_age


def latest_from_tags_json(text):
    """Mayor tag semver de la respuesta de /repos/.../tags, o None."""
    try:
        names = [item["name"] for item in json.loads(text)]
    except (ValueError, KeyError, TypeError):
        return None
    return latest_tag(names)


def has_newer(installed, latest):
    """True solo si las dos versiones son semver validas y latest es mayor."""
    a, b = parse_semver(installed), parse_semver(latest)
    return a is not None and b is not None and b > a
