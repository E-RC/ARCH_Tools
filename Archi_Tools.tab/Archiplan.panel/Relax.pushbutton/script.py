# -*- coding: utf-8 -*-
"""Relax: mini juego estilo Arkanoid con estetica vectorial neon y el logo ARCHIPLAN."""
from __future__ import division
import os
import json
import math
import random
import clr

clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")

from System.Diagnostics import Stopwatch
from System.Windows import (Window, WindowStyle, ResizeMode, Thickness,
                            WindowStartupLocation, Visibility, TextAlignment,
                            SizeToContent, FontWeights)
from System.Windows.Controls import Canvas, TextBlock, Border
from System.Windows.Shapes import Rectangle, Ellipse, Path as ShapePath
from System.Windows.Media import (Color, CompositionTarget, TranslateTransform,
                                  RotateTransform, RenderCapability, RadialGradientBrush,
                                  GradientStop)
from System.Windows.Media.Effects import DropShadowEffect
from System.Windows.Input import Key, Cursors

import relax_fx as fx
import relax_math as M
from relax_gags import Gags, POWERUP_GAGS, level_title
from relax_levels import COLS, ROWS, build_pattern

# ─────────────────────────────────────────────────────────────────
# Configuracion general
# ─────────────────────────────────────────────────────────────────
from archi_common.paths import user_data_path

_CFG_PATH = user_data_path("Relax", "config.json")

W, H = 960, 640
HUD_H = 48
FIELD_MARGIN = 28
BRICK_TOP = HUD_H + 26

CELL_W = (W - 2 * FIELD_MARGIN) / COLS
CELL_H = 19.0
BRICK_GAP = 4.0

PADDLE_W, PADDLE_W_BIG, PADDLE_H = 112.0, 168.0, 14.0
PADDLE_Y = H - 46.0
PADDLE_SPEED = 10.0
BALL_R = 7.0
BASE_SPEED = 5.6
POWERUP_CHANCE = 0.14
POWERUP_FALL = 2.6
EXPAND_FRAMES = 60 * 12   # ~12 segundos

TRAIL_LEN = 16      # frames de historia que dibuja la estela de la bola

TIME_WARN_S = 5 * 60    # el contador pasa a ambar (5 min)
TIME_ALERT_S = 10 * 60  # el contador pasa a rojo (10 min)

# Efectos (todos en frames de 60 fps)
GRID = 30               # paso de la grilla de fondo, en px
MAX_SPARKS = 500        # medido: 400 chispas a la vez = 46 FPS dibujando por software
COMBO_STEP = 5          # cada 5 ladrillos seguidos sin tocar la paleta: aviso de combo
INTRO_FADE = 10.0       # duracion del fundido de cada ladrillo al aparecer
# brillo de los ladrillos: halo vectorial (margen, grosor del trazo, alfa), sin efectos.
# Revit dibuja WPF por software: BlurEffect o BitmapCacheBrush ahi cuestan 20-300 ms por
# ladrillo roto (medido: 57 -> 17 FPS). No usar efectos de desenfoque sobre los ladrillos.
BRICK_HALO = (3.0, 7.0, 46)

STATE_READY, STATE_PLAYING, STATE_PAUSED, STATE_OVER, STATE_WIN = range(5)

# Paleta neon
def _c(hexstr):
    hexstr = hexstr.lstrip("#")
    return Color.FromRgb(int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16))


COL_BG      = _c("05060D")
COL_RING    = _c("00E5FF")   # anillo del logo
COL_LETTER  = _c("E8F1FF")   # letra A
COL_SWOOSH  = _c("FF2B55")   # swoosh rojo Archiplan
COL_PADDLE  = _c("00E5FF")
COL_BALL    = _c("FFFFFF")
COL_TEXT    = _c("9AA8CC")
COL_WARN    = _c("FFD740")

# color de la grilla y el marco: cambia con cada nivel
ACCENTS = [_c(h) for h in ("00E5FF", "FF2BD6", "69F0AE", "FFAB40",
                           "B388FF", "40C4FF", "FF5252")]

BRICK_STYLE = {
    "ring":   {"color": COL_RING,   "hp": 1, "score": 20},
    "letter": {"color": COL_LETTER, "hp": 1, "score": 30},
    "swoosh": {"color": COL_SWOOSH, "hp": 2, "score": 50},
}

POWERUPS = {
    "E": {"color": _c("00E5FF"), "label": "E", "sides": 4,  "name": u"PALETA GRANDE"},
    "M": {"color": _c("B388FF"), "label": "M", "sides": 6,  "name": u"MULTIBOLA"},
    "L": {"color": _c("69F0AE"), "label": "+", "sides": 20, "name": u"+1 VIDA"},
    "S": {"color": _c("FFD740"), "label": "S", "sides": 3,  "name": u"BOLA LENTA"},
}


