# -*- coding: UTF-8 -*-
"""Fichas PV: leyendas con una ficha por tipo de puerta o ventana (planta, elevacion, cotas, rotulo y
especificaciones). No crea laminas: las leyendas las ubica el usuario.
Diseno: docs/historial/specs/2026-12-01-fichas-puertas-ventanas-design.md del repo privado.

La logica pura vive en fichas_logic.py (python test_fichas_logic.py); lo que toca Revit, en revit_read,
owner y legend_build.
"""
import clr
clr.AddReference("PresentationFramework")  # sin esto, en un motor limpio no existe System.Windows.Controls
clr.AddReference("PresentationCore")
from System import Predicate
from System.Collections.Generic import List
from System.Windows import Visibility
from System.Windows.Controls import DataGridCell, DataGridEditingUnit
from System.Windows.Data import ListCollectionView, PropertyGroupDescription
from System.Windows.Media import VisualTreeHelper
from pyrevit import revit, DB, forms

from archi_common.paths import user_data_path
import fichas_logic as L
import legend_build
import owner
import revit_read
from revit_read import eid

CATEGORY_LABEL = {"doors": u"PUERTAS", "windows": u"VENTANAS"}  # encabezado de grupo de la tabla
NEW_LEGEND = u"(Nueva leyenda)"
CHECK_COLUMNS = {u"Incluir": "Include", u"Planta": "Plan", u"Nota 95": "Load"}
MAX_ROW_CM = 80.0  # ancho de papel de una fila de fichas en la leyenda (ancho util de un A1)
GAP_CM = 3.0       # separacion de papel entre fichas
TEMP_SPACING_FT = 300.0  # separacion de los origenes provisorios de las fichas nuevas (mas que cualquier ficha)


class RowItem(object):
    """Fila del DataGrid; enlaza con el dict de fichas_logic."""

    def __init__(self, row, repeated, in_legend):
        self.row = row
        self.Repeated = repeated
        self.InLegend = in_legend

    @property
    def Include(self):
        return self.row["include"]

    @Include.setter
    def Include(self, value):
        self.row["include"] = bool(value)

    @property
    def Plan(self):
        return self.row["plan"]

    @Plan.setter
    def Plan(self, value):
        self.row["plan"] = bool(value)

    @property
    def Load(self):
        return self.row["load"]

    @Load.setter
    def Load(self, value):
        self.row["load"] = bool(value)

    @property
    def Tag(self):
        return self.row["tag"] or u"(sin Type Mark)"

    @property
    def TypeName(self):
        return self.row["type_name"]

    @property
    def FamilyName(self):
        return self.row["family_name"]

    @property
    def Category(self):
        return CATEGORY_LABEL[self.row["category"]]

    @property
    def Count(self):
        return self.row["count"]

    @property
    def Des(self):
        return self.row["des"]

    @Des.setter
    def Des(self, value):
        self.row["des"] = value or u""

    @property
    def Mln(self):
        return self.row["mln"]

    @Mln.setter
    def Mln(self, value):
        self.row["mln"] = (value or u"").replace(u"\r\n", u"\n")  # el TextBox entrega CRLF; la ficha usa \n

    @property
    def Edited(self):
        return u"sí" if L.spec_changed(self.row) else u""


def _cell_under(element):
    """La celda de la tabla que contiene `element` (lo que recibio el clic), o None."""
    while element is not None and not isinstance(element, DataGridCell):
        try:
            element = VisualTreeHelper.GetParent(element)
        except Exception:  # elementos de texto, que no son Visual
            return None
    return element


def _scale(text):
    try:
        value = int(text.strip())
    except ValueError:
        return None
    return value if 1 <= value <= 500 else None


