"""Whole-canvas rendering checks against independently constructed scanlines."""

from math import floor
import sys
import unittest
from PySide6.QtGui import QImage, QPainter
from fibonacci_clock.encoding import Colour
from fibonacci_clock.window import paint_pattern


class RenderingTests(unittest.TestCase):
    pass


def canvas_test(width, height, dpr):
    """Build one short whole-image check for a shape and display scale."""
    def test(self):
        """Compare every pixel, including outer edges and shared boundaries."""
        pixel_width = floor(width*dpr+0.5)
        pixel_height = floor(height*dpr+0.5)
        image = QImage(pixel_width, pixel_height, QImage.Format.Format_ARGB32)
        image.setDevicePixelRatio(dpr)
        image.fill(0xFF123456)
        painter = QPainter(image)
        try:
            paint_pattern(painter, tuple(Colour), width, height, dpr)
        finally:
            painter.end()
        white, red, blue, green, yellow, purple = [
            value.to_bytes(4, sys.byteorder) for value in
            (0xFFFFFFFF, 0xFFFF0000, 0xFF0000FF, 0xFF00FF00, 0xFFFFFF00, 0xFF800080)]
        quarter = floor(pixel_width/4+0.5)
        three_eighths = floor(pixel_width*3/8+0.5)
        half = floor(pixel_width/2+0.5)
        top_height = floor(pixel_height/4+0.5)
        half_height = floor(pixel_height/2+0.5)
        top = green*quarter + blue*(half-quarter) + purple*(pixel_width-half)
        middle = (green*quarter + white*(three_eighths-quarter)
                  + red*(half-three_eighths) + purple*(pixel_width-half))
        bottom = yellow*half + purple*(pixel_width-half)
        expected = (top*top_height + middle*(half_height-top_height)
                    + bottom*(pixel_height-half_height))
        self.assertTrue(bytes(image.constBits()) == expected,
                        f'Canvas mismatch at {width}x{height}, DPR {dpr}')
    return test


for width, height in ((650, 400), (1001, 201), (301, 901), (401, 401)):
    for dpr in (1, 1.5, 2):
        setattr(RenderingTests, f'test_canvas_{width}_{height}_{str(dpr).replace(".", "_")}',
                canvas_test(width, height, dpr))
