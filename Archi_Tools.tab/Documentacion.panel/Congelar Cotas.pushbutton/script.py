# -*- coding: UTF-8 -*-
"""Congelar cotas: deja las cotas lineales de la vista activa (o las seleccionadas) midiendo contra
lineas de detalle agrupadas por vista, para que no se borren ni cambien al mover o reemplazar muros,
muebles, etc. Volver a ejecutarlo actualiza la vista. La logica vive en freeze.py."""
from pyrevit import revit, DB, forms, script

import freeze

doc = revit.doc
view = revit.active_view
output = script.get_output()
config = script.get_config()


def candidates():
    sel = [doc.GetElement(i) for i in revit.uidoc.Selection.GetElementIds()]
    sel = [e for e in sel if isinstance(e, DB.Dimension)]
    pool = sel or list(DB.FilteredElementCollector(doc, view.Id).OfClass(DB.Dimension))
    dims = [d for d in pool if d.DimensionShape == DB.DimensionShape.Linear and freeze.needs_freeze(doc, d)]
    return dims, bool(sel)


dims, from_selection = candidates()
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
       u"Las referencias a ejes, niveles y planos de referencia se mantienen. Las líneas quedan en el "
       u"grupo de detalle \"%s...\" de la vista; las que ya no use ninguna cota se borran.\n\n"
       u"Desde ahora esas cotas NO siguen los cambios del modelo. Se deshace con Ctrl+Z."
       % (len(dims), origin, style_name, freeze.GROUP_PREFIX)) if dims else (
       u"No hay cotas nuevas que congelar. Se actualizará el grupo de la vista: se ajustará el largo de "
       u"sus líneas y se borrarán las que ya no use ninguna cota.")
if not forms.alert(msg, yes=True, no=True):
    script.exit()

with revit.Transaction(u"Congelar cotas"):
    done, failed, created = freeze.freeze_all(doc, view, dims, styles[style_name]) if dims else (0, [], [])
    # el reagrupado puede fallar (grupo tomado por otro usuario); no debe deshacer las cotas ya congeladas
    group_error = None
    old = freeze.find_group(doc, view)
    if old is not None and doc.IsWorkshared and \
            DB.WorksharingUtils.GetCheckoutStatus(doc, old.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        group_error = u"otro usuario tiene tomado el grupo de la vista"
    else:
        sub = DB.SubTransaction(doc)
        sub.Start()
        try:
            kept, removed = freeze.regroup(doc, view, created)
            sub.Commit()
        except Exception as ex:
            sub.RollBack()
            group_error = u"%s" % ex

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
