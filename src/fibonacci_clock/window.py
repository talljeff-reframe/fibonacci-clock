"""Tile rendering, desktop interaction, and pure geometry policy."""

from dataclasses import dataclass
from math import floor
from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QPainter, QAction, QKeySequence
from PySide6.QtWidgets import QWidget, QMenu, QApplication
from .settings import Geometry

TILES = ((3, 2, 1), (4, 2, 1), (3, 0, 2), (0, 0, 3), (0, 3, 5), (5, 0, 8))
PALETTE = ('#FFFFFF', '#FF0000', '#0000FF', '#00FF00', '#FFFF00', '#800080')


@dataclass(frozen=True)
class Screen:
    x: int  # Available rectangle left coordinate.
    y: int  # Available rectangle top coordinate.
    width: int  # Available logical width.
    height: int  # Available logical height.
    primary: bool = False  # Stable fallback when intersection is absent or tied.


class ClockWindow(QWidget):
    quit_requested = Signal()
    painted = Signal(object)

    def __init__(self, pattern,  # Initial complete colour assignment.
                 geometry: Geometry):  # Reconciled startup position and scale.
        """Create an undecorated clock with invisible interaction regions."""
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.pattern = pattern  # Complete pattern consumed by each paint event.
        self._drag = None  # Original pointer, geometry, region, and screen snapshot.
        self._allow_close = False  # Controller has finished orderly shutdown.
        self.setWindowTitle('Fibonacci Clock')
        self.setMouseTracking(True)
        self.apply_geometry(geometry)
        action = QAction('Quit', self)
        action.setShortcut(QKeySequence.StandardKey.Quit)
        action.setMenuRole(QAction.MenuRole.QuitRole)
        action.triggered.connect(self.quit_requested.emit)
        self.addAction(action)

    def apply_geometry(self, geometry):
        """Apply logical coordinates and an integral layout scale."""
        self.setGeometry(geometry.x, geometry.y, 13 * geometry.scale, 8 * geometry.scale)

    def record(self):
        """Snapshot live geometry for reconciliation or persistence."""
        return Geometry(self.x(), self.y(), max(1, self.width() // 13))

    def set_pattern(self, pattern):
        """Publish all six colours before requesting a repaint."""
        self.pattern = pattern
        self.update()

    def paintEvent(self, event):
        """Fill shared device-pixel boundaries without strokes or gaps."""
        painter = QPainter(self)
        try:
            dpr = self.devicePixelRatioF()
            scale = self.width() / 13
            for (x, y, side), colour in zip(TILES, self.pattern):
                left, top, right, bottom = [floor(v * scale * dpr + 0.5) / dpr
                                            for v in (x, y, x + side, y + side)]
                painter.fillRect(QRectF(left, top, right-left, bottom-top), QColor(PALETTE[colour]))
        finally:
            painter.end()
        self.painted.emit(self.pattern)

    def mousePressEvent(self, event):
        """Start an anchored resize or native/fallback movement."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position()
        region = hit_region(point.x(), point.y(), self.width(), self.height())
        if not region and self.windowHandle().startSystemMove():
            return
        screens = screen_snapshots()
        self._drag = (event.globalPosition(), self.record(), region,
                      choose_screen(self.record(), screens, resize=True), screens)
        self.grabMouse()

    def mouseMoveEvent(self, event):
        """Apply geometry from the original drag, or update the hover cursor."""
        if self._drag:
            origin, geometry, region, screen, screens = self._drag
            delta = event.globalPosition() - origin
            if region:
                result = resize_geometry(geometry, region, delta.x(), delta.y(), screen)
            else:
                result = visible_move(Geometry(floor(geometry.x + delta.x() + 0.5),
                                               floor(geometry.y + delta.y() + 0.5),
                                               geometry.scale), screens)
            self.apply_geometry(result)
        else:
            region = hit_region(event.position().x(), event.position().y(), self.width(), self.height())
            cursor = (Qt.CursorShape.SizeFDiagCursor if region in ('lt', 'rb') else
                      Qt.CursorShape.SizeBDiagCursor if len(region) == 2 else
                      Qt.CursorShape.SizeHorCursor if region in ('l', 'r') else
                      Qt.CursorShape.SizeVerCursor if region else Qt.CursorShape.ArrowCursor)
            self.setCursor(cursor)

    def end_drag(self):
        """Discard the original anchor and release pointer capture."""
        self._drag = None
        if QWidget.mouseGrabber() is self:
            self.releaseMouse()

    def mouseReleaseEvent(self, event):
        """Finish a primary-button drag."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.end_drag()

    def event(self, event):
        """Discard drag state when capture or focus is lost."""
        from PySide6.QtCore import QEvent
        if event.type() in (QEvent.Type.UngrabMouse, QEvent.Type.WindowDeactivate):
            self.end_drag()
        return super().event(event)

    def contextMenuEvent(self, event):
        """Offer a transient quit control."""
        menu = QMenu(self)
        menu.addAction('Quit', self.quit_requested.emit)
        menu.exec(event.globalPos())

    def closeEvent(self, event):
        """Delegate ordinary close requests to the controller."""
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.quit_requested.emit()

    def finish_close(self):
        """Close after the controller has completed its shutdown policy."""
        self.end_drag()
        self._allow_close = True
        self.close()


def screen_snapshots():
    """Convert Qt screens to plain policy inputs."""
    app = QApplication.instance()
    result = []
    for screen in app.screens():
        rect = screen.availableGeometry()
        result.append(Screen(rect.x(), rect.y(), rect.width(), rect.height(), screen is app.primaryScreen()))
    return tuple(result)


def choose_screen(geometry, screens, resize=False):
    """Select by overlap, with the specified resize/restore tie rules."""
    if not screens:
        raise RuntimeError('No desktop screen available')
    areas = [max(0, min(geometry.x+13*geometry.scale, s.x+s.width)-max(geometry.x,s.x)) *
             max(0, min(geometry.y+8*geometry.scale, s.y+s.height)-max(geometry.y,s.y)) for s in screens]
    winners = [s for s, area in zip(screens, areas) if area == max(areas)]
    if len(winners) == 1 and max(areas):
        return winners[0]
    if resize:
        cx, cy = geometry.x+6.5*geometry.scale, geometry.y+4*geometry.scale
        for s in winners:
            if s.x <= cx < s.x+s.width and s.y <= cy < s.y+s.height:
                return s
    return next((s for s in screens if s.primary), screens[0])


def clamp_scale(scale, screen):
    """Respect available space, including unusually small displays."""
    maximum = min(screen.width // 13, screen.height // 8)
    if maximum < 1:
        raise RuntimeError('Screen is too small for the clock')
    return max(min(20, maximum), min(maximum, scale))


def reconcile(geometry, screens):
    """Fit saved or default geometry entirely inside the selected screen."""
    screen = choose_screen(geometry, screens) if geometry else next((s for s in screens if s.primary), screens[0])
    scale = clamp_scale(geometry.scale if geometry else 50, screen)
    x = geometry.x if geometry else floor(screen.x+(screen.width-13*scale)/2+0.5)
    y = geometry.y if geometry else floor(screen.y+(screen.height-8*scale)/2+0.5)
    return Geometry(max(screen.x, min(x, screen.x+screen.width-13*scale)),
                    max(screen.y, min(y, screen.y+screen.height-8*scale)), scale)


def resize_geometry(original, region, dx, dy, screen):
    """Project corner motion while preserving the opposite anchor."""
    u, v = (-dx if 'l' in region else dx), (-dy if 't' in region else dy)
    change = (13*u+8*v)/233 if len(region)==2 else u/13 if region in ('l','r') else v/8
    scale = clamp_scale(floor(original.scale+change+0.5), screen)
    dw, dh = 13*(scale-original.scale), 8*(scale-original.scale)
    x = original.x - (dw if 'l' in region else 0 if 'r' in region else dw/2)
    y = original.y - (dh if 't' in region else 0 if 'b' in region else dh/2)
    return Geometry(floor(x+0.5), floor(y+0.5), scale)


def visible_move(geometry, screens):
    """Keep at least a small draggable portion on a connected screen."""
    options = [Geometry(max(s.x-13*geometry.scale+32, min(geometry.x,s.x+s.width-32)),
                        max(s.y-8*geometry.scale+32, min(geometry.y,s.y+s.height-32)), geometry.scale)
               for s in screens]
    return min(options, key=lambda g: (g.x-geometry.x)**2+(g.y-geometry.y)**2)


def hit_region(x, y, width, height):
    """Identify invisible resize edges, with corners taking precedence."""
    return ('l' if x < 8 else 'r' if x >= width-8 else '') + ('t' if y < 8 else 'b' if y >= height-8 else '')
