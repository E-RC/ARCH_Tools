# -*- coding: utf-8 -*-
"""Efectos visuales de Relax en WPF: geometrias vectoriales, chispas, textos flotantes,
anillos de onda y sacudida de camara. La matematica vive en relax_math.py."""
from __future__ import division
import random
import clr

clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")

from System.Collections.Generic import List
from System.Windows import (Point, Visibility, TextAlignment, FontWeights, Thickness,
                            CornerRadius, TextWrapping)
from System.Windows.Controls import Canvas, TextBlock, Border, StackPanel
from System.Windows.Shapes import Path as ShapePath, Ellipse
from System.Windows.Media import (StreamGeometry, SolidColorBrush, Color,
                                  TranslateTransform, FontFamily, PenLineJoin,
                                  PenLineCap)

import relax_math as M

FONT = FontFamily("Bahnschrift, Consolas")


def brush(color, alpha=255):
    """Pincel congelado (WPF lo dibuja mas rapido y se puede compartir)."""
    b = SolidColorBrush(Color.FromArgb(alpha, color.R, color.G, color.B))
    b.Freeze()
    return b


def _figure(ctx, pts, filled, closed):
    ctx.BeginFigure(Point(pts[0][0], pts[0][1]), filled, closed)
    rest = List[Point]()
    for x, y in pts[1:]:
        rest.Add(Point(x, y))
    ctx.PolyLineTo(rest, True, True)


def polygon_geometry(pts):
    """Geometria cerrada y rellena a partir de una lista de (x, y); None si esta vacia."""
    if not pts:
        return None
    g = StreamGeometry()
    ctx = g.Open()
    _figure(ctx, pts, True, True)
    ctx.Close()
    g.Freeze()
    return g


def paddle_geometry(w, h):
    """Casco de la paleta + linea central (detalle de 'nave')."""
    g = StreamGeometry()
    ctx = g.Open()
    _figure(ctx, M.paddle_hull(w, h), True, True)
    k = h * 1.1
    ctx.BeginFigure(Point(k, h * 0.5), False, False)
    ctx.LineTo(Point(w - k, h * 0.5), True, False)
    ctx.Close()
    g.Freeze()
    return g


def lines_geometry(segments):
    """Geometria de segmentos sueltos [(x0, y0, x1, y1), ...]."""
    g = StreamGeometry()
    ctx = g.Open()
    for x0, y0, x1, y1 in segments:
        ctx.BeginFigure(Point(x0, y0), False, False)
        ctx.LineTo(Point(x1, y1), True, False)
    ctx.Close()
    g.Freeze()
    return g


def outline_path(geom, color, thickness, fill_alpha):
    p = ShapePath()
    p.Data = geom
    p.Stroke = brush(color)
    p.StrokeThickness = thickness
    if fill_alpha:
        p.Fill = brush(color, fill_alpha)
    return p


def halo_path(geom, color, thickness, alpha):
    """Halo falso: trazo ancho y translucido bajo el trazo nitido. Brilla sin efectos de GPU."""
    p = ShapePath()
    p.Data = geom
    p.Stroke = brush(color, alpha)
    p.StrokeThickness = thickness
    p.StrokeLineJoin = PenLineJoin.Round
    p.StrokeStartLineCap = PenLineCap.Round
    p.StrokeEndLineCap = PenLineCap.Round
    return p


