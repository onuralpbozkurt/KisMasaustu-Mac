import json
import math
import os
import plistlib
import random
import sys
import time
import traceback
from dataclasses import dataclass, field

try:
    import AppKit
    import Quartz
except ImportError as exc:
    raise SystemExit(
        "macOS kütüphaneleri eksik. Terminalde şu komutu çalıştırın:\n"
        "pip install PyQt6 pyobjc-framework-Quartz pyobjc-framework-Cocoa"
    ) from exc

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QRegion,
)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "KisMasaustu"
BUNDLE_ID = "com.kismasaustu.app"
OVERLAY_TITLE = "KisMasaustu_Overlay_Mac"
IPC_SERVER_NAME = "KisMasaustu_macOS_IPC_v3"
SETTINGS_DIR = os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "settings.json")
ERROR_LOG_PATH = os.path.join(SETTINGS_DIR, "error.log")

THEME_PRESETS: dict[str, dict[str, str | bool]] = {
    "Klasik Kış": {
        "flake_color": "#FFFFFF",
        "pile_color": "#EEF7FF",
        "tree_color": "#267C48",
        "light_color": "#FFD859",
        "cat_color": "#444248",
        "bed_color": "#C32A2A",
        "sparkle_color": "#FFE682",
        "multicolor_lights": True,
    },
    "Kuzey Işıkları": {
        "flake_color": "#D8F6FF",
        "pile_color": "#BCEEFF",
        "tree_color": "#136F63",
        "light_color": "#48F5B6",
        "cat_color": "#272932",
        "bed_color": "#4F359B",
        "sparkle_color": "#64FFDA",
        "multicolor_lights": False,
    },
    "Sıcak Şömine": {
        "flake_color": "#FFF6E5",
        "pile_color": "#FCECD8",
        "tree_color": "#2C5E3B",
        "light_color": "#FFB347",
        "cat_color": "#D17B32",
        "bed_color": "#8C1D24",
        "sparkle_color": "#FFCC66",
        "multicolor_lights": False,
    },
    "Neon Gece": {
        "flake_color": "#80F2FF",
        "pile_color": "#A3E4FF",
        "tree_color": "#1E3A5F",
        "light_color": "#FF47C2",
        "cat_color": "#EAECEF",
        "bed_color": "#9B1D8C",
        "sparkle_color": "#FF5CE1",
        "multicolor_lights": True,
    },
    "Sakura Kışı": {
        "flake_color": "#FFD6E8",
        "pile_color": "#FFE8F2",
        "tree_color": "#3A5A5E",
        "light_color": "#FF85B3",
        "cat_color": "#EFE5DC",
        "bed_color": "#D94E7A",
        "sparkle_color": "#FFB7D5",
        "multicolor_lights": False,
    },
}

DEFAULT_SETTINGS: dict = {
    "initialized": False,
    "auto_mode": True,
    "auto_start": True,
    "snow_intensity": 220,
    "snow_speed": 100,
    "flake_scale": 100,
    "wind_strength": 80,
    "max_pile_height": 18,
    "show_decor": True,
    "show_santa": True,
    "window_snow_enabled": True,
    "mouse_trail_enabled": True,
    "snowball_enabled": True,
    "snowplow_enabled": True,
    "theme_name": "Klasik Kış",
    "flake_color": "#FFFFFF",
    "pile_color": "#EEF7FF",
    "tree_color": "#267C48",
    "light_color": "#FFD859",
    "cat_color": "#444248",
    "bed_color": "#C32A2A",
    "sparkle_color": "#FFE682",
    "multicolor_lights": True,
}


def load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    try:
        if os.path.exists(SETTINGS_PATH):
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                data.update(saved)
    except Exception:
        pass
    return data


def save_settings(data: dict) -> None:
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ============================================================================
# macOS Başlangıç (LaunchAgent) Yönetimi
# ============================================================================


class AutoStartManager:
    PLIST_PATH = os.path.expanduser(f"~/Library/LaunchAgents/{BUNDLE_ID}.plist")

    @staticmethod
    def _program_args() -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable]
        return [sys.executable, os.path.abspath(__file__)]

    @classmethod
    def is_enabled(cls) -> bool:
        return os.path.exists(cls.PLIST_PATH)

    @classmethod
    def set_enabled(cls, enable: bool) -> bool:
        try:
            if enable:
                os.makedirs(os.path.dirname(cls.PLIST_PATH), exist_ok=True)
                plist_data = {
                    "Label": BUNDLE_ID,
                    "ProgramArguments": cls._program_args(),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                }
                with open(cls.PLIST_PATH, "wb") as f:
                    plistlib.dump(plist_data, f)
            else:
                if os.path.exists(cls.PLIST_PATH):
                    os.remove(cls.PLIST_PATH)
            return True
        except OSError:
            return False


# ============================================================================
# macOS Quartz / CoreGraphics Yardımcıları
# ============================================================================

IGNORED_OWNERS = {
    "Window Server",
    "Dock",
    "Control Center",
    "Notification Center",
    "SystemUIServer",
    "Spotlight",
    "Wallpaper",
}

MAC_KEYCODES = {"A": 0, "S": 1, "B": 11, "C": 8, "P": 35}


class MacHelper:
    @staticmethod
    def is_lbutton_down() -> bool:
        try:
            return bool(AppKit.NSEvent.pressedMouseButtons() & 1)
        except Exception:
            return False

    @staticmethod
    def is_ctrl_opt_key(ch: str) -> bool:
        try:
            flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateCombinedSessionState)
            need = Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskAlternate
            if (flags & need) != need:
                return False
            kc = MAC_KEYCODES[ch]
            return bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateCombinedSessionState, kc))
        except Exception:
            return False

    @staticmethod
    def get_idle_seconds() -> float:
        try:
            return float(
                Quartz.CGEventSourceSecondsSinceLastEventType(
                    Quartz.kCGEventSourceStateCombinedSessionState,
                    Quartz.kCGAnyInputEventType,
                )
            )
        except Exception:
            return 0.0

    @staticmethod
    def get_cursor_pos(ox: float, oy: float) -> tuple[float, float]:
        try:
            ev = Quartz.CGEventCreate(None)
            loc = Quartz.CGEventGetLocation(ev)
            return (float(loc.x) - ox, float(loc.y) - oy)
        except Exception:
            return (-1000.0, -1000.0)

    @staticmethod
    def get_visible_windows(own_pid: int, ox: float, oy: float):
        results: list[tuple[int, float, float, float, float]] = []
        try:
            opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
            win_list = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
        except Exception:
            return results

        for w in win_list:
            if w.get("kCGWindowLayer", 0) != 0:
                continue
            if w.get("kCGWindowOwnerPID") == own_pid:
                continue
            if float(w.get("kCGWindowAlpha", 1.0)) <= 0.05:
                continue
            if w.get("kCGWindowOwnerName", "") in IGNORED_OWNERS:
                continue
            b = w.get("kCGWindowBounds")
            if not b:
                continue
            left = float(b["X"]) - ox
            top = float(b["Y"]) - oy
            width = float(b["Width"])
            height = float(b["Height"])
            if width < 120 or height < 70:
                continue
            wid = int(w.get("kCGWindowNumber", 0))
            results.append((wid, left, top, left + width, top + height))
        return results


# ============================================================================
# Veri Modelleri
# ============================================================================


@dataclass
class Snowflake:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    alpha: int
    layer: int
    phase: float
    crystal: bool = False
    transient: bool = False
    life: float = 1.0
    gravity: float = 0.06


@dataclass
class Sparkle:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    color: QColor
    life: float = 1.0
    decay: float = 0.025


@dataclass
class GiftBox:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    box_color: QColor
    ribbon_color: QColor
    angle: float = 0.0
    landed: bool = False
    life: float = 14.0
    sway_phase: float = 0.0


@dataclass
class Snowball:
    bid: int
    x: float
    y: float
    radius: float
    vx: float = 0.0
    vy: float = 0.0
    angle: float = 0.0
    mode: str = "ROLLING"
    anchor_wid: int | None = None
    rel_x: float = 0.0
    stacked_on_id: int | None = None
    missing_ticks: int = 0


@dataclass
class Snowman:
    x: float
    base_y: float
    r_bot: float
    r_mid: float
    r_top: float
    hat_type: str
    hat_color: QColor
    scarf_color: QColor
    scarf_accent: QColor
    nose_type: str
    accessory: str
    button_color: QColor
    has_broom: bool
    anchor_wid: int | None = None
    rel_x: float = 0.0
    spawn_anim: float = 0.0
    wobble_angle: float = 0.0
    wobble_vel: float = 0.0
    vy: float = 0.0
    missing_ticks: int = 0


