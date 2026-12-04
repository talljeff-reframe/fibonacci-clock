"""Whole-canvas rendering checks against independently constructed scanlines."""

from math import floor
import sys
import unittest
from PySide6.QtGui import QImage, QPainter
from fibonacci_clock.encoding import Colour
from fibonacci_clock.window import paint_pattern


class RenderingTests(unittest.TestCase):
    pass


def canvas_test(width, height, dpr, monochrome=False):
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
            paint_pattern(painter, (Colour.WHITE,)*6 if monochrome else tuple(Colour),
                          width, height, dpr)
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
        if monochrome:
            expected = white * pixel_width * pixel_height
        expected = bytearray(expected)
        black = (0xFF000000).to_bytes(4, sys.byteorder)
        thickness = max(1, floor(dpr+0.5))
        before, after = thickness//2, (thickness+1)//2
        # Independent border graph: outer frame plus five internal segments.
        bands = (
            (0, 0, pixel_width, thickness),
            (0, pixel_height-thickness, pixel_width, pixel_height),
            (0, 0, thickness, pixel_height),
            (pixel_width-thickness, 0, pixel_width, pixel_height),
            (half-before, 0, half+after, pixel_height),
            (quarter-before, 0, quarter+after, half_height),
            (three_eighths-before, top_height, three_eighths+after, half_height),
            (0, half_height-before, half, half_height+after),
            (quarter, top_height-before, half, top_height+after),
        )
        for left, top_y, right, bottom_y in bands:
            for y in range(top_y, bottom_y):
                start = (y*pixel_width+left)*4
                expected[start:start+(right-left)*4] = black*(right-left)
        self.assertTrue(bytes(image.constBits()) == expected,
                        f'Canvas mismatch at {width}x{height}, DPR {dpr}')
    return test


for width, height in ((650, 400), (1001, 201), (301, 901), (401, 401)):
    for dpr in (1, 1.5, 2):
        setattr(RenderingTests, f'test_canvas_{width}_{height}_{str(dpr).replace(".", "_")}',
                canvas_test(width, height, dpr))


for dpr in (1, 1.5, 2):
    setattr(RenderingTests, f'test_equal_colours_{str(dpr).replace(".", "_")}',
            canvas_test(403, 307, dpr, monochrome=True))
