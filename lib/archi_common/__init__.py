# -*- coding: utf-8 -*-
"""Utilidades comunes de Archiplan.extension (IronPython 2.7)."""


def eid(element_id):
    """Valor entero de un ElementId: .Value desde Revit 2024; .IntegerValue ya no existe en 2026."""
    if element_id is None:
        return None
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


class checked_transaction(object):
    """Context manager sobre DB.Transaction que comprueba TransactionStatus.Committed.

    `revit.Transaction` de pyRevit no informa si Revit deshizo los cambios al confirmar.
    """
    def __init__(self, doc, name, db_module=None):
        if db_module is None:
            from Autodesk.Revit import DB as db_module
        self._db = db_module
        self._t = db_module.Transaction(doc, name)
        self.status = None
        self.committed = False

    def __enter__(self):
        self._t.Start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            try:
                if self._t.HasStarted():
                    self._t.RollBack()
            except Exception:
                pass
            return False
        self.status = self._t.Commit()
        self.committed = (self.status == self._db.TransactionStatus.Committed)
        return False