class FichasWindow(forms.WPFWindow):
    def __init__(self, rows, legends, placed, warnings, contents):
        """legends: {categoria: [vista]} de leyendas destino posibles; placed: {uid: nombre de su leyenda};
        contents: {id de leyenda: set(ids de tipo)} de lo que ya muestra cada leyenda."""
        forms.WPFWindow.__init__(self, "ui.xaml")
        self.result = None
        self.rows = rows
        self.placed = placed
        self.legends = legends
        self.contents = contents
        self._repeated = L.duplicate_tags(rows)
        notes = list(warnings)
        if self._repeated:
            notes.append(u"Type Mark repetido (probablemente mal etiquetado): " + u"; ".join(
                u"%s en %s" % (tag, u", ".join(names)) for tag, names in sorted(self._repeated.items())))
        self.warn_txt.Text = u"\n".join(notes)
        for prefix, cat in (("door", "doors"), ("win", "windows")):
            combo = getattr(self, prefix + "_dest_cb")
            combo.Items.Add(NEW_LEGEND)
            own = 0
            for i, view in enumerate(legends[cat]):
                mine = legend_build.is_own(view)
                combo.Items.Add(view.Name if mine else view.Name + u"  (hecha a mano)")
                own = i + 1 if mine else own
            combo.SelectedIndex = own  # parte en la ultima de Fichas PV o, si no hay, en una nueva
        self._refresh()
        self.grid_selection(None, None)

    def _categories(self):
        cats = set()
        if self.doors_chk.IsChecked:
            cats.add("doors")
        if self.windows_chk.IsChecked:
            cats.add("windows")
        return cats

    def _refresh(self):
        """Muestra, agrupadas por categoria, solo las filas de las categorias marcadas que calzan con la busqueda;
        las otras conservan sus casillas."""
        cats = self._categories()
        view = ListCollectionView(List[object]([RowItem(x, x["tag"] in self._repeated, self.placed.get(x["uid"], u""))
                                                for x in self.rows if x["category"] in cats]))
        view.GroupDescriptions.Add(PropertyGroupDescription("Category"))
        view.Filter = Predicate[object](self._match)
        self.type_grid.ItemsSource = view
        for prefix, cat in (("door", "doors"), ("win", "windows")):
            combo = getattr(self, prefix + "_dest_cb")
            combo.IsEnabled = cat in cats
            new = combo.SelectedIndex <= 0  # nueva, o -1 si aun no hay nada elegido (al armar la ventana); escala y nombre solo valen para una leyenda nueva
            for field in ("_scale_txt", "_name_txt"):
                getattr(self, prefix + field).IsEnabled = cat in cats and new
            label = u"Puertas" if cat == "doors" else u"Ventanas"
            if cat not in cats:
                note = u"%s desmarcadas arriba: no se generan." % label
            elif new:
                note = u""
            else:  # la escala gris muestra la de la leyenda elegida, no la de una nueva
                getattr(self, prefix + "_scale_txt").Text = str(self.legends[cat][combo.SelectedIndex - 1].Scale)
                note = u"Se usa la leyenda elegida, con su escala y su nombre."
            getattr(self, prefix + "_note").Text = note
        self._update_count()

    def _match(self, item):
        text = (self.search_txt.Text or u"").strip().lower()
        return not text or text in (u"%s %s %s" % (item.Tag, item.TypeName, item.FamilyName)).lower()

    def search_changed(self, sender, args):
        if getattr(self, "rows", None) is None:
            return
        self.type_grid.CommitEdit(DataGridEditingUnit.Row, True)
        self.type_grid.ItemsSource.Refresh()

    def _update_count(self):
        """El boton dice cuantas fichas va a generar: asi se ve el resultado antes del clic."""
        cats = self._categories()
        chosen = [x for x in self.rows if x["include"] and x["category"] in cats]
        old = len([x for x in chosen if x["uid"] in self.placed])
        self.ok_btn.Content = (u"Generar %d fichas (%d nuevas, %d a actualizar)" % (len(chosen), len(chosen) - old, old)
                               if chosen else u"Generar fichas")

    def category_changed(self, sender, args):
        if getattr(self, "rows", None) is None:  # el XAML dispara Checked al cargarse
            return
        self.type_grid.CommitEdit()
        self._refresh()

    def _set_include(self, items, value):
        self.type_grid.CommitEdit(DataGridEditingUnit.Row, True)
        for item in list(items):
            item.Include = value
        self.type_grid.Items.Refresh()  # RowItem no avisa sus cambios: se redibuja la tabla
        self._update_count()

    def _set_selected(self, value):
        """Marca o desmarca de una vez las filas elegidas con Ctrl o Shift."""
        self._set_include(self.type_grid.SelectedItems, value)

    def all_click(self, sender, args):
        self._set_include(self.type_grid.ItemsSource, True)  # solo las filas visibles (categorias marcadas)

    def none_click(self, sender, args):
        self._set_include(self.type_grid.ItemsSource, False)

    def grid_selection(self, sender, args):
        """El panel de especificacion edita un solo tipo: se desactiva con varias filas elegidas."""
        one = self.type_grid.SelectedItems.Count == 1
        self.spec_box.Visibility = Visibility.Visible if one else Visibility.Collapsed
        self.spec_hint.Visibility = Visibility.Collapsed if one else Visibility.Visible

    def grid_click(self, sender, args):
        """Clic en una casilla: cambia con un solo clic y, si la fila es parte de una seleccion de varias,
        cambia todas las elegidas sin perder la seleccion."""
        cell = _cell_under(args.OriginalSource)
        attr = CHECK_COLUMNS.get(cell.Column.Header) if cell is not None else None
        if attr is None:
            return
        item = cell.DataContext
        selected = self.type_grid.SelectedItems
        targets = list(selected) if selected.Count > 1 and selected.Contains(item) else [item]
        value = not getattr(item, attr)
        self.type_grid.CommitEdit(DataGridEditingUnit.Row, True)
        for target in targets:
            setattr(target, attr, value)
        self.type_grid.Items.Refresh()
        self._update_count()
        args.Handled = True  # sin esto, la tabla deja seleccionada solo la fila del clic

    def grid_key(self, sender, args):
        if str(args.Key) == "Space" and self.type_grid.SelectedItems.Count > 0:
            self._set_selected(not all(item.Include for item in self.type_grid.SelectedItems))
            args.Handled = True

    def dest_changed(self, sender, args):
        """Al elegir una leyenda existente, marca los tipos que ya muestra y desmarca los demas de su categoria,
        para actualizarla sin tener que recordar que tiene. Con "(Nueva leyenda)" no cambia las casillas."""
        if getattr(self, "contents", None) is None:  # el XAML dispara SelectionChanged al cargarse
            return
        cat = "doors" if sender.Name == "door_dest_cb" else "windows"
        if sender.SelectedIndex > 0:
            shown = self.contents.get(eid(self.legends[cat][sender.SelectedIndex - 1].Id), set())
            for row in self.rows:
                if row["category"] == cat:
                    row["include"] = row["type_id"] in shown
        self._refresh()

    def cancel_click(self, sender, args):
        self.Close()

    def ok_click(self, sender, args):
        self.type_grid.CommitEdit()
        categories = self._categories()
        if not L.select_rows(self.rows, categories):
            forms.alert(u"Marca Puertas, Ventanas o ambas, y al menos un tipo.")
            return
        door_scale, win_scale = _scale(self.door_scale_txt.Text), _scale(self.win_scale_txt.Text)
        if door_scale is None or win_scale is None:
            forms.alert(u"Las escalas deben ser números enteros entre 1 y 500.")
            return
        dest = {}
        for prefix, cat in (("door", "doors"), ("win", "windows")):
            index = getattr(self, prefix + "_dest_cb").SelectedIndex
            dest[cat] = self.legends[cat][index - 1] if index > 0 else None
        both = [dest[c] for c in categories if dest[c] is not None]
        if len(both) == 2 and both[0].Id == both[1].Id:
            forms.alert(u"Puertas y ventanas no pueden ir a la misma leyenda: cada leyenda tiene una sola escala.")
            return
        self.result = {
            "categories": categories,
            "scales": {"doors": door_scale, "windows": win_scale},
            "dest": dest,
            "names": {"doors": self.door_name_txt.Text.strip() or u"DETALLE PUERTAS",
                      "windows": self.win_name_txt.Text.strip() or u"DETALLE VENTANAS"},
        }
        self.Close()


