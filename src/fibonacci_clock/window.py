"""Tile rendering, desktop interaction, and pure geometry policy."""

from dataclasses import dataclass
from math import floor
from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QAction, QActionGroup, QKeySequence, QFontDatabase, QFontMetricsF, QFont
from PySide6.QtWidgets import QWidget, QMenu, QApplication
from .settings import Geometry

TILES = (
    (1/4, 1/4, 1/8, 1/4),
    (3/8, 1/4, 1/8, 1/4),
    (1/4, 0, 1/4, 1/4),
    (0, 0, 1/4, 1/2),
    (0, 1/2, 1/2, 1/2),
    (1/2, 0, 1/2, 1),
)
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
    mode_requested = Signal(str)
    seconds_requested = Signal(str)
    digital_requested = Signal(bool)
    painted = Signal(object)

    def __init__(self, pattern,  # Initial complete colour assignment.
                 geometry: Geometry,  # Reconciled startup position and dimensions.
                 mode_choices,  # Ordered pairs of mode identifiers and labels.
                 active_mode: str):  # Controller-selected mode identifier.
        """Create an undecorated clock with invisible interaction regions."""
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.pattern = pattern  # Complete pattern consumed by each paint event.
        self.second = 0  # Second belonging to the published minute pattern.
        self.seconds_display = 'none'  # Controller-owned seconds layout.
        self.display_time = None  # Coherent ClockTime supplied by the controller.
        self.digital_time = False  # Whether to paint the optional overlay.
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
        self.context_menu = QMenu(self)  # Persistent menu reflecting active preferences.
        mode_menu = self.context_menu.addMenu('Clock Mode')
        self.mode_group = QActionGroup(self)  # Exactly one checked clock-mode action.
        self.mode_group.setExclusive(True)
        self.mode_actions = {}  # Identifier-to-action mapping for controller synchronization.
        for identifier, label in mode_choices:
            choice = mode_menu.addAction(label)
            choice.setCheckable(True)
            choice.setData(identifier)
            self.mode_group.addAction(choice)
            self.mode_actions[identifier] = choice
        self.mode_group.triggered.connect(lambda choice: self.mode_requested.emit(choice.data()))
        self.set_mode(active_mode)
        seconds_menu = self.context_menu.addMenu('Show Seconds')
        self.seconds_group = QActionGroup(self)  # Exclusive seconds layout indicator.
        self.seconds_group.setExclusive(True)
        self.seconds_actions = {}  # Layout identifiers mapped to menu actions.
        for identifier, label in (('none', 'None'), ('right', 'Right Edge'), ('bottom', 'Bottom Edge')):
            choice = seconds_menu.addAction(label)
            choice.setCheckable(True)
            choice.setData(identifier)
            self.seconds_group.addAction(choice)
            self.seconds_actions[identifier] = choice
        self.seconds_actions['none'].setChecked(True)
        self.seconds_group.triggered.connect(lambda choice: self.seconds_requested.emit(choice.data()))
        self.digital_action = self.context_menu.addAction('Show Digital Time')  # Independent overlay toggle.
        self.digital_action.setCheckable(True)
        self.digital_action.triggered.connect(lambda checked: self.digital_requested.emit(checked))
        self.context_menu.addSeparator()
        self.context_menu.addAction(action)

    def set_mode(self, mode):
        """Synchronize the exclusive indicator with controller-owned state."""
        self.mode_actions[mode].setChecked(True)

    def apply_geometry(self, geometry):
        """Apply independent logical position and dimensions."""
        self.setGeometry(geometry.x, geometry.y, geometry.width, geometry.height)

    def record(self):
        """Snapshot live geometry for reconciliation or persistence."""
        return Geometry(self.x(), self.y(), self.width(), self.height())

    def set_pattern(self, pattern):
        """Publish all six colours before requesting a repaint."""
        self.pattern = pattern
        self.update()

    def set_display(self, pattern, second, seconds_display, time, digital_time):
        """Publish a coherent minute, second, and layout before repainting."""
        self.pattern, self.second, self.seconds_display = pattern, second, seconds_display
        self.display_time, self.digital_time = time, digital_time
        self.digital_action.setChecked(digital_time)
        self.seconds_actions[seconds_display].setChecked(True)
        self.update()

    def paintEvent(self, event):
        """Paint the coherent display with shared, crisp black borders."""
        painter = QPainter(self)
        try:
            paint_pattern(painter, self.pattern, self.width(), self.height(),
                          self.devicePixelRatioF(), self.second, self.seconds_display)
            if self.digital_time:
                paint_digital_time(painter, self.display_time, self.second,
                                   self.width(), self.height(), self.devicePixelRatioF(),
                                   self.seconds_display)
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
                                               geometry.width, geometry.height), screens)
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
        """Offer display preferences and Quit using native menu actions."""
        self.context_menu.exec(event.globalPos())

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
    areas = [max(0, min(geometry.x+geometry.width, s.x+s.width)-max(geometry.x,s.x)) *
             max(0, min(geometry.y+geometry.height, s.y+s.height)-max(geometry.y,s.y)) for s in screens]
    winners = [s for s, area in zip(screens, areas) if area == max(areas)]
    if len(winners) == 1 and max(areas):
        return winners[0]
    if resize:
        cx, cy = geometry.x+geometry.width/2, geometry.y+geometry.height/2
        for s in winners:
            if s.x <= cx < s.x+s.width and s.y <= cy < s.y+s.height:
                return s
    return next((s for s in screens if s.primary), screens[0])


