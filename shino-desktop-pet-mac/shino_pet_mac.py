import os
import random
import sys
from enum import Enum

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget


class PetState(Enum):
    IDLE = "idle"
    WALK = "walk"
    RUN = "run"
    SIT = "sit"
    SLEEP = "sleep"
    JUMP = "jump"
    PLAY = "play"
    STRETCH = "stretch"
    CHASE_MOUSE = "chase_mouse"
    HELD = "held"
    FALLING = "falling"
    REACT = "react"


def resource_path(relative_path: str) -> str:
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


class ShinoPetWidget(QWidget):
    PET_SIZE = 76
    BUBBLE_HEIGHT = 24
    TICK_MS = 33  # ~30 FPS
    GRAVITY = 1.15

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFixedSize(self.PET_SIZE, self.PET_SIZE + self.BUBBLE_HEIGHT)

        self.animations = self._load_animations()
        self.state = PetState.IDLE
        self.frame_index = 0
        self.frame_tick = 0
        self.state_timer = 0
        self.state_duration = 60

        screen_geo = QGuiApplication.primaryScreen().availableGeometry()
        self.pos_x = float(screen_geo.left() + screen_geo.width() / 2 - self.PET_SIZE / 2)
        self.pos_y = float(screen_geo.bottom() - self.PET_SIZE)
        self.vel_x = 0.0
        self.vel_y = 0.0
        self.facing_right = True

        self.is_mouse_down = False
        self.is_dragging = False
        self.mouse_down_global = QPoint()
        self.drag_offset = QPoint()
        self.drag_sway_angle = 0.0
        self.last_drag_x = 0

        self.chase_mouse_enabled = True
        self.bubble_text = ""
        self.bubble_timer = 0

        self._setup_tray()
        self.move(int(self.pos_x), int(self.pos_y) - self.BUBBLE_HEIGHT)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(self.TICK_MS)

    def _load_animations(self) -> dict:
        base_dir = resource_path(os.path.join("assets", "frames"))
        names = ["idle", "walk", "run", "sit", "sleep", "jump", "play", "stretch", "held", "falling"]
        anims = {}
        for name in names:
            frames = []
            for i in range(8):
                path = os.path.join(base_dir, f"{name}_{i}.png")
                if os.path.exists(path):
                    pix = QPixmap(path)
                    if not pix.isNull():
                        frames.append(pix)
            if frames:
                anims[name] = frames
        if not anims:
            raise RuntimeError(f"Sprite frames not found in {base_dir}")
        return anims

    def _setup_tray(self):
        icon_pix = self.animations.get("sit", next(iter(self.animations.values())))[0]
        self.tray = QSystemTrayIcon(QIcon(icon_pix), self)
        self.tray.setToolTip("Shino Desktop Pet")

        menu = QMenu()
        title_act = QAction("Shino - Desktop Pet", self)
        title_act.setEnabled(False)
        menu.addAction(title_act)
        menu.addSeparator()

        self.chase_act = QAction("Chase Mouse: ON", self)
        self.chase_act.triggered.connect(self._toggle_chase)
        menu.addAction(self.chase_act)

        call_act = QAction("Call Shino Here", self)
        call_act.triggered.connect(self._call_here)
        menu.addAction(call_act)

        sleep_act = QAction("Take a Nap", self)
        sleep_act.triggered.connect(self._take_nap)
        menu.addAction(sleep_act)

        menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(QApplication.quit)
        menu.addAction(exit_act)

        self.tray.setContextMenu(menu)
        self.tray.show()

    def _toggle_chase(self):
        self.chase_mouse_enabled = not self.chase_mouse_enabled
        self.chase_act.setText("Chase Mouse: ON" if self.chase_mouse_enabled else "Chase Mouse: OFF")

    def _call_here(self):
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.pos_x = float(geo.left() + geo.width() / 2 - self.PET_SIZE / 2)
        self.pos_y = float(geo.bottom() - self.PET_SIZE - 120)
        self.vel_y = 0.0
        self._set_state(PetState.FALLING, 60)
        self._show_bubble("Meow!", 45)

    def _take_nap(self):
        self.vel_x = 0.0
        self._set_state(PetState.SLEEP, 240)
        self._show_bubble("Zzz...", 50)

    def _show_bubble(self, text: str, ticks: int):
        self.bubble_text = text
        self.bubble_timer = ticks

    def _set_state(self, new_state: PetState, duration_ticks: int):
        if self.state != new_state:
            self.state = new_state
            self.frame_index = 0
            self.frame_tick = 0
        self.state_timer = 0
        self.state_duration = duration_ticks

    def _current_screen_geo(self) -> QRect:
        center = QPoint(int(self.pos_x + self.PET_SIZE / 2), int(self.pos_y + self.PET_SIZE / 2))
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _ground_y(self) -> float:
        return float(self._current_screen_geo().bottom() - self.PET_SIZE)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.is_mouse_down = True
            self.is_dragging = False
            gpos = event.globalPosition().toPoint()
            self.mouse_down_global = gpos
            self.drag_offset = QPoint(gpos.x() - int(self.pos_x), gpos.y() - int(self.pos_y))
            self.last_drag_x = gpos.x()

    def mouseMoveEvent(self, event):
        if not self.is_mouse_down:
            return
        cur = event.globalPosition().toPoint()
        if not self.is_dragging:
            if abs(cur.x() - self.mouse_down_global.x()) > 4 or abs(cur.y() - self.mouse_down_global.y()) > 4:
                self.is_dragging = True
                self.vel_x = 0.0
                self.vel_y = 0.0
                self._set_state(PetState.HELD, 999999)
                self._show_bubble("Nyaa~", 30)

        if self.is_dragging:
            move_dx = cur.x() - self.last_drag_x
            self.last_drag_x = cur.x()
            self.drag_sway_angle = max(-18.0, min(18.0, self.drag_sway_angle - move_dx * 1.1))
            self.pos_x = float(cur.x() - self.drag_offset.x())
            self.pos_y = float(cur.y() - self.drag_offset.y())
            self.move(int(self.pos_x), int(self.pos_y) - self.BUBBLE_HEIGHT)
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.is_mouse_down:
            self.is_mouse_down = False
            if self.is_dragging:
                self.is_dragging = False
                self.drag_sway_angle = 0.0
                self.vel_y = 0.0
                if self.pos_y < self._ground_y() - 35:
                    self._show_bubble("WAAAH!", 45)
                self._set_state(PetState.FALLING, 200)
            else:
                if self.state == PetState.SLEEP:
                    self._show_bubble("Mmm?", 35)
                    self._set_state(PetState.SIT, 50)
                else:
                    self._show_bubble(random.choice(["Meow!", "♥", "Purr~", "Nya!"]), 40)
                    self.vel_y = -10.0
                    self._set_state(PetState.REACT, 30)

    def _on_tick(self):
        if self.bubble_timer > 0:
            self.bubble_timer -= 1

        if self.is_dragging:
            self.drag_sway_angle *= 0.85
            self._advance_anim(5)
            self.update()
            return

        bounds = self._current_screen_geo()
        ground_y = float(bounds.bottom() - self.PET_SIZE)
        self.state_timer += 1

        if self.state == PetState.HELD:
            self._set_state(PetState.FALLING, 200)
        elif self.state == PetState.FALLING:
            self.vel_y += self.GRAVITY
            self.pos_y += self.vel_y
            if self.pos_y >= ground_y:
                self.pos_y = ground_y
                self.vel_y = 0.0
                self._set_state(PetState.SIT, 45)
            self._advance_anim(3)
        elif self.state in (PetState.JUMP, PetState.REACT):
            self.pos_x += self.vel_x
            self.vel_y += self.GRAVITY
            self.pos_y += self.vel_y
            if self.pos_y >= ground_y:
                self.pos_y = ground_y
                self.vel_y = 0.0
                self.vel_x = 0.0
                self._choose_next_state()
            self._advance_anim(4)
        elif self.state in (PetState.WALK, PetState.RUN):
            self.pos_x += self.vel_x
            if self.pos_x <= bounds.left():
                self.pos_x = float(bounds.left())
                self.vel_x = abs(self.vel_x)
                self.facing_right = True
            elif self.pos_x >= bounds.right() - self.PET_SIZE:
                self.pos_x = float(bounds.right() - self.PET_SIZE)
                self.vel_x = -abs(self.vel_x)
                self.facing_right = False
            self._advance_anim(5 if self.state == PetState.WALK else 3)
            if self.state_timer >= self.state_duration:
                self._choose_next_state()
        elif self.state == PetState.CHASE_MOUSE:
            cursor = QCursor.pos()
            target_x = cursor.x() - self.PET_SIZE / 2.0
            diff_x = target_x - self.pos_x
            if abs(diff_x) > 12.0:
                speed = 5.5
                self.vel_x = speed if diff_x > 0 else -speed
                self.facing_right = diff_x > 0
                self.pos_x = max(float(bounds.left()), min(float(bounds.right() - self.PET_SIZE), self.pos_x + self.vel_x))
            else:
                if cursor.y() < self.pos_y - 20 and random.randint(0, 99) < 15:
                    self.vel_y = -14.0
                    self.vel_x = 0.0
                    self._show_bubble("!", 25)
                    self._set_state(PetState.JUMP, 60)
                    self.move(int(self.pos_x), int(self.pos_y) - self.BUBBLE_HEIGHT)
                    self.update()
                    return
            self._advance_anim(3)
            if self.state_timer >= self.state_duration:
                self.vel_x = 0.0
                self._choose_next_state()
        elif self.state == PetState.SLEEP:
            self._advance_anim(12)
            if self.state_timer >= self.state_duration:
                self._choose_next_state()
        else:
            self._advance_anim(7)
            if self.state_timer >= self.state_duration:
                self._choose_next_state()

        self.move(int(self.pos_x), int(self.pos_y) - self.BUBBLE_HEIGHT)
        self.update()

    def _anim_key(self) -> str:
        mapping = {
            PetState.WALK: "walk",
            PetState.RUN: "run",
            PetState.CHASE_MOUSE: "run",
            PetState.SIT: "sit",
            PetState.SLEEP: "sleep",
            PetState.JUMP: "jump",
            PetState.REACT: "jump",
            PetState.FALLING: "falling",
            PetState.PLAY: "play",
            PetState.STRETCH: "stretch",
            PetState.HELD: "held",
        }
        return mapping.get(self.state, "idle")

    def _advance_anim(self, ticks_per_frame: int):
        self.frame_tick += 1
        if self.frame_tick >= ticks_per_frame:
            self.frame_tick = 0
            key = self._anim_key()
            count = len(self.animations.get(key, [1]))
            self.frame_index = (self.frame_index + 1) % count

    def _choose_next_state(self):
        self.vel_x = 0.0
        roll = random.randint(0, 99)
        if self.chase_mouse_enabled and roll < 16:
            self._show_bubble("!", 25)
            self._set_state(PetState.CHASE_MOUSE, random.randint(60, 130))
        elif roll < 36:
            self.facing_right = random.choice([True, False])
            self.vel_x = 2.2 if self.facing_right else -2.2
            self._set_state(PetState.WALK, random.randint(60, 150))
        elif roll < 48:
            self.facing_right = random.choice([True, False])
            self.vel_x = 5.0 if self.facing_right else -5.0
            self._set_state(PetState.RUN, random.randint(45, 90))
        elif roll < 62:
            self._set_state(PetState.SIT, random.randint(70, 150))
        elif roll < 74:
            self._set_state(PetState.IDLE, random.randint(50, 110))
        elif roll < 84:
            self._set_state(PetState.PLAY, random.randint(50, 90))
        elif roll < 92:
            self._set_state(PetState.STRETCH, random.randint(45, 80))
        elif roll < 96:
            self.facing_right = random.choice([True, False])
            self.vel_x = 2.5 if self.facing_right else -2.5
            self.vel_y = -13.0
            self._set_state(PetState.JUMP, 60)
        else:
            self._show_bubble("Zzz...", 40)
            self._set_state(PetState.SLEEP, random.randint(120, 260))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        key = self._anim_key()
        frames = self.animations.get(key) or self.animations["idle"]
        pix = frames[self.frame_index % len(frames)]

        if not self.facing_right and self.state != PetState.HELD:
            pix = pix.transformed(QTransform().scale(-1, 1))

        painter.save()
        cx = self.PET_SIZE / 2.0
        cy = self.BUBBLE_HEIGHT + self.PET_SIZE / 2.0
        painter.translate(cx, cy)
        if self.state == PetState.HELD and abs(self.drag_sway_angle) > 0.2:
            painter.translate(0, -self.PET_SIZE * 0.35)
            painter.rotate(self.drag_sway_angle)
            painter.translate(0, self.PET_SIZE * 0.35)
        painter.drawPixmap(
            QRect(int(-self.PET_SIZE / 2), int(-self.PET_SIZE / 2), self.PET_SIZE, self.PET_SIZE),
            pix,
        )
        painter.restore()

        if self.bubble_timer > 0 and self.bubble_text:
            painter.setRenderHint(QPainter.Antialiasing, True)
            font = QFont("Helvetica Neue", 10, QFont.Bold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(self.bubble_text)
            bw = max(28, tw + 12)
            bh = 20
            bx = int((self.width() - bw) / 2)
            by = 2
            painter.setBrush(QColor(255, 255, 255, 240))
            painter.setPen(QPen(QColor(60, 40, 30, 220), 1.5))
            painter.drawRoundedRect(bx, by, bw, bh, 4, 4)
            painter.setPen(QColor(45, 30, 20))
            painter.drawText(QRect(bx, by, bw, bh), Qt.AlignCenter, self.bubble_text)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    pet = ShinoPetWidget()
    pet.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