class _Quiet(DB.IFailuresPreprocessor):
    """Advertencias de Revit: se borran sin dialogo. Errores: la transaccion se deshace (y la ficha se salta)."""

    def PreprocessFailures(self, accessor):
        for failure in accessor.GetFailureMessages():
            if failure.GetSeverity() == DB.FailureSeverity.Warning:
                accessor.DeleteWarning(failure)
            else:
                return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def _quiet(transaction):
    options = transaction.GetFailureHandlingOptions()
    options.SetFailuresPreprocessor(_Quiet())
    transaction.SetFailureHandlingOptions(options)
    return transaction


def _ficha(doc, report, name, build):
    """Corre build() en su propia transaccion; si falla, la ficha se salta y las demas siguen. True si quedo."""
    t = _quiet(DB.Transaction(doc, u"Ficha " + name))
    t.Start()
    try:
        lost = build()
    except Exception as error:  # FichaError u otra: se anota y se sigue con las demas
        t.RollBack()
        report["skipped"].append((name, u"%s" % error))
        return False
    if t.Commit() != DB.TransactionStatus.Committed:
        report["skipped"].append((name, u"Revit rechazó el cambio al confirmarlo"))
        return False
    report["built"] += 1
    if lost:
        report["lost"].append((name, lost))
    return True