@dataclass
class WindowSnowState:
    wid: int
    left: float
    top: float
    right: float
    bottom: float
    bin_w: int = 5
    bins: list[float] = field(default_factory=list)

    def ensure_bins(self) -> None:
        count = max(1, int((self.right - self.left) // self.bin_w))
        if len(self.bins) != count:
            old = self.bins
            new_bins = [0.0] * count
            for i in range(min(len(old), count)):
                new_bins[i] = old[i]
            self.bins = new_bins

    def deposit(self, x: float, amount: float, max_h: float = 18.0) -> None:
        self.ensure_bins()
        idx = int((x - self.left) // self.bin_w)
        if 0 <= idx < len(self.bins):
            self.bins[idx] = min(max_h, self.bins[idx] + amount)
            if idx > 0:
                self.bins[idx - 1] = min(max_h, self.bins[idx - 1] + amount * 0.45)
            if idx + 1 < len(self.bins):
                self.bins[idx + 1] = min(max_h, self.bins[idx + 1] + amount * 0.45)

    def sample_height(self, x: float) -> float:
        if not self.bins:
            return 0.0
        idx = int((x - self.left) // self.bin_w)
        if idx < 0 or idx >= len(self.bins):
            return 0.0
        return max(self.bins[max(0, idx - 1) : min(len(self.bins), idx + 2)])

    def scoop(self, x: float, amount: float) -> float:
        if not self.bins:
            return 0.0
        idx = int((x - self.left) // self.bin_w)
        taken = 0.0
        for k in range(max(0, idx - 2), min(len(self.bins), idx + 3)):
            w = 1.0 if k == idx else (0.6 if abs(k - idx) == 1 else 0.3)
            take = min(self.bins[k], amount * w)
            self.bins[k] -= take
            taken += take
        return taken

    def smooth(self) -> None:
        n = len(self.bins)
        if n < 3:
            return
        for i in range(1, n - 1):
            avg = (self.bins[i - 1] + self.bins[i] * 2.0 + self.bins[i + 1]) * 0.25
            self.bins[i] += (avg - self.bins[i]) * 0.15


# ============================================================================
# Kar Küreme Aracı
# ============================================================================


class Snowplow:
    def __init__(self, screen_w: float, ground_y: float):
        self.screen_w = screen_w
        self.ground_y = ground_y
        self.active = False
        self.x = -120.0
        self.direction = 1
        self.speed = 56.0
        self.wheel_angle = 0.0
        self.anim_t = 0.0
        self.cooldown = 0.0
        self.blade_snow = 0.0

    def start(self, direction: int | None = None) -> None:
        if self.active:
            return
        self.active = True
        self.direction = direction if direction in (-1, 1) else random.choice([1, -1])
        self.x = -110.0 if self.direction == 1 else self.screen_w + 110.0
        self.blade_snow = 0.0

    def update(self, dt: float, ground_bins: list[float], bin_w: int):
        spray: list[tuple[float, float, float, float]] = []
        self.anim_t += dt
        if not self.active:
            self.cooldown = max(0.0, self.cooldown - dt)
            return spray

        dx = self.direction * self.speed * dt
        self.x += dx
        self.wheel_angle += dx / 9.5

        blade_x = self.x + self.direction * 44.0
        idx = int(blade_x // bin_w)
        swept = 0.0
        for k in range(max(0, idx - 2), min(len(ground_bins), idx + 3)):
            if ground_bins[k] > 0.8:
                shave = min(ground_bins[k] - 0.7, 20.0 * dt)
                ground_bins[k] = max(0.7, ground_bins[k] - shave)
                swept += shave

        self.blade_snow = min(13.0, self.blade_snow * 0.96 + swept * 1.4)
        if swept > 0.14:
            for _ in range(1 if swept < 0.7 else 2):
                spray.append(
                    (
                        blade_x + self.direction * random.uniform(1.0, 5.5),
                        self.ground_y - random.uniform(3.0, 11.0),
                        self.direction * random.uniform(1.3, 3.2),
                        -random.uniform(1.2, 2.8),
                    )
                )

        if (self.direction == 1 and self.x > self.screen_w + 130) or (self.direction == -1 and self.x < -130):
            self.active = False
            self.cooldown = 40.0
        return spray

    def draw(self, painter: QPainter, snow_color: QColor) -> None:
        if not self.active:
            return
        painter.save()
        painter.translate(self.x, self.ground_y)
        painter.scale(self.direction, 1.0)

        hl = QLinearGradient(29, -18, 92, -6)
        hl.setColorAt(0.0, QColor(255, 245, 190, 95))
        hl.setColorAt(1.0, QColor(255, 245, 190, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hl)
        painter.drawPolygon(QPolygonF([QPointF(29, -20), QPointF(92, -26), QPointF(92, 0), QPointF(29, -11)]))

        painter.setBrush(QColor(0, 0, 0, 75))
        painter.drawEllipse(QPointF(0, -1), 42, 6)

        puff = (self.anim_t * 2.1) % 1.0
        painter.setBrush(QColor(220, 228, 238, int(110 * (1.0 - puff))))
        painter.drawEllipse(QPointF(-38 - puff * 14, -13 - puff * 12), 3.0 + puff * 4.5, 2.5 + puff * 3.5)

        bg = QLinearGradient(0, -34, 0, -10)
        bg.setColorAt(0.0, QColor(248, 178, 36))
        bg.setColorAt(1.0, QColor(214, 126, 18))
        painter.setBrush(bg)
        painter.setPen(QPen(QColor(125, 72, 12), 1.2))
        painter.drawRoundedRect(QRectF(-36, -28, 38, 18), 3, 3)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(48, 48, 56))
        for sx in (-30, -20, -10):
            painter.drawPolygon(QPolygonF([QPointF(sx, -27), QPointF(sx + 5, -27), QPointF(sx + 2, -22), QPointF(sx - 3, -22)]))

        sc = QColor(snow_color)
        sc.setAlpha(220)
        painter.setBrush(sc)
        painter.drawEllipse(QPointF(-18, -28), 14, 4.5)

        painter.setBrush(bg)
        painter.setPen(QPen(QColor(125, 72, 12), 1.2))
        cab = QPainterPath()
        cab.moveTo(2, -10)
        cab.lineTo(2, -37)
        cab.lineTo(18, -37)
        cab.lineTo(28, -24)
        cab.lineTo(31, -22)
        cab.lineTo(31, -10)
        cab.closeSubpath()
        painter.drawPath(cab)

        wg = QLinearGradient(6, -34, 24, -22)
        wg.setColorAt(0.0, QColor(140, 205, 245))
        wg.setColorAt(1.0, QColor(65, 118, 165))
        painter.setBrush(wg)
        painter.setPen(QPen(QColor(45, 60, 80), 1.0))
        painter.drawPolygon(QPolygonF([QPointF(6, -34), QPointF(16, -34), QPointF(24, -23), QPointF(6, -23)]))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 242, 165))
        painter.drawRoundedRect(QRectF(28, -19, 4, 6), 1.5, 1.5)

        pulse = 0.5 + 0.5 * math.sin(self.anim_t * 11.0)
        rg = QRadialGradient(QPointF(11, -41), 13.0)
        rg.setColorAt(0.0, QColor(255, 165, 20, int(195 * pulse)))
        rg.setColorAt(1.0, QColor(255, 140, 0, 0))
        painter.setBrush(rg)
        painter.drawEllipse(QPointF(11, -41), 13, 13)
        painter.setBrush(QColor(255, 145, 15))
        painter.drawRoundedRect(QRectF(8, -43, 6, 6), 2, 2)

        painter.setPen(QPen(QColor(70, 76, 88), 3.0))
        painter.drawLine(QPointF(29, -11), QPointF(38, -8))
        blade = QPainterPath()
        blade.moveTo(35, -24)
        blade.quadTo(44, -12, 47, -1)
        blade.lineTo(41, -1)
        blade.quadTo(38, -11, 32, -22)
        blade.closeSubpath()
        painter.setPen(QPen(QColor(95, 58, 12), 1.2))
        painter.setBrush(bg)
        painter.drawPath(blade)

        if self.blade_snow > 0.6:
            rb = min(9.0, 2.5 + self.blade_snow * 0.45)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sc)
            painter.drawEllipse(QPointF(47, -rb * 0.65), rb, rb * 0.72)

        for wx in (-22.0, 16.0):
            painter.save()
            painter.translate(wx, -9.0)
            painter.rotate(math.degrees(self.wheel_angle))
            painter.setPen(QPen(QColor(26, 28, 34), 2.0))
            painter.setBrush(QColor(42, 46, 54))
            painter.drawEllipse(QPointF(0, 0), 8.5, 8.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(185, 195, 210))
            painter.drawEllipse(QPointF(0, 0), 4.0, 4.0)
            painter.setPen(QPen(QColor(70, 75, 88), 1.4))
            painter.drawLine(QPointF(-3.8, 0), QPointF(3.8, 0))
            painter.drawLine(QPointF(0, -3.8), QPointF(0, 3.8))
            painter.restore()

        painter.restore()


# ============================================================================
# Masaüstü Kedisi
# ============================================================================


class DesktopCat:
    def __init__(self, bed_x: float, tree_x: float, ground_y: float, screen_w: float):
        self.bed_x = bed_x
        self.tree_x = tree_x
        self.ground_y = ground_y
        self.screen_w = screen_w
        self.x = bed_x
        self.facing = 1
        self.state = "SLEEPING"
        self.state_timer = random.uniform(6.0, 11.0)
        self.anim_t = 0.0
        self.paw_bat = 0.0
        self.hop_y = 0.0
        self.hop_vy = 0.0
        self.dodge_target_x = bed_x
        self.startle_t = 0.0
        self.pause_t = 0.0

    def react_to_click(self, click_x: float) -> None:
        dodge_dir = 1 if self.x >= click_x else -1
        dist = random.uniform(44.0, 70.0)
        target = self.x + dodge_dir * dist
        if target < 55.0 or target > self.screen_w - 55.0:
            dodge_dir = -dodge_dir
            target = max(55.0, min(self.screen_w - 55.0, self.x + dodge_dir * dist))
        self.dodge_target_x = target
        self.facing = dodge_dir
        self.state = "DODGE"
        self.hop_vy = -115.0
        self.startle_t = 0.8
        self.pause_t = 1.5

    def update(self, dt: float) -> tuple[bool, float, float]:
        self.anim_t += dt
        self.state_timer -= dt
        if self.startle_t > 0:
            self.startle_t = max(0.0, self.startle_t - dt)
        if self.hop_y < 0.0 or self.hop_vy < 0.0:
            self.hop_vy += 560.0 * dt
            self.hop_y += self.hop_vy * dt
            if self.hop_y >= 0.0:
                self.hop_y = 0.0
                self.hop_vy = 0.0

        sparkle_event = (False, 0.0, 0.0)
        if self.state == "DODGE":
            dx = self.dodge_target_x - self.x
            if abs(dx) > 2.5:
                self.x += math.copysign(min(abs(dx), 96.0 * dt), dx)
            else:
                self.pause_t -= dt
                if self.pause_t <= 0:
                    self.state = "WALK_TO_BED"
                    self.facing = -1 if self.bed_x < self.x else 1
                    self.state_timer = 10.0
        elif self.state == "SLEEPING":
            self.x = self.bed_x
            if self.state_timer <= 0:
                self.state = "WALK_TO_TREE"
                self.facing = 1
                self.state_timer = 10.0
        elif self.state == "WALK_TO_TREE":
            target = self.tree_x - 86.0
            if self.x < target:
                self.x = min(target, self.x + 42.0 * dt)
            else:
                self.state = "PLAY_TREE"
                self.state_timer = random.uniform(4.5, 7.5)
        elif self.state == "PLAY_TREE":
            prev_s = math.sin((self.anim_t - dt) * 4.5)
            curr_s = math.sin(self.anim_t * 4.5)
            self.paw_bat = max(0.0, curr_s)
            if prev_s <= 0.92 < curr_s:
                sparkle_event = (True, self.x + 28.0, self.ground_y - 34.0)
            if self.state_timer <= 0:
                self.state = "WALK_TO_BED"
                self.facing = -1
                self.state_timer = 10.0
        elif self.state == "WALK_TO_BED":
            dx = self.bed_x - self.x
            if abs(dx) > 2.5:
                self.x += math.copysign(min(abs(dx), 46.0 * dt), dx)
            else:
                self.x = self.bed_x
                self.state = "SLEEPING"
                self.facing = 1
                self.state_timer = random.uniform(8.0, 15.0)
        return sparkle_event

    def draw(self, painter: QPainter, cat_color: QColor, bed_color: QColor) -> None:
        bx, by = self.bed_x, self.ground_y
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 70))
        painter.drawEllipse(QPointF(bx, by - 2), 34, 8)
        bg = QLinearGradient(bx - 30, by - 14, bx + 30, by)
        bg.setColorAt(0.0, bed_color)
        bg.setColorAt(1.0, bed_color.darker(145))
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(bx - 30, by - 13, 60, 13), 7, 7)
        painter.setBrush(bed_color.lighter(118))
        painter.drawEllipse(QPointF(bx, by - 11), 28, 7)
        painter.setPen(QPen(QColor(240, 196, 85, 210), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(bx, by - 11), 27, 6.5)
        painter.restore()

        painter.save()
        cx, cy = self.x, self.ground_y + self.hop_y
        body_color = QColor(cat_color)
        stripe_color = body_color.darker(145)
        inner_ear = QColor(218, 135, 145)

        if self.state == "SLEEPING":
            breath = math.sin(self.anim_t * 2.2) * 1.4
            cy -= 10
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body_color)
            painter.drawEllipse(QPointF(cx - 2, cy - 8 - breath * 0.4), 20, 12 + breath * 0.5)
            tw = math.sin(self.anim_t * 1.6) * 2.5
            tp = QPainterPath()
            tp.moveTo(cx - 18, cy - 4)
            tp.cubicTo(cx - 26, cy + 4, cx - 8, cy + 6 + tw * 0.3, cx + 6, cy + 1)
            painter.setPen(QPen(stripe_color, 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tp)

            hx, hy = cx + 12, cy - 11 - breath * 0.3
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body_color)
            painter.drawEllipse(QPointF(hx, hy), 10.5, 9.5)
            painter.drawPolygon(QPolygonF([QPointF(hx - 8, hy - 5), QPointF(hx - 10, hy - 15), QPointF(hx - 1, hy - 9)]))
            painter.drawPolygon(QPolygonF([QPointF(hx + 2, hy - 9), QPointF(hx + 9, hy - 15), QPointF(hx + 9, hy - 5)]))
            painter.setBrush(inner_ear)
            painter.drawPolygon(QPolygonF([QPointF(hx - 7, hy - 7), QPointF(hx - 8.5, hy - 12.5), QPointF(hx - 3, hy - 9)]))
            painter.drawPolygon(QPolygonF([QPointF(hx + 3.5, hy - 9), QPointF(hx + 7.8, hy - 12.5), QPointF(hx + 7.5, hy - 7)]))

            eye_col = QColor(235, 225, 210) if body_color.lightness() < 150 else QColor(50, 45, 55)
            painter.setPen(QPen(eye_col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(hx - 6, hy - 2, 5, 4), 200 * 16, 140 * 16)
            painter.drawArc(QRectF(hx + 2, hy - 2, 5, 4), 200 * 16, 140 * 16)

            zp = (self.anim_t * 0.6) % 1.0
            za = int(210 * math.sin(zp * math.pi))
            painter.setPen(QColor(235, 245, 255, za))
            painter.setFont(QFont("SF Pro Text", 9, QFont.Weight.Bold))
            painter.drawText(QPointF(hx + 12 + zp * 8, hy - 14 - zp * 18), "z")
            painter.setFont(QFont("SF Pro Text", 7, QFont.Weight.Bold))
            painter.drawText(QPointF(hx + 6 + zp * 5, hy - 6 - zp * 12), "z")
        else:
            painter.translate(cx, cy)
            painter.scale(self.facing, 1.0)
            walking = self.state in ("WALK_TO_TREE", "WALK_TO_BED") or (
                self.state == "DODGE" and abs(self.dodge_target_x - self.x) > 3.0
            )
            freq = 14.0 if self.state == "DODGE" else 10.0
            step = math.sin(self.anim_t * freq) * 5.0 if walking else 0.0
            bob = abs(math.sin(self.anim_t * freq)) * 2.0 if walking else 0.0

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 55))
            painter.drawEllipse(QPointF(0, -1 - self.hop_y), 19, 4.5)

            tail_sway = math.sin(self.anim_t * 5.5) * 6.0
            tail_w = 5.2 if self.startle_t > 0 else 4.2
            tail = QPainterPath()
            tail.moveTo(-14, -18 - bob)
            tail.cubicTo(-26, -24 - bob, -26 + tail_sway, -40, -16 + tail_sway, -42)
            painter.setPen(QPen(stripe_color, tail_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tail)

            painter.setPen(QPen(body_color, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-10, -12 - bob), QPointF(-10 - step, -2))
            painter.drawLine(QPointF(-4, -12 - bob), QPointF(-4 + step, -2))
            painter.drawLine(QPointF(7, -12 - bob), QPointF(7 + step, -2))
            if self.state == "PLAY_TREE":
                painter.drawLine(QPointF(11, -15), QPointF(21, -18 - self.paw_bat * 16.0))
            else:
                painter.drawLine(QPointF(11, -12 - bob), QPointF(11 - step, -2))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body_color)
            painter.drawEllipse(QPointF(0, -18 - bob), 16, 9.5)
            painter.setPen(QPen(stripe_color, 2.0))
            painter.drawLine(QPointF(-6, -26 - bob), QPointF(-4, -20 - bob))
            painter.drawLine(QPointF(0, -27 - bob), QPointF(1, -20 - bob))
            painter.drawLine(QPointF(5, -26 - bob), QPointF(6, -20 - bob))

            hx, hy = 15, (-28 - bob) if self.state != "PLAY_TREE" else -31
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(body_color)
            painter.drawEllipse(QPointF(hx, hy), 9.5, 8.5)
            painter.drawPolygon(QPolygonF([QPointF(hx - 6, hy - 5), QPointF(hx - 8, hy - 15), QPointF(hx, hy - 8)]))
            painter.drawPolygon(QPolygonF([QPointF(hx + 1, hy - 8), QPointF(hx + 7, hy - 15), QPointF(hx + 8, hy - 5)]))
            painter.setBrush(inner_ear)
            painter.drawPolygon(QPolygonF([QPointF(hx - 5, hy - 7), QPointF(hx - 6.5, hy - 12), QPointF(hx - 1.5, hy - 8)]))

            eye_r = 2.6 if self.startle_t > 0 else 2.1
            painter.setBrush(QColor(245, 215, 95))
            painter.drawEllipse(QPointF(hx + 4, hy - 1), eye_r, eye_r + 0.2)
            painter.setBrush(QColor(20, 20, 20))
            painter.drawEllipse(QPointF(hx + 4.5, hy - 1), 1.0, 1.7)
            painter.setBrush(inner_ear)
            painter.drawEllipse(QPointF(hx + 8.5, hy + 1.5), 1.4, 1.1)

        painter.restore()


# ============================================================================
# Ayarlar & Renk Özelleştirme Penceresi
# ============================================================================