class Sparks(object):
    """Chispas lineales agrupadas por color: un Path por color y brillo, no un elemento por chispa."""

    def __init__(self, layer, max_sparks):
        self.layer = layer
        self.max = max_sparks
        self.items = []
        self.colors = {}   # clave -> Color
        self.paths = {}    # clave -> (path_brillante, path_tenue, halo_del_brillante)
        self.scale = 1.0   # 0.5 en modo de efectos bajos
        self.bounds = None  # (x0, y0, x1, y1): marco donde rebotan
        self.rnd = random.Random()  # azar propio: los efectos no alteran el del juego

    def emit(self, x, y, color, n, **kw):
        key = (color.R, color.G, color.B)
        if key not in self.paths:
            self.colors[key] = color
            bright = ShapePath()
            bright.Stroke = brush(color)
            bright.StrokeThickness = 2.0
            dim = ShapePath()
            dim.Stroke = brush(color, 110)
            dim.StrokeThickness = 1.5
            halo = halo_path(None, color, 6.0, 55)
            self.layer.Children.Add(halo)
            self.layer.Children.Add(dim)
            self.layer.Children.Add(bright)
            self.paths[key] = (bright, dim, halo)
        n = min(int(n * self.scale), self.max - len(self.items))
        if n > 0:
            self.items.extend(M.burst(x, y, n, key, rnd=self.rnd, **kw))

    def update(self, step):
        if not self.items and not any(p[0].Data or p[1].Data for p in self.paths.values()):
            return
        self.items = M.step_sparks(self.items, step, self.bounds)
        groups = {}
        for s in self.items:
            bright = s[4] > s[5] * 0.45
            groups.setdefault((s[6], bright), []).append(M.spark_segment(s))
        for key, (pb, pd, ph) in self.paths.items():
            for path, is_bright in ((pb, True), (pd, False)):
                segs = groups.get((key, is_bright))
                path.Data = lines_geometry(segs) if segs else None
            ph.Data = pb.Data  # geometria congelada: se comparte sin costo

    def clear(self):
        self.items = []
        for paths in self.paths.values():
            for path in paths:
                path.Data = None


class Popups(object):
    """Textos flotantes (+50, MULTIBOLA...) que suben y se desvanecen. Pool fijo de TextBlocks."""

    def __init__(self, layer, size=14):
        self.items = []
        for _ in range(size):
            tb = TextBlock()
            tb.FontFamily = FONT
            tb.FontWeight = FontWeights.Bold
            tb.Width = 240
            tb.TextAlignment = TextAlignment.Center
            tb.Visibility = Visibility.Hidden
            tr = TranslateTransform()
            tb.RenderTransform = tr
            Canvas.SetLeft(tb, -120)
            layer.Children.Add(tb)
            self.items.append({"tb": tb, "tr": tr, "life": 0.0, "max": 1.0, "y": 0.0})
        self._next = 0

    def spawn(self, x, y, text, color, size=15, life=48.0):
        it = self.items[self._next]
        self._next = (self._next + 1) % len(self.items)
        tb = it["tb"]
        tb.Text = text
        tb.FontSize = size
        tb.Foreground = brush(color)
        tb.Opacity = 1.0
        tb.Visibility = Visibility.Visible
        it["tr"].X = x
        it["y"] = y - size * 0.7
        it["tr"].Y = it["y"]
        it["life"] = life
        it["max"] = life

    def update(self, step):
        for it in self.items:
            if it["life"] <= 0:
                continue
            it["life"] -= step
            if it["life"] <= 0:
                it["tb"].Visibility = Visibility.Hidden
                continue
            it["y"] -= 0.7 * step
            it["tr"].Y = it["y"]
            it["tb"].Opacity = min(1.0, it["life"] / (it["max"] * 0.5))

    def clear(self):
        for it in self.items:
            it["life"] = 0.0
            it["tb"].Visibility = Visibility.Hidden