def _generate(doc, rows, cfg, seed):
    """Actualiza las fichas existentes en su lugar y agrega las nuevas a la leyenda destino, todo en un
    TransactionGroup. Devuelve el resumen."""
    chosen = L.select_rows(rows, cfg["categories"])
    names = L.legend_names(chosen)
    fichas = legend_build.find_fichas(doc)
    report = {"built": 0, "updated": 0, "added": {}, "skipped": [], "lost": [], "new_legends": [],
              "specs": 0, "specs_failed": []}
    group = DB.TransactionGroup(doc, u"Fichas PV")
    group.Start()
    try:
        _write_specs(doc, rows, report)
        plans = {}  # id de leyenda -> [leyenda, lo que habia antes de agregar fichas nuevas]
        for row in chosen:
            if row["uid"] in fichas:
                legend, elev = fichas[row["uid"]]
                if _ficha(doc, report, names[row["uid"]],
                          lambda: legend_build.build_ficha(doc, seed, legend, row, elev)):
                    report["updated"] += 1
                plans.setdefault(eid(legend.Id), [legend, None])
        for category in sorted(cfg["categories"]):
            new_rows = [x for x in chosen if x["category"] == category and x["uid"] not in fichas]
            if new_rows:
                legend, before = _add_new(doc, seed, cfg, category, new_rows, names, report)
                if legend is not None:
                    plans.setdefault(eid(legend.Id), [legend, None])[1] = before
        order = dict((x["uid"], i) for i, x in enumerate(L.sort_rows(rows)))
        for legend, before in plans.values():
            _arrange(doc, legend, before, order)
        group.Assimilate()
    except Exception:
        group.RollBack()
        raise
    return report


def _write_specs(doc, rows, report):
    """Guarda en el tipo el nombre y las especificaciones editados en la ventana. Si no se puede (parametro no
    vinculado, tipo tomado por otro usuario), la ficha sale con el texto editado igual y se avisa."""
    for row in [x for x in rows if L.spec_changed(x)]:
        t = _quiet(DB.Transaction(doc, u"Especificación " + (row["tag"] or row["type_name"])))
        t.Start()
        try:
            revit_read.write_specs(doc, row)
        except Exception as error:
            t.RollBack()
            report["specs_failed"].append((row["tag"] or row["type_name"], u"%s" % error))
            continue
        if t.Commit() == DB.TransactionStatus.Committed:
            report["specs"] += 1
        else:
            report["specs_failed"].append((row["tag"] or row["type_name"], u"Revit rechazó el cambio"))


