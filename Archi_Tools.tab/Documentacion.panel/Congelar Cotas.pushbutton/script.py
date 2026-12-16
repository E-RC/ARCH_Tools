# -*- coding: UTF-8 -*-
"""Congelar cotas: deja las cotas lineales de la vista activa (o las seleccionadas) midiendo contra
lineas de detalle agrupadas por vista, para que no se borren ni cambien al mover o reemplazar muros,
muebles, etc. Volver a ejecutarlo actualiza la vista. La logica vive en freeze.py."""
from pyrevit import revit, DB, forms, script
from archi_common import checked_transaction

import freeze

doc = revit.doc
view = revit.active_view
output = script.get_output()
config = script.get_config()


def candidates(keep):
    sel = [doc.GetElement(i) for i in revit.uidoc.Selection.GetElementIds()]
    sel = [e for e in sel if isinstance(e, DB.Dimension)]
    pool = sel or list(DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Dimension))
    dims = [d for d in pool if d.DimensionShape == DB.DimensionShape.Linear and freeze.needs_freeze(doc, d, keep)]
    return dims, bool(sel)


ONLY_MODEL = u"Solo las referencias al modelo (ejes, niveles y planos se mantienen)"
ALL_REFS = u"Todas, también ejes, niveles y planos de referencia"


def ask_keep():
    """Tipos cuyas referencias se mantienen. Pregunta solo si la respuesta cambia algo."""
    if candidates(freeze.KEEP_TYPES)[0] == candidates(())[0]:
        return freeze.KEEP_TYPES
    last = config.get_option("freeze_datums", False)
    choice = forms.CommandSwitchWindow.show(
        [ALL_REFS, ONLY_MODEL] if last else [ONLY_MODEL, ALL_REFS],
        message=u"¿Qué referencias de las cotas congelar?")
    if not choice:
        script.exit()
    config.freeze_datums = choice == ALL_REFS
    script.save_config()
    return () if config.freeze_datums else freeze.KEEP_TYPES


DETAIL_VIEWS = (DB.ViewType.FloorPlan, DB.ViewType.CeilingPlan, DB.ViewType.AreaPlan, DB.ViewType.EngineeringPlan,
                DB.ViewType.Section, DB.ViewType.Elevation, DB.ViewType.Detail)
if view.ViewType not in DETAIL_VIEWS:
    forms.alert(u"Abre una planta, corte, elevación o vista de detalle: en esta vista no se pueden "
                u"dibujar líneas de detalle.", exitscript=True)

keep = ask_keep()
dims, from_selection = candidates(keep)
group = freeze.find_group(doc, view)
if not dims and group is None:
    forms.alert(u"No hay cotas lineales asociadas al modelo para congelar en esta vista o selección.", exitscript=True)

styles = freeze.line_styles(doc)
last = config.get_option("line_style", None)
style_name = None
if dims:
    style_name = forms.ask_for_one_item(
        sorted(styles), default=last if last in styles else None,
        prompt=u"Estilo de línea para las marcas de las cotas congeladas:", title=u"Congelar cotas")
    if not style_name:
        script.exit()
    config.line_style = style_name
    script.save_config()

origin = u"seleccionadas" if from_selection else u"de la vista \"%s\"" % view.Name
msg = (u"Se congelarán %d cotas lineales %s con líneas de detalle \"%s\".\n\n"
       u"%s Las líneas quedan en el "
       u"grupo de detalle \"%s...\" de la vista; las que ya no use ninguna cota se borran.\n\n"
       u"Desde ahora esas cotas NO siguen los cambios del modelo. Se deshace con Ctrl+Z."
       % (len(dims), origin, style_name,
          u"Las referencias a ejes, niveles y planos de referencia se mantienen." if keep else
          u"También se congelan las referencias a ejes, niveles y planos de referencia.",
          freeze.GROUP_PREFIX)) if dims else (
       u"No hay cotas nuevas que congelar. Se actualizará el grupo de la vista: se ajustará el largo de "
       u"sus líneas y se borrarán las que ya no use ninguna cota.")
if not forms.alert(msg, yes=True, no=True):
    script.exit()

with checked_transaction(doc, u"Congelar cotas") as tx:
    done, failed, created = freeze.freeze_all(doc, view, dims, styles[style_name], keep) if dims else (0, [], [])
    # el reagrupado puede fallar (grupo tomado por otro usuario); no debe deshacer las cotas ya congeladas
    old = freeze.find_group(doc, view)
    group_error = freeze.blocked(doc, old) if old is not None else None
    if group_error is None:
        sub = DB.SubTransaction(doc)
        sub.Start()
        try:
            kept, removed = freeze.regroup(doc, view, created)
            sub.Commit()
        except Exception as ex:
            sub.RollBack()
            group_error = u"%s" % ex

if not tx.committed:
    forms.alert(u"Revit deshizo los cambios ({}). Ninguna cota fue congelada.".format(tx.status), title=u"Congelar cotas")
    script.exit()

if group_error is None:
    output.print_md(u"**Congelar cotas:** %d de %d congeladas. Grupo de la vista: %d líneas (%d borradas por no usarse)."
                    % (done, len(dims), kept, removed))
else:
    output.print_md(u"**Congelar cotas:** %d de %d congeladas. **No se pudo agrupar** (%s): las %d líneas nuevas "
                    u"quedan sueltas en la vista. Vuelve a ejecutarlo cuando el grupo esté libre."
                    % (done, len(dims), group_error, len(created)))
if failed:
    output.print_md(u"Quedaron sin congelar (sin cambios):")
    for dim_id, reason in failed:
        output.print_md(u"- %s %s" % (output.linkify(dim_id), reason))