class SettingsWindow(QWidget):
    def __init__(self, overlay: "WinterOverlay"):
        super().__init__(None)
        self.overlay = overlay
        self.setWindowTitle("Kış Masaüstü — Ayarlar & Renkler")
        self.setFixedWidth(455)
        self.setMinimumHeight(630)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowIcon(overlay.tray.icon())

        self.setStyleSheet(
            """
            QWidget { background-color: #161B26; color: #ECF2FF; font-family: "SF Pro Text", "Helvetica Neue"; font-size: 13px; }
            QGroupBox { border: 1px solid #2A3447; border-radius: 10px; margin-top: 12px; padding: 12px 10px 10px 10px; font-weight: 600; color: #9CC2FF; }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }
            QPushButton { background-color: #253047; border: 1px solid #354566; border-radius: 7px; padding: 7px 10px; font-weight: 600; }
            QPushButton:hover { background-color: #324261; }
            QPushButton#AutoBtn { background-color: #1F7A54; border: 1px solid #2CA874; color: #FFFFFF; padding: 9px 14px; }
            QPushButton#AutoBtn:hover { background-color: #269265; }
            QComboBox { background-color: #20293D; border: 1px solid #344363; border-radius: 6px; padding: 5px 10px; }
            QSlider::groove:horizontal { height: 6px; background: #273248; border-radius: 3px; }
            QSlider::handle:horizontal { background: #66B2FF; width: 15px; margin: -5px 0; border-radius: 7px; }
            QCheckBox { spacing: 8px; padding: 2px 0; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        sf = QFrame()
        sf.setStyleSheet("QFrame { background-color: #1E2738; border: 1px solid #303E59; border-radius: 10px; padding: 8px; }")
        sf_lay = QVBoxLayout(sf)
        sf_lay.setSpacing(6)
        self.mode_label = QLabel()
        self.mode_label.setFont(QFont("SF Pro Text", 12, QFont.Weight.Bold))
        self.mode_desc = QLabel()
        self.mode_desc.setWordWrap(True)
        self.mode_desc.setStyleSheet("color: #A7B7D6; font-size: 12px;")
        self.btn_return_auto = QPushButton("Tam Otomatik Moda Dön (Otopilot)")
        self.btn_return_auto.setObjectName("AutoBtn")
        self.btn_return_auto.clicked.connect(self._on_return_auto)
        sf_lay.addWidget(self.mode_label)
        sf_lay.addWidget(self.mode_desc)
        sf_lay.addWidget(self.btn_return_auto)
        root.addWidget(sf)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        body = QVBoxLayout(container)
        body.setContentsMargins(0, 0, 4, 0)
        body.setSpacing(10)

        grp_colors = QGroupBox("Renkler ve Hazır Temalar")
        col_lay = QVBoxLayout(grp_colors)
        tr = QHBoxLayout()
        tr.addWidget(QLabel("Hazır Tema:"))
        self.combo_theme = QComboBox()
        self.combo_theme.addItems(list(THEME_PRESETS.keys()) + ["Özel"])
        self.combo_theme.currentTextChanged.connect(self._on_theme_selected)
        tr.addWidget(self.combo_theme, 1)
        col_lay.addLayout(tr)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.color_buttons: dict[str, QPushButton] = {}
        for idx, (key, label) in enumerate(
            [
                ("flake_color", "Kar Tanesi"),
                ("pile_color", "Biriken Kar"),
                ("tree_color", "Yılbaşı Ağacı"),
                ("light_color", "Ağaç Işıkları"),
                ("cat_color", "Kedi Rengi"),
                ("bed_color", "Kedi Minderi"),
                ("sparkle_color", "Parıltı / Konfeti"),
            ]
        ):
            r, c = divmod(idx, 2)
            btn = QPushButton(label)
            btn.clicked.connect(lambda _ch=False, k=key, l=label: self._pick_color(k, l))
            self.color_buttons[key] = btn
            grid.addWidget(btn, r, c)
        col_lay.addLayout(grid)

        self.chk_multicolor = QCheckBox("Ağaç ışıkları çok renkli yansın")
        self.chk_multicolor.toggled.connect(lambda v: self._user_change("multicolor_lights", v))
        col_lay.addWidget(self.chk_multicolor)
        body.addWidget(grp_colors)

        grp_phys = QGroupBox("Kar ve Rüzgâr (Değiştirince Manuele Geçer)")
        phys_lay = QVBoxLayout(grp_phys)
        self.sl_intensity, self.lbl_intensity = self._make_slider(phys_lay, "Kar Yoğunluğu", 40, 420, lambda v: self._user_change("snow_intensity", v))
        self.sl_speed, self.lbl_speed = self._make_slider(phys_lay, "Yağış Hızı (%)", 40, 200, lambda v: self._user_change("snow_speed", v))
        self.sl_scale, self.lbl_scale = self._make_slider(phys_lay, "Kar Boyutu (%)", 60, 180, lambda v: self._user_change("flake_scale", v))
        self.sl_wind, self.lbl_wind = self._make_slider(phys_lay, "Rüzgâr Yön/Şiddet", -350, 350, lambda v: self._user_change("wind_strength", v))
        self.sl_pile, self.lbl_pile = self._make_slider(phys_lay, "Pencere Kar Yüksekliği", 6, 30, lambda v: self._user_change("max_pile_height", v))
        body.addWidget(grp_phys)

        grp_opts = QGroupBox("Özellikler ve Başlangıç")
        opts_lay = QVBoxLayout(grp_opts)
        self.chk_autostart = QCheckBox("macOS açılışında otomatik başlat (LaunchAgent)")
        self.chk_autostart.toggled.connect(self._on_autostart_toggled)
        self.chk_decor = QCheckBox("Yılbaşı ağacı ve masaüstü kedisini göster")
        self.chk_decor.toggled.connect(lambda v: self._user_change("show_decor", v))
        self.chk_santa = QCheckBox("Noel Baba kızağı ve hediye düşüşünü göster")
        self.chk_santa.toggled.connect(lambda v: self._user_change("show_santa", v))
        self.chk_win_snow = QCheckBox("Açık pencerelerin üstünde kar biriksin")
        self.chk_win_snow.toggled.connect(lambda v: self._user_change("window_snow_enabled", v))
        self.chk_snowball = QCheckBox("Pencerede kar topu yuvarlama ve kardan adam")
        self.chk_snowball.toggled.connect(lambda v: self._user_change("snowball_enabled", v))
        self.chk_snowplow = QCheckBox("1 dk boşta kalınca kar küreme aracı gelsin")
        self.chk_snowplow.toggled.connect(lambda v: self._user_change("snowplow_enabled", v))
        self.chk_mouse = QCheckBox("Fare kar izi aktif olsun")
        self.chk_mouse.toggled.connect(lambda v: self._user_change("mouse_trail_enabled", v))
        for w in (
            self.chk_autostart,
            self.chk_decor,
            self.chk_santa,
            self.chk_win_snow,
            self.chk_snowball,
            self.chk_snowplow,
            self.chk_mouse,
        ):
            opts_lay.addWidget(w)
        body.addWidget(grp_opts)

        act_grid = QGridLayout()
        act_grid.setSpacing(8)
        b_santa = QPushButton("Noel Baba Gönder")
        b_santa.clicked.connect(self.overlay.summon_santa)
        b_plow = QPushButton("Kar Küreme Çağır")
        b_plow.clicked.connect(self.overlay.summon_snowplow)
        b_burst = QPushButton("Kar Savur")
        b_burst.clicked.connect(self.overlay.trigger_snow_burst)
        b_clear = QPushButton("Karı & Kardan Adamı Temizle")
        b_clear.clicked.connect(self.overlay.clear_accumulated_snow)
        act_grid.addWidget(b_santa, 0, 0)
        act_grid.addWidget(b_plow, 0, 1)
        act_grid.addWidget(b_burst, 1, 0)
        act_grid.addWidget(b_clear, 1, 1)
        body.addLayout(act_grid)

        scroll.setWidget(container)
        root.addWidget(scroll, 1)
        self.sync_from_overlay()

    def _make_slider(self, parent_layout, title: str, mn: int, mx: int, cb):
        row = QHBoxLayout()
        row.addWidget(QLabel(title))
        row.addStretch(1)
        lv = QLabel()
        lv.setStyleSheet("color: #7CC2FF; font-weight: 600;")
        row.addWidget(lv)
        parent_layout.addLayout(row)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(mn, mx)
        sl.valueChanged.connect(cb)
        parent_layout.addWidget(sl)
        return sl, lv

    def _style_color_btn(self, key: str, hex_col: str) -> None:
        c = QColor(hex_col)
        tc = "#111620" if c.lightness() > 145 else "#FFFFFF"
        self.color_buttons[key].setStyleSheet(
            f"QPushButton {{ background-color: {hex_col}; color: {tc}; border: 1px solid #4A5A7A; border-radius: 7px; padding: 7px 10px; font-weight: 600; }}"
        )

    def _pick_color(self, key: str, label: str) -> None:
        picked = QColorDialog.getColor(QColor(self.overlay.settings[key]), self, f"{label} Rengi Seç")
        if picked.isValid():
            self.overlay.settings["theme_name"] = "Özel"
            self._user_change(key, picked.name().upper())

    def _on_theme_selected(self, name: str) -> None:
        if name in THEME_PRESETS:
            self.overlay.apply_theme(name, manual_trigger=True)
            self.sync_from_overlay()

    def _on_autostart_toggled(self, checked: bool) -> None:
        self.overlay.settings["auto_start"] = checked
        AutoStartManager.set_enabled(checked)
        save_settings(self.overlay.settings)

    def _on_return_auto(self) -> None:
        self.overlay.set_auto_mode(True)
        self.sync_from_overlay()

    def _user_change(self, key: str, value) -> None:
        self.overlay.apply_manual_setting(key, value)
        self.sync_from_overlay()

    def sync_from_overlay(self) -> None:
        s = self.overlay.settings
        if s["auto_mode"]:
            self.mode_label.setText(f"● MOD: TAM OTOMATİK ({self.overlay.auto_weather_name})")
            self.mode_label.setStyleSheet("color: #4CE09B;")
            self.mode_desc.setText("Hava durumu, rüzgâr, kar ve etkinlikler otomatik akıyor. Herhangi bir ayara dokununca Manuele geçer.")
            self.btn_return_auto.setVisible(False)
        else:
            self.mode_label.setText("● MOD: MANUEL (Senin Ayarların Aktif)")
            self.mode_label.setStyleSheet("color: #FFB74D;")
            self.mode_desc.setText("Müdahale ettiğin için kontroller sende. İstediğin an Tam Otomatik Moda dönebilirsin.")
            self.btn_return_auto.setVisible(True)

        widgets = [
            self.combo_theme,
            self.chk_multicolor,
            self.sl_intensity,
            self.sl_speed,
            self.sl_scale,
            self.sl_wind,
            self.sl_pile,
            self.chk_autostart,
            self.chk_decor,
            self.chk_santa,
            self.chk_win_snow,
            self.chk_snowball,
            self.chk_snowplow,
            self.chk_mouse,
        ]
        for w in widgets:
            w.blockSignals(True)

        idx = self.combo_theme.findText(s.get("theme_name", "Klasik Kış"))
        self.combo_theme.setCurrentIndex(idx if idx >= 0 else self.combo_theme.count() - 1)
        for key in self.color_buttons:
            self._style_color_btn(key, s[key])

        self.chk_multicolor.setChecked(bool(s["multicolor_lights"]))
        self.sl_intensity.setValue(int(s["snow_intensity"]))
        self.lbl_intensity.setText(f"{int(s['snow_intensity'])} adet")
        self.sl_speed.setValue(int(s["snow_speed"]))
        self.lbl_speed.setText(f"%{int(s['snow_speed'])}")
        self.sl_scale.setValue(int(s["flake_scale"]))
        self.lbl_scale.setText(f"%{int(s['flake_scale'])}")
        self.sl_wind.setValue(int(s["wind_strength"]))
        self.lbl_wind.setText(f"{s['wind_strength'] / 100.0:+.2f}")
        self.sl_pile.setValue(int(s["max_pile_height"]))
        self.lbl_pile.setText(f"{int(s['max_pile_height'])} px")
        self.chk_autostart.setChecked(AutoStartManager.is_enabled())
        self.chk_decor.setChecked(bool(s["show_decor"]))
        self.chk_santa.setChecked(bool(s["show_santa"]))
        self.chk_win_snow.setChecked(bool(s["window_snow_enabled"]))
        self.chk_snowball.setChecked(bool(s["snowball_enabled"]))
        self.chk_snowplow.setChecked(bool(s["snowplow_enabled"]))
        self.chk_mouse.setChecked(bool(s["mouse_trail_enabled"]))

        for w in widgets:
            w.blockSignals(False)

    def closeEvent(self, event):
        event.ignore()
        self.hide()


# ============================================================================
# Ana Masaüstü Kış Katmanı (macOS)
# ============================================================================


class WinterOverlay(QWidget):
    AUTO_WEATHER_PROFILES = [
        ("Hafif Kar", 125, 85, 35),
        ("Klasik Kış", 220, 100, 95),
        ("Kuzey Esintisi", 270, 120, -180),
        ("Kar Tipisi", 350, 138, 250),
        ("Sakin Gece", 150, 78, -40),
    ]

    def __init__(self, ipc_server: QLocalServer):
        super().__init__()
        self.setWindowTitle(OVERLAY_TITLE)
        self.ipc_server = ipc_server
        self.ipc_server.newConnection.connect(self._on_ipc_connection)

        self.own_pid = os.getpid()
        self.settings = load_settings()
        if not self.settings.get("initialized", False):
            AutoStartManager.set_enabled(True)
            self.settings["auto_start"] = True
            self.settings["initialized"] = True
            save_settings(self.settings)

        screen = QApplication.primaryScreen()
        self.screen_geo = screen.geometry()
        self.avail_geo = screen.availableGeometry()

        self.setGeometry(self.screen_geo)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.w = float(self.screen_geo.width())
        self.h = float(self.screen_geo.height())
        self.ground_y = float(self.avail_geo.bottom() - self.screen_geo.top())

        self.auto_weather_idx = 1
        self.auto_weather_name = self.AUTO_WEATHER_PROFILES[1][0]
        self.auto_phase_timer = random.uniform(22.0, 36.0)
        self.auto_burst_timer = random.uniform(30.0, 55.0)
        self.target_intensity = float(self.settings["snow_intensity"])
        self.target_speed = float(self.settings["snow_speed"])
        self.target_wind_x = float(self.settings["wind_strength"]) / 100.0
        self.wind_x = self.target_wind_x

        self.elapsed = 0.0
        self.last_tick = time.perf_counter()
        self._hotkeys_down: set[str] = set()

        self.mouse_x = -1000.0
        self.mouse_y = -1000.0
        self.mouse_vx = 0.0
        self.mouse_vy = 0.0
        self.prev_lbtn = False

        self.flakes: list[Snowflake] = []
        self.transient_flakes: list[Snowflake] = []
        self.sparkles: list[Sparkle] = []
        self.gifts: list[GiftBox] = []
        self.snowballs: list[Snowball] = []
        self.active_ball: Snowball | None = None
        self.next_ball_id = 1
        self.snowmen: list[Snowman] = []

        self.ground_bin_w = 6
        self.ground_bins = [0.0] * max(1, int(self.w // self.ground_bin_w) + 1)

        self.windows_z_order: list[tuple[int, float, float, float, float]] = []
        self.window_snow: dict[int, WindowSnowState] = {}

        self.santa_active = False
        self.santa_x = -260.0
        self.santa_base_y = 95.0
        self.santa_dir = 1
        self.santa_cooldown = 8.0
        self.santa_dropped_gift = False
        self.santa_dodge_y = 0.0
        self.santa_dodge_vy = 0.0
        self.santa_boost = 1.0
        self.reindeer_dodge = [0.0, 0.0]
        self.reindeer_dodge_v = [0.0, 0.0]

        self.snowplow = Snowplow(self.w, self.ground_y)
        self.tree_x = self.w - 135.0
        self.cat = DesktopCat(self.tree_x - 165.0, self.tree_x, self.ground_y, self.w)

        rng = random.Random(2026)
        self.tree_lights: list[tuple[float, float, QColor, float]] = []
        palette = [QColor(255, 80, 80), QColor(255, 220, 90), QColor(95, 200, 255), QColor(255, 140, 210), QColor(130, 255, 150)]
        for row in range(6):
            frac = (row + 0.6) / 6.2
            half_w = 18 + frac * 62
            y_off = -195 + frac * 165
            cnt = 3 + row
            for j in range(cnt):
                lx = -half_w * 0.8 + (2 * half_w * 0.8) * (j / max(1, cnt - 1)) + rng.uniform(-5, 5)
                ly = y_off + rng.uniform(-6, 6)
                self.tree_lights.append((lx, ly, rng.choice(palette), rng.uniform(0, math.tau)))

        self._sync_flake_count()
        self.tray = self._setup_tray()
        self.settings_window = SettingsWindow(self)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._on_frame)
        self.anim_timer.start(16)

        self.win_timer = QTimer(self)
        self.win_timer.timeout.connect(self._poll_windows_and_hotkeys)
        self.win_timer.start(33)

        self.ui_sync_timer = QTimer(self)
        self.ui_sync_timer.timeout.connect(self._sync_settings_ui_if_open)
        self.ui_sync_timer.start(500)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(120, self._configure_mac_window)

    def _configure_mac_window(self) -> None:
        """Katmanın tıklamayla gizlenmemesini ve tüm Spaces masaüstlerinde sabit kalmasını sağlar."""
        try:
            behavior = (
                AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                | AppKit.NSWindowCollectionBehaviorStationary
                | AppKit.NSWindowCollectionBehaviorIgnoresCycle
                | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            )
            for ns_win in AppKit.NSApp().windows():
                if ns_win.title() == OVERLAY_TITLE:
                    ns_win.setHidesOnDeactivate_(False)
                    ns_win.setIgnoresMouseEvents_(True)
                    ns_win.setLevel_(Quartz.kCGFloatingWindowLevel)
                    ns_win.setCollectionBehavior_(behavior)
                    break
        except Exception:
            pass

    def closeEvent(self, event):
        save_settings(self.settings)
        self.ipc_server.close()
        super().closeEvent(event)

    def _on_ipc_connection(self) -> None:
        sock = self.ipc_server.nextPendingConnection()
        if sock is None:
            return
        sock.waitForReadyRead(200)
        sock.readAll()
        sock.disconnectFromServer()
        self.open_settings()

    def set_auto_mode(self, enabled: bool) -> None:
        self.settings["auto_mode"] = enabled
        save_settings(self.settings)
        self._update_tray_mode_label()
        if self.settings_window.isVisible():
            self.settings_window.sync_from_overlay()

    def apply_manual_setting(self, key: str, value) -> None:
        self.settings[key] = value
        self.settings["auto_mode"] = False
        if key == "snow_intensity":
            self.target_intensity = float(value)
            self._sync_flake_count()
        elif key == "wind_strength":
            self.target_wind_x = float(value) / 100.0
        elif key == "snow_speed":
            self.target_speed = float(value)
        elif key == "window_snow_enabled" and not value:
            for st in self.window_snow.values():
                st.bins = [0.0] * len(st.bins)
        save_settings(self.settings)
        self._update_tray_mode_label()

    def apply_theme(self, theme_name: str, manual_trigger: bool = True) -> None:
        preset = THEME_PRESETS.get(theme_name)
        if not preset:
            return
        self.settings["theme_name"] = theme_name
        for k, v in preset.items():
            self.settings[k] = v
        if manual_trigger:
            self.settings["auto_mode"] = False
        save_settings(self.settings)
        self._update_tray_mode_label()

    def open_settings(self) -> None:
        self.settings_window.sync_from_overlay()
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def _sync_settings_ui_if_open(self) -> None:
        if self.settings_window.isVisible() and self.settings["auto_mode"]:
            self.settings_window.sync_from_overlay()

    def _create_tray_icon(self) -> QIcon:
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(30, 120, 210))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(4, 4, 56, 56)
        p.setPen(QPen(QColor(255, 255, 255), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(3):
            ang = i * math.pi / 3
            dx, dy = math.cos(ang) * 18, math.sin(ang) * 18
            p.drawLine(QPointF(32 - dx, 32 - dy), QPointF(32 + dx, 32 + dy))
        p.end()
        return QIcon(pm)

    def _setup_tray(self) -> QSystemTrayIcon:
        tray = QSystemTrayIcon(self._create_tray_icon(), self)
        tray.setToolTip("Kış Masaüstü")

        menu = QMenu()
        a_set = QAction("Ayarlar ve Renkler (Ctrl+Option+A)", self)
        a_set.triggered.connect(self.open_settings)
        menu.addAction(a_set)
        self.act_mode_toggle = QAction(self)
        self.act_mode_toggle.triggered.connect(lambda: self.set_auto_mode(not self.settings["auto_mode"]))
        menu.addAction(self.act_mode_toggle)
        menu.addSeparator()

        tm = menu.addMenu("Hızlı Tema")
        for name in THEME_PRESETS:
            act = QAction(name, self)
            act.triggered.connect(lambda _c=False, n=name: self.apply_theme(n, manual_trigger=True))
            tm.addAction(act)
        menu.addSeparator()

        a_santa = QAction("Noel Baba Gönder (Ctrl+Option+S)", self)
        a_santa.triggered.connect(self.summon_santa)
        menu.addAction(a_santa)
        a_plow = QAction("Kar Küreme Aracı Çağır (Ctrl+Option+P)", self)
        a_plow.triggered.connect(self.summon_snowplow)
        menu.addAction(a_plow)
        a_burst = QAction("Kar Savur (Ctrl+Option+B)", self)
        a_burst.triggered.connect(self.trigger_snow_burst)
        menu.addAction(a_burst)
        a_clear = QAction("Karı ve Kardan Adamları Temizle (Ctrl+Option+C)", self)
        a_clear.triggered.connect(self.clear_accumulated_snow)
        menu.addAction(a_clear)
        menu.addSeparator()

        a_quit = QAction("Çıkış", self)
        a_quit.triggered.connect(QApplication.instance().quit)
        menu.addAction(a_quit)

        tray.setContextMenu(menu)
        self._update_tray_mode_label()
        tray.show()
        return tray

    def _update_tray_mode_label(self) -> None:
        if hasattr(self, "act_mode_toggle"):
            self.act_mode_toggle.setText(
                "Mod: Tam Otomatik (Manuele Geç)" if self.settings["auto_mode"] else "Mod: Manuel (Tam Otomatiğe Dön)"
            )

    def clear_accumulated_snow(self) -> None:
        self.ground_bins = [0.0] * len(self.ground_bins)
        for st in self.window_snow.values():
            st.bins = [0.0] * len(st.bins)
        self.snowballs.clear()
        self.active_ball = None
        self.snowmen.clear()

    def summon_snowplow(self) -> None:
        self.snowplow.start()

    def summon_santa(self) -> None:
        if not self.santa_active:
            self.santa_active = True
            self.santa_dir = random.choice([1, -1])
            self.santa_x = -260.0 if self.santa_dir == 1 else self.w + 260.0
            self.santa_base_y = random.uniform(75.0, min(220.0, self.h * 0.25))
            self.santa_dropped_gift = False
            self.santa_dodge_y = 0.0
            self.santa_dodge_vy = 0.0
            self.santa_boost = 1.0
            self.reindeer_dodge = [0.0, 0.0]
            self.reindeer_dodge_v = [0.0, 0.0]

    def trigger_snow_burst(self) -> None:
        for _ in range(85):
            if len(self.transient_flakes) > 360:
                break
            self.transient_flakes.append(
                Snowflake(
                    x=random.uniform(0, self.w),
                    y=random.uniform(-40, self.h * 0.3),
                    vx=random.uniform(-3.0, 4.5),
                    vy=random.uniform(2.5, 5.8),
                    radius=random.uniform(2.0, 4.6),
                    alpha=random.randint(190, 255),
                    layer=2,
                    phase=random.uniform(0, math.tau),
                    crystal=random.random() < 0.25,
                    transient=True,
                    life=random.uniform(2.5, 5.0),
                )
            )

    def _spawn_flake(self, random_y: bool = False) -> Snowflake:
        layer = random.choices([0, 1, 2], weights=[0.35, 0.45, 0.20])[0]
        if layer == 0:
            r, vy, alpha = random.uniform(1.2, 2.2), random.uniform(0.65, 1.25), random.randint(105, 165)
        elif layer == 1:
            r, vy, alpha = random.uniform(2.2, 3.5), random.uniform(1.25, 2.1), random.randint(165, 225)
        else:
            r, vy, alpha = random.uniform(3.4, 5.0), random.uniform(2.0, 3.1), random.randint(215, 255)
        return Snowflake(
            x=random.uniform(-60, self.w + 60),
            y=random.uniform(0, self.ground_y) if random_y else random.uniform(-45, -5),
            vx=random.uniform(-0.3, 0.3),
            vy=vy,
            radius=r,
            alpha=alpha,
            layer=layer,
            phase=random.uniform(0, math.tau),
            crystal=(layer == 2 and random.random() < 0.35),
        )

    def _sync_flake_count(self) -> None:
        target = max(30, min(450, int(self.settings["snow_intensity"])))
        while len(self.flakes) < target:
            self.flakes.append(self._spawn_flake(random_y=True))
        if len(self.flakes) > target:
            self.flakes = self.flakes[:target]

    def _update_autopilot(self, dt: float) -> None:
        if not self.settings["auto_mode"]:
            self.target_wind_x = float(self.settings["wind_strength"]) / 100.0
            return

        self.auto_phase_timer -= dt
        if self.auto_phase_timer <= 0:
            choices = [i for i in range(len(self.AUTO_WEATHER_PROFILES)) if i != self.auto_weather_idx]
            self.auto_weather_idx = random.choice(choices)
            name, intensity, speed, wind_i = self.AUTO_WEATHER_PROFILES[self.auto_weather_idx]
            self.auto_weather_name = name
            self.target_intensity = float(intensity)
            self.target_speed = float(speed)
            self.target_wind_x = wind_i / 100.0
            self.auto_phase_timer = random.uniform(24.0, 42.0)

        ci, cs = float(self.settings["snow_intensity"]), float(self.settings["snow_speed"])
        if abs(self.target_intensity - ci) > 0.8:
            self.settings["snow_intensity"] = int(round(ci + (self.target_intensity - ci) * min(1.0, dt * 0.6)))
            self._sync_flake_count()
        if abs(self.target_speed - cs) > 0.5:
            self.settings["snow_speed"] = int(round(cs + (self.target_speed - cs) * min(1.0, dt * 0.6)))

        self.settings["wind_strength"] = int(round(self.wind_x * 100))
        self.auto_burst_timer -= dt
        if self.auto_burst_timer <= 0:
            self.trigger_snow_burst()
            self.auto_burst_timer = random.uniform(35.0, 65.0)

        self.target_wind_x = max(-3.2, min(3.2, self.target_wind_x + 0.45 * math.sin(self.elapsed * 0.65) * 0.01))

    def _spawn_shed_particle(self, x: float, y: float, vx: float, vy: float, r: float, grav: float = 0.14) -> None:
        if len(self.transient_flakes) >= 420:
            return
        self.transient_flakes.append(
            Snowflake(
                x=x,
                y=y,
                vx=vx,
                vy=vy,
                radius=r,
                alpha=random.randint(200, 255),
                layer=2,
                phase=random.uniform(0, math.tau),
                transient=True,
                life=random.uniform(1.6, 3.4),
                gravity=grav,
            )
        )

    def _shed_window_snow_physics(self, st: WindowSnowState, dx: float, dy: float, gone: bool = False) -> None:
        n = len(st.bins)
        if n == 0:
            return
        if gone:
            for i in range(0, n, 2):
                hv = st.bins[i]
                if hv > 0.7:
                    self._spawn_shed_particle(st.left + i * st.bin_w, st.top - hv * 0.5, random.uniform(-1.5, 1.5), random.uniform(0.5, 2.5), random.uniform(2.0, 4.2))
                    st.bins[i] = 0.0
            return

        speed = math.hypot(dx, dy)
        if speed < 2.2:
            return

        if abs(dx) > 1.8:
            slide_dir = -1 if dx > 0 else 1
            shift_ratio = min(0.55, abs(dx) / 36.0)
            edge_zone = max(3, min(14, n // 6))
            if slide_dir == -1:
                for i in range(n - 1):
                    moved = st.bins[i + 1] * shift_ratio
                    st.bins[i] = min(28.0, st.bins[i] + moved * 0.82)
                    st.bins[i + 1] -= moved
                for i in range(edge_zone):
                    if st.bins[i] > 0.8 and random.random() < min(0.95, 0.25 + abs(dx) / 18.0):
                        spill = st.bins[i] * min(0.75, 0.28 + abs(dx) / 28.0)
                        st.bins[i] = max(0.0, st.bins[i] - spill)
                        self._spawn_shed_particle(st.left + i * st.bin_w, st.top - random.uniform(0.0, spill + 2.0), -abs(dx) * 0.24 - random.uniform(0.8, 3.2), random.uniform(-1.6, 0.6) + dy * 0.12, random.uniform(2.0, 4.4))
            else:
                for i in range(n - 1, 0, -1):
                    moved = st.bins[i - 1] * shift_ratio
                    st.bins[i] = min(28.0, st.bins[i] + moved * 0.82)
                    st.bins[i - 1] -= moved
                for i in range(n - edge_zone, n):
                    if st.bins[i] > 0.8 and random.random() < min(0.95, 0.25 + abs(dx) / 18.0):
                        spill = st.bins[i] * min(0.75, 0.28 + abs(dx) / 28.0)
                        st.bins[i] = max(0.0, st.bins[i] - spill)
                        self._spawn_shed_particle(st.left + i * st.bin_w, st.top - random.uniform(0.0, spill + 2.0), abs(dx) * 0.24 + random.uniform(0.8, 3.2), random.uniform(-1.6, 0.6) + dy * 0.12, random.uniform(2.0, 4.4))

        if abs(dy) > 2.4:
            drop_ratio = min(0.85, abs(dy) / 22.0)
            for i in range(0, n, 2):
                hv = st.bins[i]
                if hv < 0.8:
                    continue
                ef = 1.0 if (i < 10 or i > n - 10) else 0.45
                if random.random() < drop_ratio * ef:
                    outward = (-1.0 if i < n * 0.5 else 1.0) * (1.8 if (i < 10 or i > n - 10) else 0.4)
                    vy_p = max(-5.5, dy * 0.22 - random.uniform(1.0, 2.8)) if dy < 0 else random.uniform(-0.3, 1.6)
                    vx_p = outward * random.uniform(1.0, 2.6) + (dx * 0.15 if dy < 0 else -dx * 0.12)
                    self._spawn_shed_particle(st.left + i * st.bin_w, st.top - random.uniform(0, hv), vx_p, vy_p, random.uniform(1.8, 4.0))
                    st.bins[i] *= max(0.0, 1.0 - drop_ratio * 0.65)

        if speed > 14.0:
            for i in range(0, n, 3):
                if st.bins[i] > 1.0 and random.random() < 0.35:
                    self._spawn_shed_particle(st.left + i * st.bin_w, st.top - st.bins[i] * 0.6, -dx * 0.18 + random.uniform(-2.2, 2.2), -abs(dy) * 0.12 + random.uniform(-1.2, 1.5), random.uniform(1.8, 3.8))
                    st.bins[i] *= 0.55

    def _poll_windows_and_hotkeys(self) -> None:
        for ch, fn in (
            ("A", self.open_settings),
            ("S", self.summon_santa),
            ("P", self.summon_snowplow),
            ("B", self.trigger_snow_burst),
            ("C", self.clear_accumulated_snow),
        ):
            if MacHelper.is_ctrl_opt_key(ch):
                if ch not in self._hotkeys_down:
                    self._hotkeys_down.add(ch)
                    fn()
            else:
                self._hotkeys_down.discard(ch)

        current = MacHelper.get_visible_windows(self.own_pid, float(self.screen_geo.left()), float(self.screen_geo.top()))
        self.windows_z_order = current
        seen: set[int] = set()
        deltas: dict[int, tuple[float, float]] = {}

        for wid, l, t, r, b in current:
            seen.add(wid)
            if wid in self.window_snow:
                st = self.window_snow[wid]
                dx, dy = l - st.left, t - st.top
                if abs(dx) > 0.5 or abs(dy) > 0.5:
                    deltas[wid] = (dx, dy)
                    self._shed_window_snow_physics(st, dx, dy, gone=False)
                st.left, st.top, st.right, st.bottom = l, t, r, b
                st.ensure_bins()
                st.smooth()
            else:
                st = WindowSnowState(wid=wid, left=l, top=t, right=r, bottom=b)
                st.ensure_bins()
                self.window_snow[wid] = st

        for gone_wid in list(self.window_snow.keys()):
            if gone_wid not in seen:
                self._shed_window_snow_physics(self.window_snow[gone_wid], 0.0, 2.0, gone=True)
                del self.window_snow[gone_wid]

        # Pencere üstündeki kar topları: ekran dışına kayma ve anlık kaybolma koruması
        for b in self.snowballs:
            if b.mode == "RESTING" and b.anchor_wid is not None:
                st = self.window_snow.get(b.anchor_wid)
                offscreen = (
                    st is None
                    or st.right < 40.0
                    or st.left > self.w - 40.0
                    or st.top < 20.0
                    or st.top > self.ground_y + 10.0
                )
                if offscreen:
                    b.missing_ticks += 1
                    if b.missing_ticks >= 5:
                        b.anchor_wid = None
                        b.stacked_on_id = None
                        b.missing_ticks = 0
                        b.x = max(b.radius + 10.0, min(self.w - b.radius - 10.0, b.x))
                        b.mode = "FALLING"
                else:
                    b.missing_ticks = 0
                    dx, dy = deltas.get(b.anchor_wid, (0.0, 0.0))
                    if math.hypot(dx, dy) > 22.0:
                        b.anchor_wid, b.stacked_on_id, b.vx, b.vy, b.mode = None, None, -dx * 0.18, -1.5, "FALLING"
                    elif b.stacked_on_id is None:
                        max_rel = max(b.radius, (st.right - st.left) - b.radius)
                        b.rel_x = max(b.radius, min(max_rel, b.rel_x))
                        b.x = max(b.radius + 10.0, min(self.w - b.radius - 10.0, st.left + b.rel_x))
                        b.y = st.top - b.radius

        by_id = {b.bid: b for b in self.snowballs}
        for b in self.snowballs:
            if b.mode == "RESTING" and b.stacked_on_id is not None:
                below = by_id.get(b.stacked_on_id)
                if below is None or below.mode != "RESTING":
                    b.stacked_on_id, b.anchor_wid, b.mode = None, None, "FALLING"
                else:
                    b.x = below.x
                    b.y = below.y - below.radius - b.radius * 0.78

        # Kardan adamlar: pencere ekran dışına kayarsa serbest kalıp Dock üstüne iner (kaybolmaz)
        for sm in self.snowmen:
            if sm.anchor_wid is not None:
                st = self.window_snow.get(sm.anchor_wid)
                offscreen = (
                    st is None
                    or st.right < 40.0
                    or st.left > self.w - 40.0
                    or st.top < 20.0
                    or st.top > self.ground_y + 10.0
                )
                if offscreen:
                    sm.missing_ticks += 1
                    if sm.missing_ticks >= 5:
                        sm.anchor_wid = None
                        sm.missing_ticks = 0
                        sm.x = max(sm.r_bot + 14.0, min(self.w - sm.r_bot - 14.0, sm.x))
                else:
                    sm.missing_ticks = 0
                    dx, _dy = deltas.get(sm.anchor_wid, (0.0, 0.0))
                    max_rel = max(sm.r_bot, (st.right - st.left) - sm.r_bot)
                    sm.rel_x = max(sm.r_bot, min(max_rel, sm.rel_x))
                    sm.x = max(sm.r_bot + 10.0, min(self.w - sm.r_bot - 10.0, st.left + sm.rel_x))
                    sm.base_y = st.top
                    sm.vy = 0.0
                    if abs(dx) > 2.5:
                        sm.wobble_vel += -dx * 0.45

    def _try_click_characters(self, nx: float, ny: float) -> bool:
        if self.settings["show_decor"]:
            if abs(nx - self.cat.x) < 34.0 and (self.ground_y - 48.0) <= ny <= (self.ground_y + 6.0):
                self.cat.react_to_click(nx)
                for _ in range(6):
                    self.sparkles.append(Sparkle(self.cat.x, self.ground_y - 24.0, random.uniform(-1.8, 1.8), random.uniform(-2.6, -0.6), random.uniform(2.0, 3.5), QColor(255, 240, 175), decay=0.04))
                return True

        if self.santa_active:
            sy = self.santa_base_y + math.sin(self.elapsed * 2.6) * 14.0 + self.santa_dodge_y
            for idx, rx in enumerate([62.0, 112.0]):
                wx = self.santa_x + self.santa_dir * rx
                wy = sy - 4.0 + math.sin(self.elapsed * 8.0 + idx * 1.4) * 5.0 + self.reindeer_dodge[idx]
                if math.hypot(nx - wx, ny - wy) < 30.0:
                    pdir = -1.0 if ny >= wy else 1.0
                    self.reindeer_dodge_v[idx] = pdir * 135.0
                    self.santa_dodge_vy += pdir * 45.0
                    self.santa_boost = min(1.65, self.santa_boost + 0.42)
                    for _ in range(7):
                        self.sparkles.append(Sparkle(wx, wy, random.uniform(-2.0, 2.0), random.uniform(-2.0, 1.5), random.uniform(2.0, 4.0), QColor(255, 230, 130), decay=0.035))
                    return True
            sx = self.santa_x - self.santa_dir * 16.0
            if math.hypot(nx - sx, ny - (sy - 6.0)) < 48.0:
                pdir = -1.0 if ny >= sy else 1.0
                self.santa_dodge_vy = pdir * 140.0
                self.santa_boost = min(1.55, self.santa_boost + 0.35)
                for _ in range(9):
                    self.sparkles.append(Sparkle(sx, sy - 8.0, random.uniform(-2.2, 2.2), random.uniform(-2.4, 1.2), random.uniform(2.2, 4.2), QColor(255, 225, 110), decay=0.032))
                return True

        for sm in self.snowmen:
            th = (sm.r_bot + sm.r_mid + sm.r_top) * 1.8
            if abs(nx - sm.x) < sm.r_bot + 10.0 and (sm.base_y - th) <= ny <= sm.base_y:
                sm.wobble_vel += 95.0 if nx < sm.x else -95.0
                return True
        return False

    def _spawn_snowman_from_stack(self, bot: Snowball, mid: Snowball, top: Snowball) -> None:
        radii = sorted([bot.radius, mid.radius, top.radius], reverse=True)
        r_bot = max(17.0, min(25.0, radii[0]))
        r_mid = max(13.0, min(19.0, min(radii[1], r_bot * 0.82)))
        r_top = max(10.0, min(15.0, min(radii[2], r_mid * 0.80)))
        sm = Snowman(
            x=max(r_bot + 10.0, min(self.w - r_bot - 10.0, bot.x)),
            base_y=bot.y + bot.radius,
            r_bot=r_bot,
            r_mid=r_mid,
            r_top=r_top,
            hat_type=random.choice(["tophat", "beanie", "santa", "bucket", "earmuffs"]),
            hat_color=random.choice([QColor(38, 42, 54), QColor(198, 42, 48), QColor(42, 115, 185), QColor(46, 132, 78), QColor(136, 62, 168)]),
            scarf_color=random.choice([QColor(210, 44, 52), QColor(46, 142, 92), QColor(52, 130, 210), QColor(235, 148, 36), QColor(168, 66, 178)]),
            scarf_accent=random.choice([QColor(255, 240, 170), QColor(255, 255, 255), QColor(255, 196, 85)]),
            nose_type=random.choice(["carrot", "carrot", "carrot", "button"]),
            accessory=random.choice(["rosy", "glasses", "pipe", "none"]),
            button_color=random.choice([QColor(35, 38, 46), QColor(195, 42, 52), QColor(40, 115, 175)]),
            has_broom=random.random() < 0.55,
            anchor_wid=bot.anchor_wid,
            rel_x=bot.rel_x,
        )
        self.snowmen.append(sm)
        if len(self.snowmen) > 8:
            self.snowmen.pop(0)
        rem = {bot.bid, mid.bid, top.bid}
        self.snowballs = [b for b in self.snowballs if b.bid not in rem]
        for _ in range(28):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(1.4, 4.6)
            self.sparkles.append(Sparkle(sm.x + random.uniform(-12, 12), sm.base_y - r_bot - r_mid, math.cos(ang) * spd, math.sin(ang) * spd - 1.2, random.uniform(2.5, 5.0), random.choice([QColor(255, 230, 100), QColor(120, 220, 255), QColor(255, 110, 130), QColor(255, 255, 255)]), decay=0.022))

    def _update_snowballs(self, step: float, nx: float, ny: float, lbtn: bool, just_pressed: bool, just_released: bool) -> None:
        if not self.settings["snowball_enabled"]:
            self.active_ball = None
            return

        if just_pressed and self.active_ball is None:
            stacked_parents = {b.stacked_on_id for b in self.snowballs if b.stacked_on_id is not None}
            for b in reversed(self.snowballs):
                if b.mode == "RESTING" and b.bid not in stacked_parents:
                    if math.hypot(nx - b.x, ny - b.y) <= b.radius + 14.0:
                        b.mode, b.anchor_wid, b.stacked_on_id, b.missing_ticks = "CARRIED", None, None, 0
                        self.active_ball = b
                        break

            if self.active_ball is None:
                for wid, l, t, r, _b in self.windows_z_order:
                    if (l + 4.0) <= nx <= (r - 4.0) and (t - 28.0) <= ny <= (t + 9.0):
                        st = self.window_snow.get(wid)
                        if st and st.sample_height(nx) >= 1.2:
                            st.scoop(nx, 2.2)
                            ball = Snowball(self.next_ball_id, nx, t - 8.5, 8.5, mode="ROLLING", anchor_wid=wid, rel_x=nx - l)
                            self.next_ball_id += 1
                            self.snowballs.append(ball)
                            if len(self.snowballs) > 18:
                                self.snowballs.pop(0)
                            self.active_ball = ball
                        break

            if self.active_ball is None and abs(ny - self.ground_y) <= 24.0:
                idx = int(nx // self.ground_bin_w)
                if 0 <= idx < len(self.ground_bins) and self.ground_bins[idx] >= 1.6:
                    self.ground_bins[idx] = max(0.0, self.ground_bins[idx] - 2.0)
                    ball = Snowball(self.next_ball_id, nx, self.ground_y - 8.5, 8.5, mode="ROLLING")
                    self.next_ball_id += 1
                    self.snowballs.append(ball)
                    if len(self.snowballs) > 18:
                        self.snowballs.pop(0)
                    self.active_ball = ball

        if self.active_ball is not None and lbtn:
            b = self.active_ball
            if b.mode == "ROLLING":
                if b.anchor_wid is not None:
                    st = self.window_snow.get(b.anchor_wid)
                    if st is None or ny < st.top - 36.0 or ny > st.top + 36.0 or nx < st.left - 16.0 or nx > st.right + 16.0:
                        b.mode, b.anchor_wid = "CARRIED", None
                    else:
                        new_x = max(st.left + 8.0, min(st.right - 8.0, nx))
                        dx_r = new_x - b.x
                        b.x, b.rel_x = new_x, new_x - st.left
                        b.angle += dx_r / max(6.0, b.radius)
                        if abs(dx_r) > 0.6:
                            sc = st.scoop(b.x, min(3.2, abs(dx_r) * 0.14))
                            b.radius = min(23.5, b.radius + sc * 0.18 + abs(dx_r) * 0.028)
                            if random.random() < 0.35:
                                self._spawn_shed_particle(b.x, st.top - 2.0, -dx_r * 0.25 + random.uniform(-0.8, 0.8), -random.uniform(0.5, 1.8), random.uniform(1.6, 3.0), grav=0.12)
                        b.y = st.top - b.radius
                else:
                    if ny < self.ground_y - 36.0:
                        b.mode = "CARRIED"
                    else:
                        dx_r = nx - b.x
                        b.x = max(12.0, min(self.w - 12.0, nx))
                        b.angle += dx_r / max(6.0, b.radius)
                        if abs(dx_r) > 0.6:
                            idx = int(b.x // self.ground_bin_w)
                            taken = 0.0
                            for k in range(max(0, idx - 2), min(len(self.ground_bins), idx + 3)):
                                t_amt = min(self.ground_bins[k], abs(dx_r) * 0.08)
                                self.ground_bins[k] -= t_amt
                                taken += t_amt
                            b.radius = min(23.5, b.radius + taken * 0.16 + abs(dx_r) * 0.025)
                        b.y = self.ground_y - b.radius

            if b.mode == "CARRIED":
                b.x, b.y = nx, ny
                b.vx = max(-5.0, min(5.0, self.mouse_vx * 0.32))
                b.vy = max(-4.0, min(4.0, self.mouse_vy * 0.28))

        if just_released and self.active_ball is not None:
            b = self.active_ball
            if b.mode == "ROLLING":
                b.mode, b.vx, b.vy = "RESTING", 0.0, 0.0
            else:
                b.mode = "FALLING"
            self.active_ball = None

        by_id = {b.bid: b for b in self.snowballs}
        stacked_parents = {b.stacked_on_id for b in self.snowballs if b.stacked_on_id is not None}

        for b in list(self.snowballs):
            if b.mode != "FALLING":
                continue
            b.vy = min(13.0, b.vy + 0.38 * step)
            b.vx *= 0.985
            b.x += b.vx * step
            b.y += b.vy * step
            b.angle += b.vx / max(6.0, b.radius) * step

            if b.x < b.radius:
                b.x, b.vx = b.radius, abs(b.vx) * 0.4
            elif b.x > self.w - b.radius:
                b.x, b.vx = self.w - b.radius, -abs(b.vx) * 0.4

            landed = False
            for other in self.snowballs:
                if other.bid == b.bid or other.mode != "RESTING" or other.bid in stacked_parents:
                    continue
                if abs(b.x - other.x) <= (b.radius + other.radius) * 0.92:
                    ty = other.y - other.radius - b.radius * 0.78
                    if b.vy >= 0 and (ty - 14.0) <= b.y <= (other.y + 4.0):
                        b.x, b.y, b.vx, b.vy, b.mode = other.x, ty, 0.0, 0.0, "RESTING"
                        b.stacked_on_id, b.anchor_wid, b.rel_x, b.missing_ticks = other.bid, other.anchor_wid, other.rel_x, 0
                        stacked_parents.add(other.bid)
                        landed = True
                        if other.stacked_on_id is not None:
                            bot = by_id.get(other.stacked_on_id)
                            if bot is not None and bot.mode == "RESTING":
                                self._spawn_snowman_from_stack(bot, other, b)
                                return
                        break
            if landed:
                continue

            if b.vy >= 0:
                for wid, l, t, r, _bw in self.windows_z_order:
                    if (l + 8.0) <= b.x <= (r - 8.0) and 28.0 <= t < self.ground_y - 25.0:
                        if (t - b.radius - 8.0) <= b.y <= (t - b.radius + 14.0):
                            b.y, b.vx, b.vy, b.mode, b.anchor_wid, b.rel_x, b.missing_ticks = t - b.radius, 0.0, 0.0, "RESTING", wid, b.x - l, 0
                            landed = True
                            break
            if landed:
                continue

            if b.y >= self.ground_y - b.radius:
                b.y, b.vx, b.vy, b.mode, b.anchor_wid, b.missing_ticks = self.ground_y - b.radius, 0.0, 0.0, "RESTING", None, 0

    def _try_land_on_window(self, flake: Snowflake) -> bool:
        if not self.settings["window_snow_enabled"]:
            return False
        fx, fy = flake.x, flake.y
        max_h = float(self.settings["max_pile_height"])
        for wid, l, t, r, b in self.windows_z_order:
            if l <= fx <= r and (t + 10.0) < fy <= b:
                return False
            if 28.0 <= t < self.ground_y - 25.0:
                if (l + 6.0) <= fx <= (r - 6.0) and (t - 2.0) <= fy <= (t + 7.0):
                    st = self.window_snow.get(wid)
                    if st is not None:
                        st.deposit(fx, flake.radius * 0.48, max_h=max_h)
                        return True
        return False

    def _update_mouse_interaction(self, step: float) -> None:
        nx, ny = MacHelper.get_cursor_pos(float(self.screen_geo.left()), float(self.screen_geo.top()))
        if self.mouse_x > -500:
            self.mouse_vx = nx - self.mouse_x
            self.mouse_vy = ny - self.mouse_y
        self.mouse_x, self.mouse_y = nx, ny

        lbtn = MacHelper.is_lbutton_down()
        just_pressed = lbtn and not self.prev_lbtn
        just_released = (not lbtn) and self.prev_lbtn
        self.prev_lbtn = lbtn

        clicked_char = self._try_click_characters(nx, ny) if just_pressed else False
        if not clicked_char:
            self._update_snowballs(step, nx, ny, lbtn, just_pressed, just_released)

        speed = math.hypot(self.mouse_vx, self.mouse_vy)
        if not self.settings["mouse_trail_enabled"] or speed < 4.0 or self.active_ball is not None:
            return
        for _ in range(min(4, int(speed // 11) + 1)):
            if len(self.transient_flakes) >= 340:
                break
            self.transient_flakes.append(
                Snowflake(nx + random.uniform(-10, 10), ny + random.uniform(-10, 10), self.mouse_vx * 0.14 + random.uniform(-1.1, 1.1), self.mouse_vy * 0.14 + random.uniform(0.3, 1.6), random.uniform(1.5, 3.4), random.randint(180, 245), 2, random.uniform(0, math.tau), crystal=random.random() < 0.25, transient=True, life=random.uniform(0.9, 1.6))
            )

    def _on_frame(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.004, now - self.last_tick))
        self.last_tick = now
        self.elapsed += dt
        step = dt * 60.0

        self._update_autopilot(dt)
        self.wind_x += (self.target_wind_x - self.wind_x) * 0.025 * step

        speed_mult = self.settings["snow_speed"] / 100.0
        max_ground_h = float(self.settings["max_pile_height"]) + 4.0

        self._update_mouse_interaction(step)
        mouse_speed = math.hypot(self.mouse_vx, self.mouse_vy)

        if self.settings["snowplow_enabled"] and not self.snowplow.active and self.snowplow.cooldown <= 0.0:
            if MacHelper.get_idle_seconds() >= 60.0 and max(self.ground_bins) > 1.8:
                self.snowplow.start()

        for sx, sy, svx, svy in self.snowplow.update(dt, self.ground_bins, self.ground_bin_w):
            self._spawn_shed_particle(sx, sy, svx, svy, random.uniform(1.8, 3.4), grav=0.14)

        for f in self.flakes:
            sway = math.sin(self.elapsed * (1.2 + f.layer * 0.4) + f.phase) * (0.35 + f.layer * 0.25)
            wf = 0.55 + f.layer * 0.35
            if self.settings["mouse_trail_enabled"] and mouse_speed > 2.0:
                dx, dy = f.x - self.mouse_x, f.y - self.mouse_y
                d2 = dx * dx + dy * dy
                if d2 < 6400.0:
                    push = (1.0 - math.sqrt(d2) / 80.0) * 0.35
                    f.vx += self.mouse_vx * push * 0.18
                    f.vy += self.mouse_vy * push * 0.10
            f.vx *= 0.95
            f.x += (f.vx + self.wind_x * wf + sway) * step
            f.y += f.vy * speed_mult * step

            if f.layer >= 1 and self._try_land_on_window(f):
                nf = self._spawn_flake(random_y=False)
                f.x, f.y, f.vx, f.vy = nf.x, nf.y, nf.vx, nf.vy
                continue

            if f.y >= self.ground_y - 2:
                idx = int(f.x // self.ground_bin_w)
                if 0 <= idx < len(self.ground_bins):
                    self.ground_bins[idx] = min(max_ground_h, self.ground_bins[idx] + f.radius * 0.22)
                    if idx > 0:
                        self.ground_bins[idx - 1] = min(max_ground_h, self.ground_bins[idx - 1] + f.radius * 0.1)
                    if idx + 1 < len(self.ground_bins):
                        self.ground_bins[idx + 1] = min(max_ground_h, self.ground_bins[idx + 1] + f.radius * 0.1)
                nf = self._spawn_flake(random_y=False)
                f.x, f.y, f.vx, f.vy = nf.x, nf.y, nf.vx, nf.vy
                continue

            if f.x < -70:
                f.x = self.w + 60
            elif f.x > self.w + 70:
                f.x = -60

        if int(self.elapsed * 15) % 4 == 0:
            for i in range(1, len(self.ground_bins) - 1):
                avg = (self.ground_bins[i - 1] + self.ground_bins[i] * 2.0 + self.ground_bins[i + 1]) * 0.25
                self.ground_bins[i] += (avg - self.ground_bins[i]) * 0.1

        alive_trans: list[Snowflake] = []
        for tf in self.transient_flakes:
            tf.life -= dt
            tf.vy = min(8.5, tf.vy + tf.gravity * step)
            tf.vx = tf.vx * 0.985 + self.wind_x * 0.025 * step
            tf.x += tf.vx * step
            tf.y += tf.vy * step
            if tf.life > 0 and tf.y < self.ground_y + 10:
                alive_trans.append(tf)
        self.transient_flakes = alive_trans

        for sm in self.snowmen:
            sm.spawn_anim = min(1.0, sm.spawn_anim + dt * 3.8)
            sm.wobble_vel += (-sm.wobble_angle * 28.0 - sm.wobble_vel * 5.2) * dt
            sm.wobble_angle += sm.wobble_vel * dt
            if sm.anchor_wid is None and sm.base_y < self.ground_y:
                sm.vy = min(12.0, sm.vy + 0.38 * step)
                sm.base_y = min(self.ground_y, sm.base_y + sm.vy * step)
                if sm.base_y >= self.ground_y:
                    sm.vy = 0.0
            sm.x = max(sm.r_bot + 10.0, min(self.w - sm.r_bot - 10.0, sm.x))

        sparkle_accent = QColor(self.settings["sparkle_color"])

        if self.settings["show_santa"]:
            if not self.santa_active:
                self.santa_cooldown -= dt
                if self.santa_cooldown <= 0:
                    self.summon_santa()
                    self.santa_cooldown = random.uniform(28.0, 48.0)
            else:
                self.santa_boost += (1.0 - self.santa_boost) * min(1.0, dt * 2.6)
                self.santa_dodge_vy += (-self.santa_dodge_y * 14.0 - self.santa_dodge_vy * 4.5) * dt
                self.santa_dodge_y = max(-65.0, min(65.0, self.santa_dodge_y + self.santa_dodge_vy * dt))
                for idx in (0, 1):
                    self.reindeer_dodge_v[idx] += (-self.reindeer_dodge[idx] * 22.0 - self.reindeer_dodge_v[idx] * 5.5) * dt
                    self.reindeer_dodge[idx] = max(-42.0, min(42.0, self.reindeer_dodge[idx] + self.reindeer_dodge_v[idx] * dt))

                self.santa_x += self.santa_dir * 165.0 * self.santa_boost * dt
                sy = self.santa_base_y + math.sin(self.elapsed * 2.6) * 14.0 + self.santa_dodge_y

                if random.random() < 0.75:
                    tx = self.santa_x - self.santa_dir * 68.0
                    self.sparkles.append(Sparkle(tx + random.uniform(-10, 10), sy + random.uniform(-6, 12), -self.santa_dir * random.uniform(0.5, 2.0), random.uniform(0.4, 1.8), random.uniform(2.0, 4.5), random.choice([sparkle_accent, QColor(self.settings["flake_color"]), sparkle_accent.lighter(125)]), decay=random.uniform(0.018, 0.035)))

                if not self.santa_dropped_gift and ((self.santa_dir == 1 and self.santa_x > self.w * 0.42) or (self.santa_dir == -1 and self.santa_x < self.w * 0.58)):
                    self.santa_dropped_gift = True
                    self.gifts.append(GiftBox(self.santa_x, sy + 18, self.santa_dir * 0.9, 1.6, 22.0, random.choice([sparkle_accent, QColor(215, 55, 65), QColor(65, 160, 225)]), QColor(self.settings["bed_color"]), sway_phase=random.uniform(0, math.tau)))

                if (self.santa_dir == 1 and self.santa_x > self.w + 300) or (self.santa_dir == -1 and self.santa_x < -300):
                    self.santa_active = False
        else:
            self.santa_active = False

        alive_gifts: list[GiftBox] = []
        for g in self.gifts:
            if not g.landed:
                g.vy = min(3.4, g.vy + 0.05 * step)
                g.vx *= 0.99
                g.x += (g.vx + math.sin(self.elapsed * 3.0 + g.sway_phase) * 0.6) * step
                g.y += g.vy * step
                g.angle = math.sin(self.elapsed * 3.0 + g.sway_phase) * 14.0
                if g.y >= self.ground_y - g.size * 0.5:
                    g.y, g.landed, g.angle = self.ground_y - g.size * 0.5, True, 0.0
                    for _ in range(18):
                        ang = random.uniform(-math.pi, 0)
                        spd = random.uniform(1.5, 4.8)
                        self.sparkles.append(Sparkle(g.x, g.y - 4, math.cos(ang) * spd, math.sin(ang) * spd, random.uniform(2.5, 5.0), random.choice([sparkle_accent, QColor(255, 90, 90), QColor(90, 230, 140), QColor(110, 200, 255)]), decay=0.025))
            else:
                g.life -= dt
            if g.life > 0:
                alive_gifts.append(g)
        self.gifts = alive_gifts

        alive_sparkles: list[Sparkle] = []
        for sp in self.sparkles:
            sp.x += sp.vx * step
            sp.y += sp.vy * step
            sp.vy += 0.04 * step
            sp.life -= sp.decay * step
            if sp.life > 0:
                alive_sparkles.append(sp)
        self.sparkles = alive_sparkles

        if self.settings["show_decor"]:
            bat, sx, sy = self.cat.update(dt)
            if bat:
                for _ in range(8):
                    self.sparkles.append(Sparkle(sx, sy, random.uniform(-2.0, 2.0), random.uniform(-2.8, -0.5), random.uniform(2.0, 4.0), random.choice([sparkle_accent, QColor(self.settings["light_color"]), QColor(255, 255, 255)]), decay=0.035))

        self.update()

    def _draw_crystal(self, painter: QPainter, x: float, y: float, r: float, col: QColor, alpha: int) -> None:
        c = QColor(col)
        c.setAlpha(max(0, min(255, alpha)))
        painter.setPen(QPen(c, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(3):
            ang = i * math.pi / 3.0 + self.elapsed * 0.4
            dx, dy = math.cos(ang) * r, math.sin(ang) * r
            painter.drawLine(QPointF(x - dx, y - dy), QPointF(x + dx, y + dy))

    def _draw_window_snow_piles(self, painter: QPainter) -> None:
        if not self.settings["window_snow_enabled"]:
            return
        pb = QColor(self.settings["pile_color"])
        pm, pd = pb.darker(108), pb.darker(122)
        visible_region = QRegion(self.rect())

        for wid, l, t, r, b in self.windows_z_order:
            st = self.window_snow.get(wid)
            if st and st.bins and 24.0 <= t < self.ground_y - 20.0:
                mh = max(st.bins)
                if mh > 0.6:
                    painter.save()
                    painter.setClipRegion(visible_region)
                    path = QPainterPath()
                    n = len(st.bins)
                    path.moveTo(st.left + 4, st.top + 2)
                    for i, hv in enumerate(st.bins):
                        path.lineTo(st.left + i * st.bin_w + st.bin_w * 0.5, st.top - hv)
                    path.lineTo(st.right - 4, st.top + 2)
                    for i in range(n - 1, -1, -1):
                        path.lineTo(st.left + i * st.bin_w + st.bin_w * 0.5, st.top + min(4.0, st.bins[i] * 0.25))
                    path.closeSubpath()

                    c1, c2, c3 = QColor(pb), QColor(pm), QColor(pd)
                    c1.setAlpha(245)
                    c2.setAlpha(235)
                    c3.setAlpha(215)
                    grad = QLinearGradient(0, st.top - mh, 0, st.top + 4)
                    grad.setColorAt(0.0, c1)
                    grad.setColorAt(0.75, c2)
                    grad.setColorAt(1.0, c3)
                    edge = QColor(pd)
                    edge.setAlpha(135)
                    painter.setPen(QPen(edge, 0.9))
                    painter.setBrush(grad)
                    painter.drawPath(path)
                    painter.restore()
            visible_region = visible_region.subtracted(QRegion(QRect(int(l), int(t), max(1, int(r - l)), max(1, int(b - t)))))

    def _draw_ground_snow(self, painter: QPainter) -> None:
        if max(self.ground_bins) < 0.5:
            return
        pb = QColor(self.settings["pile_color"])
        c1, c2 = QColor(pb), pb.darker(115)
        c1.setAlpha(235)
        c2.setAlpha(210)
        path = QPainterPath()
        path.moveTo(0, self.ground_y + 4)
        for i, hv in enumerate(self.ground_bins):
            path.lineTo(i * self.ground_bin_w, self.ground_y - hv)
        path.lineTo(self.w, self.ground_y + 4)
        path.closeSubpath()
        grad = QLinearGradient(0, self.ground_y - 24, 0, self.ground_y + 4)
        grad.setColorAt(0.0, c1)
        grad.setColorAt(1.0, c2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawPath(path)

    def _draw_snowballs(self, painter: QPainter) -> None:
        base = QColor(self.settings["pile_color"])
        for b in self.snowballs:
            painter.save()
            painter.translate(b.x, b.y)
            if b.mode in ("RESTING", "ROLLING"):
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 0, 0, 55))
                painter.drawEllipse(QPointF(0, b.radius - 1), b.radius * 0.92, b.radius * 0.28)
            rg = QRadialGradient(QPointF(-b.radius * 0.3, -b.radius * 0.3), b.radius * 1.35)
            rg.setColorAt(0.0, QColor(255, 255, 255, 252))
            rg.setColorAt(0.7, QColor(base.red(), base.green(), base.blue(), 245))
            rg.setColorAt(1.0, base.darker(122))
            painter.setBrush(rg)
            painter.setPen(QPen(base.darker(132), 1.0))
            painter.drawEllipse(QPointF(0, 0), b.radius, b.radius)
            painter.rotate(math.degrees(b.angle))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(200, 220, 240, 120))
            painter.drawEllipse(QPointF(b.radius * 0.35, -b.radius * 0.15), max(1.5, b.radius * 0.14), max(1.2, b.radius * 0.11))
            painter.drawEllipse(QPointF(-b.radius * 0.28, b.radius * 0.32), max(1.2, b.radius * 0.11), max(1.2, b.radius * 0.11))
            painter.restore()

    def _draw_snowmen(self, painter: QPainter) -> None:
        base = QColor(self.settings["pile_color"])
        for sm in self.snowmen:
            painter.save()
            painter.translate(sm.x, sm.base_y)
            scale_pop = 0.55 + 0.45 * min(1.0, sm.spawn_anim) + 0.08 * math.sin(min(1.0, sm.spawn_anim) * math.pi)
            painter.scale(scale_pop, scale_pop)
            painter.rotate(sm.wobble_angle)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 65))
            painter.drawEllipse(QPointF(0, -1), sm.r_bot * 1.15, sm.r_bot * 0.28)

            y_bot = -sm.r_bot
            y_mid = y_bot - sm.r_bot * 0.80 - sm.r_mid * 0.72
            y_top = y_mid - sm.r_mid * 0.80 - sm.r_top * 0.76

            painter.setPen(QPen(QColor(102, 66, 38), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-sm.r_mid * 0.85, y_mid - 2), QPointF(-sm.r_mid * 1.85, y_mid - 14))
            painter.drawLine(QPointF(-sm.r_mid * 1.55, y_mid - 10), QPointF(-sm.r_mid * 1.85, y_mid - 20))
            painter.drawLine(QPointF(sm.r_mid * 0.85, y_mid - 2), QPointF(sm.r_mid * 1.85, y_mid - 12))

            if sm.has_broom:
                bx = sm.r_mid * 1.72
                painter.setPen(QPen(QColor(126, 82, 42), 2.5))
                painter.drawLine(QPointF(bx - 2, -2), QPointF(bx + 4, y_top - 12))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(208, 165, 76))
                painter.drawPolygon(QPolygonF([QPointF(bx - 1, y_top - 12), QPointF(bx + 10, y_top - 12), QPointF(bx + 13, y_top - 26), QPointF(bx - 4, y_top - 26)]))
                painter.setPen(QPen(QColor(185, 52, 52), 2.0))
                painter.drawLine(QPointF(bx - 1, y_top - 15), QPointF(bx + 10, y_top - 15))

            for cy, rad in ((y_bot, sm.r_bot), (y_mid, sm.r_mid), (y_top, sm.r_top)):
                rg = QRadialGradient(QPointF(-rad * 0.3, cy - rad * 0.3), rad * 1.35)
                rg.setColorAt(0.0, QColor(255, 255, 255, 255))
                rg.setColorAt(0.72, QColor(base.red(), base.green(), base.blue(), 248))
                rg.setColorAt(1.0, base.darker(122))
                painter.setBrush(rg)
                painter.setPen(QPen(base.darker(132), 0.9))
                painter.drawEllipse(QPointF(0, cy), rad, rad)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sm.button_color)
            for dy in (-4.5, 1.5, 7.5):
                painter.drawEllipse(QPointF(0, y_mid + dy), 2.2, 2.2)

            neck_y = y_top + sm.r_top * 0.78
            painter.setBrush(sm.scarf_color)
            painter.drawRoundedRect(QRectF(-sm.r_top * 0.98, neck_y - 3.5, sm.r_top * 1.96, 7.2), 3.5, 3.5)
            wave = math.sin(self.elapsed * 3.5) * 3.2 + self.wind_x * 2.5
            tail = QPainterPath()
            tail.moveTo(sm.r_top * 0.45, neck_y + 2)
            tail.quadTo(sm.r_top * 0.95 + wave * 0.5, neck_y + 11, sm.r_top * 0.75 + wave, neck_y + 20)
            tail.lineTo(sm.r_top * 0.25 + wave, neck_y + 19)
            tail.quadTo(sm.r_top * 0.45 + wave * 0.4, neck_y + 10, sm.r_top * 0.1, neck_y + 2)
            tail.closeSubpath()
            painter.drawPath(tail)
            painter.setPen(QPen(sm.scarf_accent, 1.6))
            painter.drawLine(QPointF(-sm.r_top * 0.65, neck_y), QPointF(sm.r_top * 0.65, neck_y))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(28, 30, 38))
            painter.drawEllipse(QPointF(-sm.r_top * 0.34, y_top - 2.5), 1.8, 1.8)
            painter.drawEllipse(QPointF(sm.r_top * 0.34, y_top - 2.5), 1.8, 1.8)
            for sx_o, sy_o in ((-4.2, 3.0), (-2.1, 4.3), (0.0, 4.7), (2.1, 4.3), (4.2, 3.0)):
                painter.drawEllipse(QPointF(sx_o, y_top + sy_o), 1.0, 1.0)

            if sm.nose_type == "carrot":
                painter.setBrush(QColor(245, 128, 32))
                painter.drawPolygon(QPolygonF([QPointF(0, y_top - 0.5), QPointF(sm.r_top * 0.92, y_top + 1.8), QPointF(0, y_top + 3.2)]))
            else:
                painter.setBrush(QColor(215, 58, 62))
                painter.drawEllipse(QPointF(0, y_top + 1.0), 2.3, 2.3)

            if sm.accessory == "rosy":
                painter.setBrush(QColor(255, 130, 155, 135))
                painter.drawEllipse(QPointF(-sm.r_top * 0.52, y_top + 1.8), 2.8, 1.8)
                painter.drawEllipse(QPointF(sm.r_top * 0.52, y_top + 1.8), 2.8, 1.8)
            elif sm.accessory == "glasses":
                painter.setPen(QPen(QColor(42, 46, 58), 1.3))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(-sm.r_top * 0.34, y_top - 2.5), 3.6, 3.6)
                painter.drawEllipse(QPointF(sm.r_top * 0.34, y_top - 2.5), 3.6, 3.6)
                painter.drawLine(QPointF(-sm.r_top * 0.34 + 3.6, y_top - 2.5), QPointF(sm.r_top * 0.34 - 3.6, y_top - 2.5))
            elif sm.accessory == "pipe":
                painter.setPen(QPen(QColor(115, 68, 36), 1.8))
                painter.drawLine(QPointF(3.5, y_top + 4.2), QPointF(sm.r_top * 0.98, y_top + 6.5))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(95, 52, 26))
                painter.drawRoundedRect(QRectF(sm.r_top * 0.85, y_top + 2.5, 4.5, 5.2), 1.5, 1.5)

            hy = y_top - sm.r_top * 0.78
            painter.setPen(Qt.PenStyle.NoPen)
            if sm.hat_type == "tophat":
                painter.setBrush(sm.hat_color)
                painter.drawRoundedRect(QRectF(-sm.r_top * 1.15, hy - 2.0, sm.r_top * 2.3, 4.0), 2, 2)
                painter.drawRoundedRect(QRectF(-sm.r_top * 0.72, hy - 16.0, sm.r_top * 1.44, 15.0), 2, 2)
                painter.setBrush(sm.scarf_color)
                painter.drawRect(QRectF(-sm.r_top * 0.72, hy - 5.5, sm.r_top * 1.44, 3.2))
            elif sm.hat_type == "beanie":
                painter.setBrush(sm.hat_color)
                painter.drawChord(QRectF(-sm.r_top * 0.95, hy - 12.0, sm.r_top * 1.9, 24.0), 0, 180 * 16)
                painter.setBrush(sm.scarf_accent)
                painter.drawRoundedRect(QRectF(-sm.r_top * 1.0, hy - 2.5, sm.r_top * 2.0, 5.0), 2.5, 2.5)
                painter.drawEllipse(QPointF(0, hy - 13.5), 4.0, 4.0)
            elif sm.hat_type == "santa":
                painter.setBrush(QColor(210, 34, 44))
                painter.drawPolygon(QPolygonF([QPointF(-sm.r_top * 0.95, hy + 1), QPointF(sm.r_top * 0.95, hy + 1), QPointF(sm.r_top * 0.35, hy - 17)]))
                painter.setBrush(QColor(255, 255, 255))
                painter.drawRoundedRect(QRectF(-sm.r_top * 1.02, hy - 2.5, sm.r_top * 2.04, 5.0), 2.5, 2.5)
                painter.drawEllipse(QPointF(sm.r_top * 0.35, hy - 17.5), 3.6, 3.6)
            elif sm.hat_type == "bucket":
                painter.setBrush(sm.hat_color)
                painter.drawPolygon(QPolygonF([QPointF(-sm.r_top * 0.85, hy + 1), QPointF(sm.r_top * 0.85, hy + 1), QPointF(sm.r_top * 0.62, hy - 14), QPointF(-sm.r_top * 0.62, hy - 14)]))
                painter.setPen(QPen(QColor(220, 228, 240), 1.4))
                painter.drawLine(QPointF(-sm.r_top * 0.85, hy + 1), QPointF(sm.r_top * 0.85, hy + 1))
            elif sm.hat_type == "earmuffs":
                painter.setPen(QPen(sm.hat_color, 2.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawArc(QRectF(-sm.r_top * 1.05, y_top - sm.r_top * 1.15, sm.r_top * 2.1, sm.r_top * 2.1), 15 * 16, 150 * 16)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(sm.scarf_color)
                painter.drawEllipse(QPointF(-sm.r_top * 1.02, y_top - 1), 4.2, 5.2)
                painter.drawEllipse(QPointF(sm.r_top * 1.02, y_top - 1), 4.2, 5.2)
            painter.restore()

    def _draw_christmas_tree(self, painter: QPainter) -> None:
        tx, ty = self.tree_x, self.ground_y
        bt = QColor(self.settings["tree_color"])
        st = QColor(self.settings["pile_color"])
        st.setAlpha(160)
        al = QColor(self.settings["light_color"])
        mc = bool(self.settings["multicolor_lights"])

        painter.save()
        painter.translate(tx, ty)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 75))
        painter.drawEllipse(QPointF(0, -2), 75, 11)
        painter.setBrush(QColor(102, 62, 36))
        painter.drawRoundedRect(QRectF(-13, -34, 26, 34), 4, 4)

        for base_y, hw, ht, tc, bc in [
            (-26, 82, 62, bt.darker(115), bt.darker(155)),
            (-72, 68, 56, bt, bt.darker(135)),
            (-116, 52, 52, bt.lighter(112), bt.darker(120)),
            (-156, 36, 54, bt.lighter(124), bt.darker(110)),
        ]:
            poly = QPolygonF([QPointF(0, base_y - ht), QPointF(hw, base_y), QPointF(hw * 0.45, base_y + 5), QPointF(0, base_y + 2), QPointF(-hw * 0.45, base_y + 5), QPointF(-hw, base_y)])
            g = QLinearGradient(0, base_y - ht, 0, base_y + 5)
            g.setColorAt(0.0, tc)
            g.setColorAt(1.0, bc)
            painter.setBrush(g)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(poly)
            painter.setPen(QPen(st, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-hw + 4, base_y), QPointF(-hw * 0.52, base_y + 3.5))
            painter.drawLine(QPointF(hw - 4, base_y), QPointF(hw * 0.52, base_y + 3.5))

        for idx, (lx, ly, pcol, phase) in enumerate(self.tree_lights):
            col = pcol if mc else (al if idx % 2 == 0 else al.lighter(125))
            glow = 0.55 + 0.45 * math.sin(self.elapsed * 3.4 + phase)
            rg = QRadialGradient(QPointF(lx, ly), 9.5)
            cg = QColor(col)
            cg.setAlpha(int(155 * glow))
            rg.setColorAt(0.0, cg)
            rg.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(rg)
            painter.drawEllipse(QPointF(lx, ly), 9.5, 9.5)
            cc = QColor(col).lighter(135)
            cc.setAlpha(int(200 + 55 * glow))
            painter.setBrush(cc)
            painter.drawEllipse(QPointF(lx, ly), 3.2, 3.2)

        sy = -212.0
        sg = QRadialGradient(QPointF(0, sy), 22.0)
        s1, s2 = QColor(al), QColor(al)
        s1.setAlpha(175)
        s2.setAlpha(0)
        sg.setColorAt(0.0, s1)
        sg.setColorAt(1.0, s2)
        painter.setBrush(sg)
        painter.drawEllipse(QPointF(0, sy), 22, 22)
        pts = [QPointF(math.cos(-math.pi / 2 + i * math.pi / 5) * (13.0 if i % 2 == 0 else 5.5), sy + math.sin(-math.pi / 2 + i * math.pi / 5) * (13.0 if i % 2 == 0 else 5.5)) for i in range(10)]
        painter.setBrush(al)
        painter.setPen(QPen(QColor(255, 250, 215), 1.0))
        painter.drawPolygon(QPolygonF(pts))

        bed_c = QColor(self.settings["bed_color"])
        for gx, gy, gw, gh, bc, rc in [(-42, -22, 24, 22, bed_c, al), (22, -26, 28, 26, bt.lighter(120), bed_c), (-8, -18, 22, 18, al, bed_c)]:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bc)
            painter.drawRoundedRect(QRectF(gx, gy, gw, gh), 3, 3)
            painter.setBrush(rc)
            painter.drawRect(QRectF(gx + gw * 0.42, gy, gw * 0.16, gh))
            painter.drawRect(QRectF(gx, gy + gh * 0.42, gw, gh * 0.16))
        painter.restore()

    def _draw_santa_sleigh(self, painter: QPainter) -> None:
        if not self.santa_active:
            return
        sy = self.santa_base_y + math.sin(self.elapsed * 2.6) * 14.0 + self.santa_dodge_y
        painter.save()
        painter.translate(self.santa_x, sy)
        painter.scale(self.santa_dir, 1.0)
        painter.rotate(max(-12.0, min(12.0, self.santa_dodge_vy * 0.08)))

        painter.setPen(QPen(QColor(230, 195, 110, 210), 1.4))
        painter.drawLine(QPointF(8, -6), QPointF(62, -10 + self.reindeer_dodge[0]))
        painter.drawLine(QPointF(8, -6), QPointF(112, -12 + self.reindeer_dodge[1]))

        for idx, rx in enumerate([62.0, 112.0]):
            hop = math.sin(self.elapsed * 8.0 + idx * 1.4) * 5.0 + self.reindeer_dodge[idx]
            painter.save()
            painter.translate(rx, -4.0 + hop)
            dc = QColor(145, 92, 52)
            la = math.sin(self.elapsed * 10.0 + idx) * 7.0
            painter.setPen(QPen(dc, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-8, 4), QPointF(-12 - la, 15))
            painter.drawLine(QPointF(8, 4), QPointF(13 + la, 14))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dc)
            painter.drawEllipse(QPointF(0, 0), 14, 7)
            painter.drawEllipse(QPointF(14, -9), 6.5, 5)
            painter.drawPolygon(QPolygonF([QPointF(6, -3), QPointF(12, -11), QPointF(16, -6), QPointF(10, 3)]))
            painter.setPen(QPen(QColor(95, 62, 36), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(13, -13), QPointF(10, -23))
            painter.drawLine(QPointF(11, -19), QPointF(6, -21))
            painter.drawLine(QPointF(15, -13), QPointF(17, -22))
            if idx == 1:
                rg = QRadialGradient(QPointF(21, -9), 7)
                rg.setColorAt(0.0, QColor(255, 50, 50, 230))
                rg.setColorAt(1.0, QColor(255, 50, 50, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(rg)
                painter.drawEllipse(QPointF(21, -9), 7, 7)
                painter.setBrush(QColor(255, 45, 45))
                painter.drawEllipse(QPointF(20.5, -9), 2.3, 2.3)
            painter.restore()

        runner = QPainterPath()
        runner.moveTo(-64, 16)
        runner.lineTo(14, 16)
        runner.cubicTo(26, 16, 28, 6, 20, 4)
        painter.setPen(QPen(QColor(245, 202, 85), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(runner)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(168, 118, 68))
        painter.drawEllipse(QPointF(-38, -8), 15, 13)
        painter.setBrush(QColor(205, 34, 42))
        painter.drawEllipse(QPointF(-10, -8), 12, 13)
        painter.setBrush(QColor(255, 218, 185))
        painter.drawEllipse(QPointF(-8, -22), 7, 7)
        painter.setBrush(QColor(250, 250, 255))
        painter.drawEllipse(QPointF(-5, -18), 6.5, 5.5)
        painter.setBrush(QColor(215, 32, 42))
        painter.drawPolygon(QPolygonF([QPointF(-16, -25), QPointF(-2, -25), QPointF(-14, -36)]))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(QPointF(-15, -36), 3.0, 3.0)

        sleigh = QPainterPath()
        sleigh.moveTo(-58, -4)
        sleigh.lineTo(-46, 12)
        sleigh.lineTo(14, 12)
        sleigh.cubicTo(22, 12, 24, -4, 10, -6)
        sleigh.lineTo(-2, 0)
        sleigh.lineTo(-44, 0)
        sleigh.closeSubpath()
        painter.setBrush(QColor(195, 28, 38))
        painter.setPen(QPen(QColor(245, 205, 92), 1.8))
        painter.drawPath(sleigh)
        painter.restore()

    def _draw_gifts(self, painter: QPainter) -> None:
        for g in self.gifts:
            alpha = 255 if g.life > 2.0 else int(255 * max(0.0, g.life / 2.0))
            painter.save()
            painter.translate(g.x, g.y)
            painter.rotate(g.angle)
            hs = g.size * 0.5
            bc, rc = QColor(g.box_color), QColor(g.ribbon_color)
            bc.setAlpha(alpha)
            rc.setAlpha(alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bc)
            painter.drawRoundedRect(QRectF(-hs, -hs, g.size, g.size), 3, 3)
            painter.setBrush(rc)
            painter.drawRect(QRectF(-2.5, -hs, 5, g.size))
            painter.drawRect(QRectF(-hs, -2.5, g.size, 5))
            painter.drawEllipse(QPointF(-4, -hs - 2), 4, 2.5)
            painter.drawEllipse(QPointF(4, -hs - 2), 4, 2.5)
            painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        self._draw_window_snow_piles(painter)
        self._draw_ground_snow(painter)

        if self.settings["show_decor"]:
            self._draw_christmas_tree(painter)
            self.cat.draw(painter, QColor(self.settings["cat_color"]), QColor(self.settings["bed_color"]))

        self._draw_snowmen(painter)
        self._draw_snowballs(painter)
        self.snowplow.draw(painter, QColor(self.settings["pile_color"]))
        self._draw_gifts(painter)
        self._draw_santa_sleigh(painter)

        painter.setPen(Qt.PenStyle.NoPen)
        for sp in self.sparkles:
            col = QColor(sp.color)
            col.setAlpha(max(0, min(255, int(255 * sp.life))))
            painter.setBrush(col)
            painter.drawEllipse(QPointF(sp.x, sp.y), sp.size, sp.size)

        fb = QColor(self.settings["flake_color"])
        sc = self.settings["flake_scale"] / 100.0
        for f in self.flakes:
            rad = f.radius * sc
            if f.crystal:
                self._draw_crystal(painter, f.x, f.y, rad * 1.15, fb, f.alpha)
            else:
                c = QColor(fb)
                c.setAlpha(f.alpha)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(c)
                painter.drawEllipse(QPointF(f.x, f.y), rad, rad)

        for tf in self.transient_flakes:
            a = max(0, min(255, int(tf.alpha * min(1.0, tf.life))))
            rad = tf.radius * sc
            if tf.crystal:
                self._draw_crystal(painter, tf.x, tf.y, rad * 1.1, fb, a)
            else:
                c = QColor(fb)
                c.setAlpha(a)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(c)
                painter.drawEllipse(QPointF(tf.x, tf.y), rad, rad)

        painter.end()


def acquire_single_instance() -> QLocalServer | None:
    sock = QLocalSocket()
    sock.connectToServer(IPC_SERVER_NAME)
    if sock.waitForConnected(250):
        sock.write(b"SHOW_SETTINGS")
        sock.waitForBytesWritten(250)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(IPC_SERVER_NAME)
    server = QLocalServer()
    return server if server.listen(IPC_SERVER_NAME) else None


def main():
    try:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        ipc = acquire_single_instance()
        if ipc is None:
            sys.exit(0)
        overlay = WinterOverlay(ipc)
        overlay.show()
        sys.exit(app.exec())
    except Exception:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(ERROR_LOG_PATH, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