def _add_new(doc, seed, cfg, category, new_rows, names, report):
    """Dibuja las fichas nuevas cada una en un origen provisorio; _arrange las acomoda despues. Los origenes van
    lejos y separados: lineas que se tocan, Revit las une y ya no deja moverlas. Devuelve (leyenda, caja de lo que
    tenia antes), o (None, None) si no salio ninguna ficha en una leyenda nueva."""
    t = _quiet(DB.Transaction(doc, u"Leyenda de fichas"))
    t.Start()
    legend = cfg["dest"][category]
    created = legend is None
    if created:
        legend = legend_build.new_legend(doc, seed, cfg["names"][category], cfg["scales"][category], category)
    elif not legend_build.is_own(legend):
        owner.mark(legend, owner.LEGEND, category)  # leyenda hecha a mano: desde ahora la reconoce como de Fichas PV
    doc.Regenerate()
    before = legend_build.content_box(doc, legend)
    if t.Commit() != DB.TransactionStatus.Committed:
        raise RuntimeError(u"Revit rechazó la leyenda %s" % cfg["names"][category])
    far = TEMP_SPACING_FT
    built = [x for i, x in enumerate(new_rows) if _ficha(doc, report, names[x["uid"]], lambda x=x, i=i:
             legend_build.build_ficha(doc, seed, legend, x, origin=(far * (i + 1), -far)))]
    if created and not built:
        t = _quiet(DB.Transaction(doc, u"Leyenda vacía"))
        t.Start()
        doc.Delete(legend.Id)  # ninguna ficha salio: no se deja una leyenda vacia
        t.Commit()
        return None, None
    if created:
        report["new_legends"].append(legend.Name)
    if built:
        report["added"][legend.Name] = len(built)
    return legend, before


def _arrange(doc, legend, before, order):
    """Acomoda todas las fichas de la leyenda en filas por Type Mark, con el NPT alineado en cada fila. Parten donde estaba la primera ficha; si la leyenda no tenia fichas, bajo lo que tenia a mano."""
    t = _quiet(DB.Transaction(doc, u"Acomodo de fichas"))
    t.Start()
    paper = legend.Scale / 30.48  # cm de papel -> pies de modelo
    far = TEMP_SPACING_FT
    uids = sorted([u for u, (lg, _) in legend_build.find_fichas(doc).items() if lg.Id == legend.Id],
                  key=lambda u: order.get(u, len(order)))
    boxes = [legend_build.ficha_box(doc, legend, u) for u in uids]
    npts = [legend_build.ficha_npt(doc, legend, u) for u in uids]
    npts = [b[1] if n is None else n for b, n in zip(boxes, npts)]
    old = [b for b in boxes if b[0] < far / 2]  # las nuevas estan en los origenes provisorios
    if old:
        x0, top = min(b[0] for b in old), max(b[3] for b in old)
    else:
        x0, top = (before[0], before[1] - GAP_CM * paper) if before else (0.0, 0.0)
    spots = L.pack_npt([(b[2] - b[0], b[3] - n, n - b[1]) for b, n in zip(boxes, npts)],
                       MAX_ROW_CM * paper, GAP_CM * paper)
    # primero cada una a un lugar libre y despues a su sitio: si al pasar se tocan, Revit une sus lineas
    for i, (u, b) in enumerate(zip(uids, boxes)):
        legend_build.move_ficha(doc, legend, u, far * (i + 1) - b[0], -2 * far - b[1])
    doc.Regenerate()
    for i, (u, b, n, (sx, sy)) in enumerate(zip(uids, boxes, npts, spots)):
        legend_build.move_ficha(doc, legend, u, x0 + sx - far * (i + 1), top + sy - n + 2 * far + b[1])
    if t.Commit() != DB.TransactionStatus.Committed:
        raise RuntimeError(u"Revit rechazó el acomodo de las fichas")


