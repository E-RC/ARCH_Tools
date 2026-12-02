# -*- coding: UTF-8 -*-
"""Fichas PV: marca de propiedad con Extensible Storage.

Todo lo que crea la herramienta lleva esta marca: las leyendas (TypeUid = categoria, "doors" o "windows") y lo
dibujado en ellas (TypeUid = UniqueId del tipo de la ficha). Asi, al volver a correr, solo se borra o mueve lo propio y lo que el usuario agrego a mano se conserva.
"""
import System
from Autodesk.Revit import DB
from Autodesk.Revit.DB import ExtensibleStorage as ES

SCHEMA_GUID = System.Guid("1d00b487-377e-44b9-9853-74c065a22dc6")  # no cambiar: identifica lo creado por Fichas PV
LEGEND, ITEM = "legend", "item"


def _schema():
    schema = ES.Schema.Lookup(SCHEMA_GUID)
    if schema is not None:
        return schema
    builder = ES.SchemaBuilder(SCHEMA_GUID)
    builder.SetSchemaName("ArchiplanFichasPV")
    builder.SetReadAccessLevel(ES.AccessLevel.Public)
    builder.SetWriteAccessLevel(ES.AccessLevel.Public)
    builder.AddSimpleField("Kind", System.String)
    builder.AddSimpleField("TypeUid", System.String)
    return builder.Finish()


def mark(element, kind, type_uid):
    schema = _schema()
    entity = ES.Entity(schema)
    entity.Set[System.String]("Kind", kind)
    entity.Set[System.String]("TypeUid", type_uid or u"")
    element.SetEntity(entity)


def read_mark(element):
    """(kind, type_uid) o (None, None) si no es de Fichas PV."""
    schema = ES.Schema.Lookup(SCHEMA_GUID)
    if schema is None or element is None:
        return None, None
    entity = element.GetEntity(schema)
    if entity is None or not entity.IsValid():
        return None, None
    return entity.Get[System.String]("Kind"), entity.Get[System.String]("TypeUid")


def owned(doc, kind, view_id=None):
    """Elementos con la marca `kind` (en una vista, si se da view_id)."""
    if ES.Schema.Lookup(SCHEMA_GUID) is None:
        return []
    collector = DB.FilteredElementCollector(doc, view_id) if view_id is not None else DB.FilteredElementCollector(doc)
    found = collector.WherePasses(ES.ExtensibleStorageFilter(SCHEMA_GUID))
    return [e for e in found if read_mark(e)[0] == kind]
