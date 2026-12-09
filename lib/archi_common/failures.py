# -*- coding: UTF-8 -*-
"""Preprocesadores de fallos de Revit que comparten varios botones (IronPython 2.7)."""
from Autodesk.Revit import DB


class ResolveFailures(DB.IFailuresPreprocessor):
    """Borra las advertencias y aplica la resolucion por defecto de Revit a los
    errores que la tienen (p. ej. "Can't keep wall and floor joined": separar).
    Asi ninguno abre un dialogo modal."""

    def PreprocessFailures(self, accessor):
        resolved = False
        for f in list(accessor.GetFailureMessages()):
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                accessor.DeleteWarning(f)
            elif f.HasResolutions():
                accessor.ResolveFailure(f)
                resolved = True
        if resolved:
            return DB.FailureProcessingResult.ProceedWithCommit
        return DB.FailureProcessingResult.Continue