def _summary(report, rows, missing):
    lines = [u"Fichas actualizadas: %d" % report["updated"]]
    for name, count in sorted(report["added"].items()):
        lines.append(u"Fichas nuevas en %s: %d" % (name, count))
    if report["new_legends"]:
        lines.append(u"Leyendas nuevas: " + u", ".join(report["new_legends"]))
    if report["specs"]:
        lines.append(u"Especificaciones guardadas en el tipo: %d" % report["specs"])
    if report["specs_failed"]:
        lines.append(u"\nNo se guardaron en el tipo (la ficha sí usa el texto editado):\n" + u"\n".join(
            u"- %s: %s" % s for s in report["specs_failed"]))
    if report["skipped"]:
        lines.append(u"\nSaltadas:\n" + u"\n".join(u"- %s: %s" % s for s in report["skipped"]))
    if report["lost"]:
        lines.append(u"\nAl actualizar se borraron elementos agregados a mano que dependían de la ficha "
                     u"(ej. cotas a sus líneas):\n" + u"\n".join(u"- %s: %d" % x for x in report["lost"]))
    if report["orphans"]:
        lines.append(u"\nFichas de tipos que ya no están puestos en el modelo (no se borraron):\n- "
                     + u"\n- ".join(report["orphans"]))
    repeated = L.duplicate_tags([x for x in rows if x["include"]])
    if repeated:
        lines.append(u"\nType Mark repetido, revisar el etiquetado:\n" + u"\n".join(
            u"- %s: %s" % (tag, u", ".join(names)) for tag, names in sorted(repeated.items())))
    no_tag = [x["type_name"] for x in rows if x["include"] and not x["tag"]]
    if no_tag:
        lines.append(u"\nTipos sin Type Mark: %d (se rotularon con el nombre del tipo)" % len(no_tag))
    if missing:
        lines.append(u"\nParámetros no vinculados a Puertas y Ventanas: " + u", ".join(missing))
    return u"\n".join(lines)


def main():
    doc = revit.doc
    seed = legend_build.find_seed(doc)
    if seed[0] is None:
        forms.alert(u"Crea una leyenda con un componente de leyenda de cualquier puerta y vuelve a correr Fichas PV.",
                    exitscript=True)  # shortcut: semilla en un .rvt que viaje con la herramienta, cuando haga falta
    rows, skipped_read = revit_read.read_rows(doc)
    if not rows:
        forms.alert(u"El modelo no tiene puertas ni ventanas puestas.", exitscript=True)
    rows = L.sort_rows(rows)
    missing = revit_read.missing_params(doc)
    memory_path = user_data_path("FichasPV", "planta.json")
    memory = L.load_memory(memory_path)
    model_key = doc.PathName or doc.Title
    L.apply_plan_memory(rows, memory, model_key)
    load_path = user_data_path("FichasPV", "sobrecarga.json")
    load_memory = L.load_memory(load_path)
    L.apply_plan_memory(rows, load_memory, model_key, "load", L.needs_load_note)
    L.keep_original_specs(rows)
    warnings = []
    if missing:
        warnings.append(u"Faltan parámetros (las fichas saldrán sin esos datos): " + u", ".join(missing))
    warnings += [u"%s: %s" % s for s in skipped_read]

    fichas = legend_build.find_fichas(doc)
    placed = dict((uid, legend.Name) for uid, (legend, _) in fichas.items())
    legends = dict((cat, legend_build.destination_legends(doc, cat)) for cat in ("doors", "windows"))
    win = FichasWindow(rows, legends, placed, warnings, legend_build.legend_contents(doc))
    win.ShowDialog()
    cfg = win.result
    if not cfg:
        return
    report = _generate(doc, rows, cfg, seed)
    alive = set(x["uid"] for x in rows)
    report["orphans"] = [u"%s (en %s)" % (_component_type_name(doc, elev), legend.Name)
                         for uid, (legend, elev) in legend_build.find_fichas(doc).items() if uid not in alive]

    memory = L.remember_plan(rows, memory, model_key)
    L.save_memory(memory_path, memory)
    L.save_memory(load_path, L.remember_plan(rows, load_memory, model_key, "load"))
    forms.alert(_summary(report, rows, missing), title=u"Fichas PV")


def _component_type_name(doc, elev):
    typ = doc.GetElement(elev.get_Parameter(DB.BuiltInParameter.LEGEND_COMPONENT).AsElementId())
    return DB.Element.Name.__get__(typ) if typ is not None else u"?"


if __name__ == "__main__":
    main()