def clamp_dimensions(width, height, screen):
    """Constrain each axis independently to its minimum and available space."""
    if screen.width < 1 or screen.height < 1:
        raise RuntimeError('Screen has no available canvas')
    return (max(min(260, screen.width), min(screen.width, width)),
            max(min(160, screen.height), min(screen.height, height)))


def reconcile(geometry, screens):
    """Fit saved or default geometry entirely inside the selected screen."""
    if not screens:
        raise RuntimeError('No desktop screen available')
    screen = (choose_screen(geometry, screens) if geometry else
              next((s for s in screens if s.primary), screens[0]))
    width, height = clamp_dimensions(geometry.width if geometry else 650,
                                     geometry.height if geometry else 400, screen)
    x = geometry.x if geometry else floor(screen.x+(screen.width-width)/2+0.5)
    y = geometry.y if geometry else floor(screen.y+(screen.height-height)/2+0.5)
    return Geometry(max(screen.x, min(x, screen.x+screen.width-width)),
                    max(screen.y, min(y, screen.y+screen.height-height)), width, height)


def resize_geometry(original, region, dx, dy, screen):
    """Resize the dragged axes independently, anchoring the opposite edges."""
    width = original.width
    height = original.height
    if 'l' in region or 'r' in region:
        width += -dx if 'l' in region else dx
    if 't' in region or 'b' in region:
        height += -dy if 't' in region else dy
    width, height = clamp_dimensions(floor(width+0.5), floor(height+0.5), screen)
    x = original.x + original.width - width if 'l' in region else original.x
    y = original.y + original.height - height if 't' in region else original.y
    return Geometry(x, y, width, height)


def visible_move(geometry, screens):
    """Keep at least a small draggable portion on a connected screen."""
    options = [Geometry(max(s.x-geometry.width+32, min(geometry.x,s.x+s.width-32)),
                        max(s.y-geometry.height+32, min(geometry.y,s.y+s.height-32)), geometry.width, geometry.height)
               for s in screens]
    return min(options, key=lambda g: (g.x-geometry.x)**2+(g.y-geometry.y)**2)


def hit_region(x, y, width, height):
    """Identify invisible resize edges, with corners taking precedence."""
    return ('l' if x < 8 else 'r' if x >= width-8 else '') + ('t' if y < 8 else 'b' if y >= height-8 else '')


def tile_rectangles(width, height, dpr):
    """Partition the rounded device canvas using shared normalized boundaries."""
    pixel_width = floor(width * dpr + 0.5)
    pixel_height = floor(height * dpr + 0.5)
    rectangles = []
    for x, y, w, h in TILES:
        left = floor(x * pixel_width + 0.5)
        top = floor(y * pixel_height + 0.5)
        right = floor((x+w) * pixel_width + 0.5)
        bottom = floor((y+h) * pixel_height + 0.5)
        rectangles.append((left, top, right, bottom))
    return tuple(rectangles)