class Rings(object):
    """Anillos de onda expansivos. Pool fijo de Ellipses."""

    def __init__(self, layer, size=6):
        self.items = []
        for _ in range(size):
            el = Ellipse()
            el.Visibility = Visibility.Hidden
            tr = TranslateTransform()
            el.RenderTransform = tr
            layer.Children.Add(el)
            self.items.append({"el": el, "tr": tr, "t": 1.0, "life": 1.0,
                               "x": 0.0, "y": 0.0, "r": 1.0, "w": 3.0})
        self._next = 0

    def spawn(self, x, y, color, radius, life=30.0, width=3.0):
        it = self.items[self._next]
        self._next = (self._next + 1) % len(self.items)
        it.update({"t": 0.0, "life": life, "x": x, "y": y, "r": radius, "w": width})
        it["el"].Stroke = brush(color)
        it["el"].Visibility = Visibility.Visible
        self._place(it)

    def _place(self, it):
        k = it["t"] / it["life"]
        r = max(1.0, it["r"] * M.ease_out(k))
        el = it["el"]
        el.Width = el.Height = r * 2
        el.StrokeThickness = max(0.5, it["w"] * (1.0 - k))
        el.Opacity = 1.0 - k
        it["tr"].X = it["x"] - r
        it["tr"].Y = it["y"] - r

    def update(self, step):
        for it in self.items:
            if it["t"] >= it["life"]:
                continue
            it["t"] += step
            if it["t"] >= it["life"]:
                it["el"].Visibility = Visibility.Hidden
            else:
                self._place(it)

    def clear(self):
        for it in self.items:
            it["t"] = it["life"]
            it["el"].Visibility = Visibility.Hidden


class Shake(object):
    """Sacudida de camara: desplaza la capa de juego y decae sola."""

    DECAY = 0.86

    def __init__(self, transform):
        self.tr = transform
        self.amp = 0.0
        self.enabled = True
        self.rnd = random.Random()

    def kick(self, amp):
        if self.enabled:
            self.amp = max(self.amp, amp)

    def update(self, step):
        if self.amp <= 0:
            return
        self.amp *= self.DECAY ** step
        if self.amp < 0.3:
            self.amp = 0.0
            self.tr.X = self.tr.Y = 0.0
            return
        self.tr.X = self.rnd.uniform(-self.amp, self.amp)
        self.tr.Y = self.rnd.uniform(-self.amp, self.amp)


class Toast(object):
    """Aviso falso con estilo de advertencia de Revit: entra deslizando y se desvanece."""

    LIFE = 190.0   # frames visibles
    SLIDE = 14.0   # frames de entrada
    FADE = 35.0    # frames de salida

    def __init__(self, layer, x, y, accent, text_color, bg):
        self.box = Border()
        self.box.Width = 300
        self.box.Background = brush(bg, 235)
        self.box.BorderBrush = brush(accent)
        self.box.BorderThickness = Thickness(4, 1, 1, 1)
        self.box.CornerRadius = CornerRadius(3)
        self.box.Padding = Thickness(12, 7, 12, 9)
        stack = StackPanel()
        self.title = TextBlock()
        self.title.FontFamily = FONT
        self.title.FontWeight = FontWeights.Bold
        self.title.FontSize = 14
        self.title.Foreground = brush(accent)
        self.body = TextBlock()
        self.body.FontFamily = FONT
        self.body.FontSize = 13
        self.body.Foreground = brush(text_color)
        self.body.TextWrapping = TextWrapping.Wrap
        self.body.Margin = Thickness(0, 3, 0, 0)
        stack.Children.Add(self.title)
        stack.Children.Add(self.body)
        self.box.Child = stack
        self.tr = TranslateTransform()
        self.box.RenderTransform = self.tr
        self.box.Visibility = Visibility.Hidden
        self.box.IsHitTestVisible = False
        Canvas.SetLeft(self.box, x)
        Canvas.SetTop(self.box, y)
        layer.Children.Add(self.box)
        self.life = 0.0

    def show(self, title, text):
        self.title.Text = title
        self.body.Text = text
        self.life = self.LIFE
        self.box.Visibility = Visibility.Visible
        self.update(0.0)

    def update(self, step):
        if self.life <= 0:
            return
        self.life -= step
        if self.life <= 0:
            self.clear()
            return
        t_in = (self.LIFE - self.life) / self.SLIDE
        self.tr.X = (1.0 - M.ease_out(t_in)) * 80.0
        self.box.Opacity = min(1.0, M.ease_out(t_in), self.life / self.FADE)

    def clear(self):
        self.life = 0.0
        self.box.Visibility = Visibility.Hidden