def _load_cfg():
    try:
        if os.path.exists(_CFG_PATH):
            with open(_CFG_PATH, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_cfg(data):
    try:
        with open(_CFG_PATH, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────
# Juego
# ─────────────────────────────────────────────────────────────────
class RelaxGame(object):
    def __init__(self):
        self.cfg = _load_cfg()
        self.high = self.cfg.get("highscore", 0)
        # sin GPU (escritorio remoto, VDI) todo se dibuja por CPU: parte en efectos bajos
        no_gpu = (RenderCapability.Tier >> 16) < 2
        self.fx_low = bool(self.cfg.get("fx_low", no_gpu))
        self.score = 0
        self.lives = 3
        self.level = 1
        self.state = STATE_READY
        self.paddle_w = PADDLE_W
        self.expand_left = 0
        self.left_down = False
        self.right_down = False
        self.bricks = []
        self.balls = []
        self.powerups = []
        self.accent = ACCENTS[0]
        self._paddle_geom_w = None
        self._paddle_flash = 0.0
        self._intro_t = 0.0
        self._intro_on = False
        self._last_break = (W / 2.0, H / 2.0)
        self.combo = 0
        self.gags = Gags()

        self._build_brushes()
        self._build_window()
        self._apply_fx_mode()
        self._new_level(reset_all=True)
        self._show_overlay("RELAX", "Pulsa ESPACIO para lanzar", level_title(1))

        # loop sincronizado con el render de WPF + movimiento por delta-time,
        # mucho mas fluido que un DispatcherTimer de intervalo fijo
        self._closed = False
        self._watch = Stopwatch.StartNew()
        self._last_t = 0.0
        self._shown_sec = -1
        self._fps_frames = 0
        self._fps_ms = 0.0
        self._fps_t0 = 0.0
        CompositionTarget.Rendering += self._on_frame

    # ── UI ──────────────────────────────────────────────────────
    def _build_brushes(self):
        """Pinceles compartidos y congelados: uno por tipo de ladrillo y estado."""
        self._bb = {}
        for kind, st in BRICK_STYLE.items():
            c = st["color"]
            hard = st["hp"] > 1
            self._bb[kind] = {
                "fill": fx.brush(c, 70 if hard else 42),
                "stroke": fx.brush(c),
                "thick": 2.2 if hard else 1.4,
                "fill_hurt": fx.brush(c, 12),
                "stroke_hurt": fx.brush(c, 140),
                "halo": fx.brush(c, BRICK_HALO[2]),
            }
        self._ball_fill = fx.brush(COL_BALL)
        self._ball_stroke = fx.brush(COL_RING)
        self._trail_brush = fx.brush(COL_RING, 150)
        halo = RadialGradientBrush()
        halo.GradientStops.Add(GradientStop(Color.FromArgb(120, COL_RING.R, COL_RING.G, COL_RING.B), 0.0))
        halo.GradientStops.Add(GradientStop(Color.FromArgb(0, COL_RING.R, COL_RING.G, COL_RING.B), 1.0))
        halo.Freeze()
        self._ball_halo_brush = halo

    def _build_window(self):
        self.win = Window()
        self.win.Title = u"Relax — Archiplan"
        self.win.WindowStyle = getattr(WindowStyle, "None")  # sin barra de Windows
        self.win.ResizeMode = ResizeMode.NoResize
        self.win.SizeToContent = SizeToContent.WidthAndHeight
        self.win.WindowStartupLocation = WindowStartupLocation.CenterScreen
        self.win.Background = fx.brush(COL_BG)

        self.frame = Border()
        self.frame.BorderThickness = Thickness(1)
        self.root = Canvas()
        self.root.Width = W
        self.root.Height = H
        self.root.Background = fx.brush(COL_BG)  # fondo opaco: recibe el mouse
        self.root.ClipToBounds = True
        self.frame.Child = self.root
        self.win.Content = self.frame

        self.scene = Canvas()
        self.scene.Width = W
        self.scene.Height = H
        self.root.Children.Add(self.scene)

        # capa de juego: es la que se sacude
        self.game = Canvas()
        self.shake = fx.Shake(TranslateTransform())
        self.game.RenderTransform = self.shake.tr
        self.scene.Children.Add(self.game)
        self.layer_bg, self.layer_bricks, self.layer_obj, self.layer_fx = [
            Canvas() for _ in range(4)]
        self.layer_halo = Canvas()  # halos de los ladrillos; el modo bajo la oculta
        for layer in (self.layer_bg, self.layer_halo,
                      self.layer_bricks, self.layer_obj, self.layer_fx):
            self.game.Children.Add(layer)

        # fondo: grilla y marco del campo (su color cambia por nivel)
        self.grid_minor = ShapePath()
        self.grid_minor.StrokeThickness = 1.0
        self.grid_major = ShapePath()
        self.grid_major.StrokeThickness = 1.0
        self.field = Rectangle()
        self.field.Width = W - 2 * (FIELD_MARGIN - 8)
        self.field.Height = H - HUD_H - 16
        self.field.RadiusX = 6
        self.field.RadiusY = 6
        self.field.StrokeThickness = 1.5
        Canvas.SetLeft(self.field, FIELD_MARGIN - 8)
        Canvas.SetTop(self.field, HUD_H + 4)
        for el in (self.grid_minor, self.grid_major, self.field):
            self.layer_bg.Children.Add(el)

        # efectos
        self.sparks = fx.Sparks(self.layer_fx, MAX_SPARKS)
        self.sparks.bounds = (FIELD_MARGIN - 8, HUD_H + 4, W - FIELD_MARGIN + 8, H - 12)
        self.rings = fx.Rings(self.layer_fx)
        self.popups = fx.Popups(self.layer_fx, 22)

        # paleta: casco vectorial + copia blanca para el destello al golpear
        self.paddle_tr = TranslateTransform()
        self.paddle_halo = fx.halo_path(None, COL_PADDLE, 9.0, 60)
        self.paddle_halo.RenderTransform = self.paddle_tr
        self.layer_obj.Children.Add(self.paddle_halo)
        self.paddle = fx.outline_path(None, COL_PADDLE, 2.0, 55)
        self.paddle.RenderTransform = self.paddle_tr
        self.paddle_glow = ShapePath()
        self.paddle_glow.Fill = fx.brush(COL_BALL, 210)
        self.paddle_glow.Opacity = 0.0
        self.paddle_glow.RenderTransform = self.paddle_tr
        self.layer_obj.Children.Add(self.paddle)
        self.layer_obj.Children.Add(self.paddle_glow)
        self.paddle_x = W / 2.0 - PADDLE_W / 2.0
        self._place_paddle()

        self._build_hud()

        # eventos
        self.win.PreviewKeyDown += self._on_key_down
        self.win.PreviewKeyUp += self._on_key_up
        self.root.MouseMove += self._on_mouse_move
        self.root.MouseLeftButtonDown += self._on_mouse_down
        self.win.Closed += self._on_closed

    def _build_hud(self):
        self.hud_title = self._text("R E L A X", 22, COL_RING, bold=True)
        self.hud_title.Effect = self._glow(COL_RING, 16)
        self.hud_score = self._text("", 17, COL_LETTER, bold=True)
        self.hud_high = self._text("", 17, COL_TEXT)
        self.hud_level = self._text("", 17, COL_TEXT)
        # contador de tiempo jugado: recordatorio de volver al trabajo
        self.hud_time = self._text("00:00", 17, COL_TEXT, bold=True)
        self.hud_lives = self._text("", 17, COL_SWOOSH, bold=True)
        self.hud_lives.Effect = self._glow(COL_SWOOSH, 10, 0.7)
        self._time_warn_brush = fx.brush(COL_WARN)
        self._time_alert_brush = fx.brush(COL_SWOOSH)
        self.hud_close = self._text(u"✕", 18, COL_TEXT)
        self.hud_close.Cursor = Cursors.Hand
        self.hud_close.ToolTip = u"Cerrar (ESC)"
        self.hud_close.MouseLeftButtonDown += self._on_close_click
        self.hud_fps = self._text("", 12, COL_TEXT)
        self.hud_fps.Visibility = Visibility.Hidden
        layout = ((self.hud_title, FIELD_MARGIN, 11), (self.hud_score, 220, 14),
                  (self.hud_high, 405, 14), (self.hud_level, 565, 14),
                  (self.hud_time, 685, 14), (self.hud_lives, 775, 14),
                  (self.hud_close, W - 32, 12), (self.hud_fps, FIELD_MARGIN, H - 26))
        for tb, x, y in layout:
            Canvas.SetLeft(tb, x)
            Canvas.SetTop(tb, y)
            self.scene.Children.Add(tb)

        # overlay central
        self.overlay_big = self._text("", 54, COL_SWOOSH, bold=True)
        self.overlay_big.Effect = self._glow(COL_SWOOSH, 26)
        self.overlay_small = self._text("", 19, COL_LETTER)
        self.overlay_hint = self._text(u"P pausa   ·   F efectos   ·   ESC salir", 13, COL_TEXT)
        self.overlay_gag = self._text("", 16, COL_WARN)  # chiste sobre el titulo
        for tb, y in ((self.overlay_gag, H / 2 - 104), (self.overlay_big, H / 2 - 78),
                      (self.overlay_small, H / 2 + 4), (self.overlay_hint, H / 2 + 34)):
            tb.Width = W
            tb.TextAlignment = TextAlignment.Center
            Canvas.SetLeft(tb, 0)
            Canvas.SetTop(tb, y)
            self.scene.Children.Add(tb)

        # aviso falso estilo Revit al perder una bola (fuera de la capa que se sacude)
        self.toast = fx.Toast(self.scene, W - FIELD_MARGIN - 312, PADDLE_Y - 118,
                              COL_WARN, COL_LETTER, _c("1B1E2B"))

    def _glow(self, color, radius, opacity=0.9):
        """Brillo para textos fijos (pocos elementos: el efecto se recalcula solo si cambian)."""
        e = DropShadowEffect()
        e.Color = color
        e.BlurRadius = radius
        e.ShadowDepth = 0
        e.Opacity = opacity
        return e

    def _text(self, txt, size, color, bold=False):
        tb = TextBlock()
        tb.Text = txt
        tb.FontSize = size
        tb.FontFamily = fx.FONT
        tb.Foreground = fx.brush(color)
        if bold:
            tb.FontWeight = FontWeights.Bold
        return tb

    def _apply_accent(self):
        """Color del nivel: grilla, marco del campo, borde de la ventana y titulo."""
        acc = ACCENTS[(self.level - 1) % len(ACCENTS)]
        self.accent = acc
        x0, y0 = FIELD_MARGIN - 8, HUD_H + 4
        x1, y1 = x0 + self.field.Width, y0 + self.field.Height
        minor, major = [], []
        for i in range(int((x1 - x0) // GRID) + 1):
            x = x0 + i * GRID
            (major if i % 4 == 0 else minor).append((x, y0, x, y1))
        for j in range(int((y1 - y0) // GRID) + 1):
            y = y0 + j * GRID
            (major if j % 4 == 0 else minor).append((x0, y, x1, y))
        self.grid_minor.Data = fx.lines_geometry(minor)
        self.grid_major.Data = fx.lines_geometry(major)
        self.grid_minor.Stroke = fx.brush(acc, 20)
        self.grid_major.Stroke = fx.brush(acc, 48)
        self.field.Stroke = fx.brush(acc, 170)
        self.field.Fill = fx.brush(acc, 7)
        self.frame.BorderBrush = fx.brush(acc, 200)
        self.hud_title.Foreground = fx.brush(acc)

    def _apply_fx_mode(self):
        """Efectos bajos: sin halo de ladrillos ni sacudida y la mitad de chispas."""
        vis = Visibility.Collapsed if self.fx_low else Visibility.Visible
        self.layer_halo.Visibility = vis
        self.shake.enabled = not self.fx_low
        self.sparks.scale = 0.5 if self.fx_low else 1.0

    def _toggle_fx(self):
        self.fx_low = not self.fx_low
        self.cfg["fx_low"] = self.fx_low
        _save_cfg(self.cfg)
        self._apply_fx_mode()
        self.popups.spawn(W / 2.0, PADDLE_Y - 70,
                          u"EFECTOS BAJOS" if self.fx_low else u"EFECTOS ALTOS",
                          COL_LETTER, 16, life=70)

    # ── construccion de nivel ───────────────────────────────────
    def _new_level(self, reset_all=False):
        if reset_all:
            self.score = 0
            self.lives = 3
            self.level = 1
        self.layer_bricks.Children.Clear()
        self.layer_halo.Children.Clear()
        for p in self.powerups:
            self.layer_obj.Children.Remove(p["el"])
        self.bricks = []
        self.powerups = []
        self.combo = 0
        self._clear_balls()
        for layer in (self.sparks, self.popups, self.rings, self.toast):
            layer.clear()
        self._apply_accent()

        pattern = build_pattern(self.level)
        for (c, r), kind in pattern.items():
            bb = self._bb[kind]
            rect = Rectangle()
            rect.Width = CELL_W - BRICK_GAP
            rect.Height = CELL_H - BRICK_GAP
            rect.RadiusX = 2
            rect.RadiusY = 2
            rect.Fill = bb["fill"]
            rect.Stroke = bb["stroke"]
            rect.StrokeThickness = bb["thick"]
            rect.Opacity = 0.0   # aparece en cascada (_update_intro)
            x = FIELD_MARGIN + c * CELL_W + BRICK_GAP / 2
            y = BRICK_TOP + r * CELL_H + BRICK_GAP / 2
            Canvas.SetLeft(rect, x)
            Canvas.SetTop(rect, y)
            self.layer_bricks.Children.Add(rect)
            m, thick, _ = BRICK_HALO
            halo = Rectangle()
            halo.Width = rect.Width + 2 * m
            halo.Height = rect.Height + 2 * m
            halo.RadiusX = halo.RadiusY = m + 2
            halo.Stroke = bb["halo"]
            halo.StrokeThickness = thick
            halo.Opacity = 0.0
            Canvas.SetLeft(halo, x - m)
            Canvas.SetTop(halo, y - m)
            self.layer_halo.Children.Add(halo)
            self.bricks.append({
                "x": x, "y": y,
                "w": rect.Width, "h": rect.Height,
                "kind": kind, "hp": BRICK_STYLE[kind]["hp"],
                "score": BRICK_STYLE[kind]["score"], "rect": rect, "halo": halo,
                "delay": c * 0.9 + r * 1.6,
            })
        self._intro_t = 0.0
        self._intro_on = True

        self.paddle_w = PADDLE_W
        self.expand_left = 0
        self._place_paddle()
        self._spawn_ball(on_paddle=True)
        self._update_hud()

    def _ball_speed(self):
        return min(BASE_SPEED + (self.level - 1) * 0.6, 10.0)

    def _spawn_ball(self, on_paddle=False, x=None, y=None, angle=None, speed=None):
        # la estela va antes que la bola para quedar debajo de ella
        trail = ShapePath()
        trail.Fill = self._trail_brush
        self.layer_obj.Children.Add(trail)

        tr = TranslateTransform()
        halo = Ellipse()
        halo.Width = halo.Height = BALL_R * 5
        halo.Fill = self._ball_halo_brush
        halo.RenderTransform = tr
        Canvas.SetLeft(halo, -BALL_R * 2.5)
        Canvas.SetTop(halo, -BALL_R * 2.5)
        self.layer_obj.Children.Add(halo)

        el = Ellipse()
        el.Width = BALL_R * 2
        el.Height = BALL_R * 2
        el.Fill = self._ball_fill
        el.Stroke = self._ball_stroke
        el.StrokeThickness = 2.0
        # posicion via transform (solo render, sin layout) para mayor fluidez
        el.RenderTransform = tr
        Canvas.SetLeft(el, -BALL_R)
        Canvas.SetTop(el, -BALL_R)
        self.layer_obj.Children.Add(el)
        sp = speed if speed is not None else self._ball_speed()
        if angle is None:
            angle = math.radians(random.uniform(-35, 35) - 90)
        ball = {
            "x": x if x is not None else self.paddle_x + self.paddle_w / 2,
            "y": y if y is not None else PADDLE_Y - BALL_R - 1,
            "vx": sp * math.cos(angle),
            "vy": sp * math.sin(angle),
            "glued": on_paddle,
            "el": el,
            "tr": tr,
            "trail": trail,
            "halo": halo,
            "hist": [],
        }
        self.balls.append(ball)
        self._place_ball(ball)

    def _remove_ball_visuals(self, ball):
        self.layer_obj.Children.Remove(ball["el"])
        self.layer_obj.Children.Remove(ball["trail"])
        self.layer_obj.Children.Remove(ball["halo"])

    def _clear_balls(self):
        for b in self.balls:
            self._remove_ball_visuals(b)
        self.balls = []

    # ── colocacion visual ───────────────────────────────────────
    def _place_paddle(self):
        if self.paddle_w != self._paddle_geom_w:
            geom = fx.paddle_geometry(self.paddle_w, PADDLE_H)
            self.paddle.Data = geom
            self.paddle_glow.Data = geom
            self.paddle_halo.Data = geom
            self._paddle_geom_w = self.paddle_w
        self.paddle_tr.X = self.paddle_x
        self.paddle_tr.Y = PADDLE_Y

    def _place_ball(self, ball):
        ball["tr"].X = ball["x"]
        ball["tr"].Y = ball["y"]

    def _update_hud(self):
        self.hud_score.Text = "SCORE {0:06d}".format(self.score)
        self.hud_high.Text = "HI {0:06d}".format(self.high)
        self.hud_level.Text = "NIVEL {0}".format(self.level)
        self.hud_lives.Text = u"♥ " * self.lives

    def _show_overlay(self, big, small, gag=u""):
        self.overlay_gag.Text = gag
        self.overlay_big.Text = big
        self.overlay_small.Text = small
        for tb in (self.overlay_gag, self.overlay_big, self.overlay_small, self.overlay_hint):
            tb.Visibility = Visibility.Visible

    def _hide_overlay(self):
        for tb in (self.overlay_gag, self.overlay_big, self.overlay_small, self.overlay_hint):
            tb.Visibility = Visibility.Hidden

    # ── input ───────────────────────────────────────────────────
    def _on_mouse_move(self, sender, e):
        if self.state in (STATE_PLAYING, STATE_READY):
            mx = e.GetPosition(self.root).X
            self._move_paddle_to(mx - self.paddle_w / 2)

    def _on_mouse_down(self, sender, e):
        # la franja del HUD hace de barra de titulo: arrastrar mueve la ventana
        if e.GetPosition(self.root).Y < HUD_H:
            if self.state == STATE_PLAYING:
                self._toggle_pause()  # que no se pierda la bola mientras se mueve la ventana
            try:
                self.win.DragMove()
            except Exception:
                pass  # DragMove falla si el boton ya se solto; no importa

    def _on_close_click(self, sender, e):
        e.Handled = True
        self.win.Close()

    def _on_key_down(self, sender, e):
        if e.Key == Key.Left:
            self.left_down = True
        elif e.Key == Key.Right:
            self.right_down = True
        elif e.Key == Key.Space:
            self._on_space()
        elif e.Key == Key.P:
            self._toggle_pause()
        elif e.Key == Key.F and not e.IsRepeat:
            self._toggle_fx()
        elif e.Key == Key.F3:
            vis = self.hud_fps.Visibility == Visibility.Visible
            self.hud_fps.Visibility = Visibility.Hidden if vis else Visibility.Visible
        elif e.Key == Key.Escape:
            self.win.Close()

    def _on_key_up(self, sender, e):
        if e.Key == Key.Left:
            self.left_down = False
        elif e.Key == Key.Right:
            self.right_down = False

    def _on_space(self):
        if self.state == STATE_READY:
            self._finish_intro()
            self.state = STATE_PLAYING
            self._hide_overlay()
            for b in self.balls:
                b["glued"] = False
        elif self.state == STATE_OVER:
            self._new_level(reset_all=True)
            self.state = STATE_READY
            self._show_overlay("RELAX", "Pulsa ESPACIO para lanzar", level_title(1))
        elif self.state == STATE_WIN:
            self.level += 1
            self._new_level()
            self.state = STATE_READY
            self._show_overlay("NIVEL {0}".format(self.level),
                               "Pulsa ESPACIO para lanzar", level_title(self.level))

    def _toggle_pause(self):
        if self.state == STATE_PLAYING:
            self.state = STATE_PAUSED
            self._show_overlay("PAUSA", "Pulsa P para continuar", self.gags.pick("pause"))
        elif self.state == STATE_PAUSED:
            self.state = STATE_PLAYING
            self._hide_overlay()

    def _move_paddle_to(self, x):
        self.paddle_x = max(FIELD_MARGIN,
                            min(W - FIELD_MARGIN - self.paddle_w, x))
        self._place_paddle()
        if self.state == STATE_READY:
            for b in self.balls:
                if b["glued"]:
                    b["x"] = self.paddle_x + self.paddle_w / 2
                    self._place_ball(b)

    # ── loop principal ──────────────────────────────────────────
    def _on_frame(self, sender, e):
        """Un paso de juego por frame de render, escalado por delta-time."""
        if self._closed:
            return
        now = self._watch.Elapsed.TotalSeconds
        dt = now - self._last_t
        self._last_t = now
        if dt <= 0:
            return
        self._tick(now, dt)
        if self.hud_fps.Visibility == Visibility.Visible:
            self._fps_frames += 1
            self._fps_ms += (self._watch.Elapsed.TotalSeconds - now) * 1000.0
            if now - self._fps_t0 >= 0.5:
                self.hud_fps.Text = "{0:.0f} FPS   {1:.1f} ms Python".format(
                    self._fps_frames / (now - self._fps_t0),
                    self._fps_ms / self._fps_frames)
                self._fps_frames, self._fps_ms, self._fps_t0 = 0, 0.0, now

    def _tick(self, now, dt):
        """Avanza el juego dt segundos; now = segundos desde que se abrio la ventana."""
        self._update_clock(now)
        # step = 1.0 equivale a un frame clasico de 60 fps; se limita el dt
        # para no dar saltos enormes si Revit congela la ventana un instante
        step = min(dt, 0.05) * 60.0

        if self.state == STATE_PAUSED:
            self.popups.update(step)  # el aviso de efectos se ve aunque este en pausa
            return
        self._update_fx(step)
        if self.state not in (STATE_PLAYING, STATE_READY):
            return

        if self.left_down:
            self._move_paddle_to(self.paddle_x - PADDLE_SPEED * step)
        if self.right_down:
            self._move_paddle_to(self.paddle_x + PADDLE_SPEED * step)

        if self.state != STATE_PLAYING:
            return

        if self.expand_left > 0:
            self.expand_left -= step
            if self.expand_left <= 0:
                self.expand_left = 0
                cx = self.paddle_x + self.paddle_w / 2
                self.paddle_w = PADDLE_W
                self._move_paddle_to(cx - self.paddle_w / 2)

        self._move_balls(step)
        self._move_powerups(step)

        if not self.bricks:
            self.state = STATE_WIN
            self._save_high()
            self._win_fx()
            self._show_overlay("NIVEL COMPLETADO",
                               "Pulsa ESPACIO para el siguiente nivel", self.gags.pick("win"))

    def _update_clock(self, now):
        """Contador de tiempo jugado (se actualiza solo al cambiar de segundo)."""
        sec = int(now)
        if sec == self._shown_sec:
            return
        self._shown_sec = sec
        m, s = divmod(sec, 60)
        self.hud_time.Text = "{0:02d}:{1:02d}".format(m, s)
        if sec >= TIME_ALERT_S:
            self.hud_time.Foreground = self._time_alert_brush
        elif sec >= TIME_WARN_S:
            self.hud_time.Foreground = self._time_warn_brush

    def _move_balls(self, step):
        dead = []
        for ball in self.balls:
            if ball["glued"]:
                continue

            # sub-pasos de max 1 frame-equivalente para no atravesar ladrillos
            remaining = step
            while remaining > 0:
                s = min(remaining, 1.0)
                remaining -= s
                ball["x"] += ball["vx"] * s
                ball["y"] += ball["vy"] * s

                # paredes
                if ball["x"] - BALL_R <= FIELD_MARGIN - 6:
                    ball["x"] = FIELD_MARGIN - 6 + BALL_R
                    ball["vx"] = abs(ball["vx"])
                    self._wall_fx(ball)
                elif ball["x"] + BALL_R >= W - FIELD_MARGIN + 6:
                    ball["x"] = W - FIELD_MARGIN + 6 - BALL_R
                    ball["vx"] = -abs(ball["vx"])
                    self._wall_fx(ball)
                if ball["y"] - BALL_R <= HUD_H + 8:
                    ball["y"] = HUD_H + 8 + BALL_R
                    ball["vy"] = abs(ball["vy"])
                    self._wall_fx(ball)

                # paleta
                if (ball["vy"] > 0 and
                        PADDLE_Y - BALL_R <= ball["y"] <= PADDLE_Y + PADDLE_H and
                        self.paddle_x - BALL_R <= ball["x"] <= self.paddle_x + self.paddle_w + BALL_R):
                    rel = (ball["x"] - (self.paddle_x + self.paddle_w / 2)) / (self.paddle_w / 2)
                    rel = max(-1.0, min(1.0, rel))
                    sp = math.sqrt(ball["vx"] ** 2 + ball["vy"] ** 2)
                    ball["vx"] = sp * rel * 0.8
                    ball["vy"] = -math.sqrt(max(sp * sp - ball["vx"] ** 2, 1.0))
                    ball["y"] = PADDLE_Y - BALL_R
                    self._paddle_fx(ball)

                # ladrillos
                self._hit_bricks(ball)

                # fuera de pantalla
                if ball["y"] - BALL_R > H:
                    dead.append(ball)
                    break

            if ball not in dead:
                self._place_ball(ball)
                self._update_trail(ball)

        for ball in dead:
            self._remove_ball_visuals(ball)
            self.balls.remove(ball)
            self._ball_lost_fx(ball)

        if not self.balls:
            self._lose_life()

    def _update_trail(self, ball):
        """Estela: cinta que se afina hacia atras siguiendo los ultimos TRAIL_LEN frames."""
        hist = ball["hist"]
        hist.insert(0, (ball["x"], ball["y"]))
        del hist[TRAIL_LEN:]
        ball["trail"].Data = fx.polygon_geometry(M.ribbon(hist, BALL_R * 0.85))

    def _hit_bricks(self, ball):
        for brick in self.bricks:
            bx, by, bw, bh = brick["x"], brick["y"], brick["w"], brick["h"]
            if (ball["x"] + BALL_R < bx or ball["x"] - BALL_R > bx + bw or
                    ball["y"] + BALL_R < by or ball["y"] - BALL_R > by + bh):
                continue

            # profundidad de penetracion por eje
            overlap_x = min(ball["x"] + BALL_R - bx, bx + bw - (ball["x"] - BALL_R))
            overlap_y = min(ball["y"] + BALL_R - by, by + bh - (ball["y"] - BALL_R))
            if overlap_x < overlap_y:
                ball["vx"] = -ball["vx"]
            else:
                ball["vy"] = -ball["vy"]

            brick["hp"] -= 1
            if brick["hp"] <= 0:
                self._destroy_brick(brick)
            else:
                bb = self._bb[brick["kind"]]
                brick["rect"].Fill = bb["fill_hurt"]
                brick["rect"].Stroke = bb["stroke_hurt"]
                brick["rect"].StrokeThickness = 1.0
                brick["halo"].Opacity = 0.4
                self.score += 5
                self.sparks.emit(bx + bw / 2, by + bh / 2, BRICK_STYLE[brick["kind"]]["color"],
                                 7, speed=(1.0, 4.0), life=(10.0, 22.0))
            self._update_hud()
            break  # un ladrillo por frame por bola

    def _destroy_brick(self, brick):
        self.layer_bricks.Children.Remove(brick["rect"])
        self.layer_halo.Children.Remove(brick["halo"])
        self.bricks.remove(brick)
        gained = brick["score"] * self.level
        self.score += gained
        cx, cy = brick["x"] + brick["w"] / 2, brick["y"] + brick["h"] / 2
        if random.random() < POWERUP_CHANCE:
            self._spawn_powerup(cx, cy)
        self._last_break = (cx, cy)
        self.combo += 1
        self._break_fx(brick, gained)

    def _lose_life(self):
        self.combo = 0
        self.lives -= 1
        self._update_hud()
        self.shake.kick(9.0)
        if self.lives <= 0:
            self.state = STATE_OVER
            self._save_high()
            self.rings.spawn(W / 2.0, H / 2.0, COL_SWOOSH, 360, life=50, width=4)
            self.shake.kick(12.0)
            self._show_overlay("GAME OVER",
                               u"Puntaje: {0}  —  ESPACIO para reiniciar".format(self.score),
                               self.gags.pick("over"))
        else:
            self.state = STATE_READY
            self._spawn_ball(on_paddle=True)
            self._show_overlay("", "Pulsa ESPACIO para lanzar")

    # ── efectos (solo visuales: no cambian la fisica) ───────────
    def _update_fx(self, step):
        self.sparks.update(step)
        self.popups.update(step)
        self.rings.update(step)
        self.toast.update(step)
        self.shake.update(step)
        self._update_intro(step)
        if self._paddle_flash > 0:
            self._paddle_flash = max(0.0, self._paddle_flash - 0.08 * step)
            self.paddle_glow.Opacity = self._paddle_flash

    def _update_intro(self, step):
        """Los ladrillos del nivel aparecen en cascada, de izquierda a derecha y de arriba abajo."""
        if not self._intro_on:
            return
        self._intro_t += step
        done = True
        for b in self.bricks:
            o = (self._intro_t - b["delay"]) / INTRO_FADE
            if o < 1.0:
                done = False
            o = max(0.0, min(1.0, o))
            if o != b.get("op"):  # solo los que estan apareciendo: cada cambio redibuja
                b["op"] = b["rect"].Opacity = b["halo"].Opacity = o
        self._intro_on = not done

    def _finish_intro(self):
        if self._intro_on:
            for b in self.bricks:
                b["rect"].Opacity = b["halo"].Opacity = 1.0
            self._intro_on = False

    def _wall_fx(self, ball):
        self.sparks.emit(ball["x"], ball["y"], self.accent, 3,
                         speed=(0.8, 2.5), life=(8.0, 16.0))

    def _paddle_fx(self, ball):
        self.combo = 0  # el combo cuenta ladrillos seguidos sin volver a la paleta
        self._paddle_flash = 1.0
        self.sparks.emit(ball["x"], PADDLE_Y, COL_PADDLE, 6, speed=(1.5, 4.5),
                         life=(10.0, 24.0), angle=-math.pi / 2, spread=1.6)

    def _break_fx(self, brick, gained=None):
        color = BRICK_STYLE[brick["kind"]]["color"]
        cx, cy = brick["x"] + brick["w"] / 2, brick["y"] + brick["h"] / 2
        hard = BRICK_STYLE[brick["kind"]]["hp"] > 1
        boost = M.combo_boost(self.combo)
        self.sparks.emit(cx, cy, color, (30 if hard else 18) * boost,
                         speed=(2.0, 8.0 if hard else 6.5), life=(20.0, 44.0))
        self.sparks.emit(cx, cy, COL_BALL, 6 * boost, speed=(1.0, 4.5), life=(10.0, 24.0))
        if self.combo >= 3:
            self.rings.spawn(cx, cy, color, 26 + 3 * min(self.combo, 12), life=16, width=2)
        if self.combo and self.combo % COMBO_STEP == 0:
            self._combo_fx(cx, cy, color)
        if hard:
            self.rings.spawn(cx, cy, color, 34, life=18, width=2.5)
            self.shake.kick(2.5)
        if gained:
            self.popups.spawn(cx, cy, "+{0}".format(gained), color, 13, life=40)

    def _combo_fx(self, cx, cy, color):
        self.popups.spawn(cx, cy - 26, u"COMBO x{0}".format(self.combo), COL_WARN, 20, life=60)
        self.popups.spawn(cx, cy - 4, self.gags.pick("combo"), COL_LETTER, 14, life=70)
        self.rings.spawn(cx, cy, COL_WARN, 120, life=28, width=3)
        self.sparks.emit(cx, cy, COL_WARN, 40, speed=(3.0, 10.0), life=(25.0, 50.0))
        self.shake.kick(4.0)

    def _ball_lost_fx(self, ball):
        self.toast.show(u"⚠  Advertencia", self.gags.pick("lost"))
        x = max(FIELD_MARGIN, min(W - FIELD_MARGIN, ball["x"]))
        self.sparks.emit(x, H - 20, COL_SWOOSH, 26, speed=(2.0, 8.0),
                         angle=-math.pi / 2, spread=2.2)
        self.rings.spawn(x, PADDLE_Y + 10, COL_SWOOSH, 70, life=24)

    def _win_fx(self):
        x, y = self._last_break
        self.rings.spawn(x, y, COL_BALL, 460, life=55, width=4)
        self.sparks.emit(x, y, self.accent, 50, speed=(2.0, 9.0), life=(25.0, 55.0))
        self.sparks.emit(x, y, COL_BALL, 20, speed=(1.0, 6.0), life=(20.0, 45.0))
        self.shake.kick(6.0)

    # ── power-ups ───────────────────────────────────────────────
    def _spawn_powerup(self, x, y):
        kind = random.choice(list(POWERUPS.keys()))
        st = POWERUPS[kind]
        holder = Canvas()
        tr = TranslateTransform()
        holder.RenderTransform = tr
        shape = fx.outline_path(
            fx.polygon_geometry(M.regular_polygon(st["sides"], 11.5, -math.pi / 2)),
            st["color"], 2.0, 60)
        rot = RotateTransform()
        shape.RenderTransform = rot
        halo = fx.halo_path(shape.Data, st["color"], 8.0, 55)
        halo.RenderTransform = rot
        label = self._text(st["label"], 12, COL_LETTER, bold=True)
        label.Width = 24
        label.TextAlignment = TextAlignment.Center
        Canvas.SetLeft(label, -12)
        Canvas.SetTop(label, -8)
        holder.Children.Add(halo)
        holder.Children.Add(shape)
        holder.Children.Add(label)
        self.layer_obj.Children.Add(holder)
        p = {"x": x, "y": y, "kind": kind, "el": holder, "tr": tr, "rot": rot}
        self._place_powerup(p)
        self.powerups.append(p)

    def _place_powerup(self, p):
        # p["y"] es el borde superior que usa la colision; la forma se dibuja centrada abajo
        p["tr"].X = p["x"]
        p["tr"].Y = p["y"] + 9

    def _move_powerups(self, step):
        caught, gone = [], []
        for p in self.powerups:
            p["y"] += POWERUP_FALL * step
            p["rot"].Angle += 3.0 * step
            self._place_powerup(p)
            if (PADDLE_Y - 12 <= p["y"] <= PADDLE_Y + PADDLE_H and
                    self.paddle_x - 14 <= p["x"] <= self.paddle_x + self.paddle_w + 14):
                caught.append(p)
            elif p["y"] > H:
                gone.append(p)
        for p in caught + gone:
            self.layer_obj.Children.Remove(p["el"])
            self.powerups.remove(p)
        for p in caught:
            st = POWERUPS[p["kind"]]
            self.rings.spawn(p["x"], PADDLE_Y, st["color"], 80, life=26)
            self.sparks.emit(p["x"], PADDLE_Y, st["color"], 16, speed=(1.5, 5.0))
            self.popups.spawn(p["x"], PADDLE_Y - 34, st["name"], st["color"], 16, life=60)
            self.popups.spawn(p["x"], PADDLE_Y - 14, POWERUP_GAGS[p["kind"]], COL_LETTER, 12,
                              life=70)
            self._apply_powerup(p["kind"])

    def _apply_powerup(self, kind):
        if kind == "E":
            cx = self.paddle_x + self.paddle_w / 2
            self.paddle_w = PADDLE_W_BIG
            self.expand_left = EXPAND_FRAMES
            self._move_paddle_to(cx - self.paddle_w / 2)
        elif kind == "L":
            self.lives = min(self.lives + 1, 6)
        elif kind == "S":
            for b in self.balls:
                sp = math.sqrt(b["vx"] ** 2 + b["vy"] ** 2)
                if sp > 3.5:
                    f = max(0.72, 3.5 / sp)
                    b["vx"] *= f
                    b["vy"] *= f
        elif kind == "M" and self.balls:
            src = self.balls[0]
            sp = math.sqrt(src["vx"] ** 2 + src["vy"] ** 2)
            base = math.atan2(src["vy"], src["vx"])
            for da in (-0.45, 0.45):
                # misma velocidad que la bola original (respeta la bola lenta)
                self._spawn_ball(x=src["x"], y=src["y"], angle=base + da, speed=sp)
        self.score += 25
        self._update_hud()

    # ── cierre / persistencia ───────────────────────────────────
    def _save_high(self):
        if self.score > self.high:
            self.high = self.score
            self.cfg["highscore"] = self.high
            _save_cfg(self.cfg)
        self._update_hud()

    def _on_closed(self, sender, e):
        self._closed = True
        CompositionTarget.Rendering -= self._on_frame
        self._save_high()

    def run(self):
        self.win.ShowDialog()


if __name__ == "__main__":
    RelaxGame().run()