def paint_pattern(painter, pattern, width, height, dpr, second=0, seconds_display='none'):
    """Fill the canvas, then overlay crisp, shared black tile outlines."""
    rectangles = display_rectangles(width, height, dpr, seconds_display)
    colours = [PALETTE[colour] for colour in pattern]
    if seconds_display != 'none':
        colours.extend('#000000' if second & (1 << bit) else '#FFFFFF'
                       for bit in range(5, -1, -1))
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for (left, top, right, bottom), colour in zip(rectangles, colours):
            painter.fillRect(QRectF(left/dpr, top/dpr, (right-left)/dpr,
                                    (bottom-top)/dpr), QColor(colour))

        # Work in physical pixels so fractional display scales cannot blur strokes.
        painter.scale(1/dpr, 1/dpr)
        stroke = max(1, floor(dpr + 0.5))
        pen = QPen(QColor('#000000'))
        pen.setWidthF(stroke)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pixel_width = floor(width*dpr + 0.5)
        pixel_height = floor(height*dpr + 0.5)
        for left, top, right, bottom in rectangles:
            x1 = outline_coordinate(left, pixel_width, stroke)
            x2 = outline_coordinate(right, pixel_width, stroke)
            y1 = outline_coordinate(top, pixel_height, stroke)
            y2 = outline_coordinate(bottom, pixel_height, stroke)
            painter.drawRect(QRectF(x1, y1, x2-x1, y2-y1))
    finally:
        painter.restore()


def outline_coordinate(boundary, extent, stroke):
    """Align shared stroke centres and keep exterior strokes inside the canvas."""
    centre = boundary + (stroke % 2) / 2
    return max(stroke/2, min(extent-stroke/2, centre))


def display_rectangles(width, height, dpr, seconds_display):
    """Partition Fibonacci and binary cells within one physical-pixel canvas."""
    pixel_width = floor(width*dpr + 0.5)
    pixel_height = floor(height*dpr + 0.5)
    area_width = floor(pixel_width*15/16 + 0.5) if seconds_display == 'right' else pixel_width
    area_height = floor(pixel_height*15/16 + 0.5) if seconds_display == 'bottom' else pixel_height
    rectangles = list(tile_rectangles(area_width, area_height, 1))
    if seconds_display == 'right':
        boundaries = [floor(i*pixel_height/6 + 0.5) for i in range(7)]
        rectangles.extend((area_width, a, pixel_width, b)
                          for a, b in zip(boundaries, boundaries[1:]))
    elif seconds_display == 'bottom':
        boundaries = [floor(i*pixel_width/6 + 0.5) for i in range(7)]
        rectangles.extend((a, area_height, b, pixel_height)
                          for a, b in zip(boundaries, boundaries[1:]))
    return tuple(rectangles)


def digital_text(time, second):
    """Format a coherent twelve-hour sample with fixed leading zeros."""
    return f'{time.hour:02d}:{time.minute:02d}:{second:02d}'


def digital_geometry(width, height, dpr, seconds_display):
    """Size a stable text box inside the rounded Fibonacci area."""
    rectangles = display_rectangles(width, height, dpr, seconds_display)
    area_width = max(r[2] for r in rectangles[:6]) / dpr
    area_height = max(r[3] for r in rectangles[:6]) / dpr
    scale = min(width / 650, height / 400)
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPixelSize(max(1, floor(24 * scale + 0.5)))
    metrics = QFontMetricsF(font)
    # Reserve the widest digit advance so the box never moves as time advances.
    text_width = 6 * max(metrics.horizontalAdvance(str(i)) for i in range(10))
    text_width += 2 * metrics.horizontalAdvance(':')
    box_width = min(area_width, text_width + 20 * scale)
    box_height = min(area_height, metrics.height() + 12 * scale)
    left = max(0, area_width - 12 * scale - box_width)
    top = min(12 * scale, max(0, area_height - box_height))
    return QRectF(left, top, box_width, box_height), font


def paint_digital_time(painter, time, second, width, height, dpr, seconds_display):
    """Overlay centred white text on an opaque black rectangle."""
    rect, font = digital_geometry(width, height, dpr, seconds_display)
    painter.save()
    try:
        painter.fillRect(rect, QColor('#000000'))
        painter.setFont(font)
        painter.setPen(QColor('#FFFFFF'))
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, digital_text(time, second))
    finally:
        painter.restore()
