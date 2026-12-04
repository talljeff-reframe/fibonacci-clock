"""Independent pixel oracle for binary strips and their shared boundaries."""

from math import floor
import sys
import unittest
from PySide6.QtGui import QImage, QPainter
from fibonacci_clock.encoding import Colour
from fibonacci_clock.window import paint_pattern


def check_canvas(test, width, height, dpr, layout, second):
    """Compare a white Fibonacci canvas and seconds strip against pixel bands."""
    w, h = floor(width*dpr+0.5), floor(height*dpr+0.5)
    fw = floor(w*15/16+0.5) if layout == 'right' else w
    fh = floor(h*15/16+0.5) if layout == 'bottom' else h
    black, white = [c.to_bytes(4, sys.byteorder) for c in (0xFF000000, 0xFFFFFFFF)]
    expected = bytearray(white*w*h)
    stroke = max(1, floor(dpr+0.5))
    before, after = stroke//2, (stroke+1)//2
    qx, ex, hx = (floor(fw*f+0.5) for f in (1/4, 3/8, 1/2))
    qy, hy = floor(fh/4+0.5), floor(fh/2+0.5)
    bands = [(0,0,w,stroke), (0,h-stroke,w,h), (0,0,stroke,h), (w-stroke,0,w,h),
             (hx-before,0,hx+after,fh), (qx-before,0,qx+after,hy),
             (ex-before,qy,ex+after,hy), (0,hy-before,hx,hy+after),
             (qx,qy-before,hx,qy+after)]
    if layout == 'right':
        bands.append((fw-before,0,fw+after,h))
    else:
        bands.append((0,fh-before,w,fh+after))
    for bit in range(6):
        length = h if layout == 'right' else w
        a, b = floor(bit*length/6+0.5), floor((bit+1)*length/6+0.5)
        if second & (32 >> bit):
            bands.append((fw,a,w,b) if layout == 'right' else (a,fh,b,h))
        if bit:
            bands.append((fw,a-before,w,a+after) if layout == 'right'
                         else (a-before,fh,a+after,h))
    for left, top, right, bottom in bands:
        for y in range(top,bottom):
            index = (y*w+left)*4
            expected[index:index+(right-left)*4] = black*(right-left)
    image = QImage(w,h,QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(dpr)
    image.fill(0xFF123456)
    painter = QPainter(image)
    try:
        paint_pattern(painter, (Colour.WHITE,)*6, width,height,dpr,second,layout)
    finally:
        painter.end()
    test.assertTrue(bytes(image.constBits()) == expected,
                    f'{layout} {second}s at {width}x{height}, DPR {dpr}')


class SecondsRenderingTests(unittest.TestCase):
    def test_all_binary_values(self):
        """Verify every bit value and ordering across both complete canvases."""
        for layout in ('right','bottom'):
            for second in range(60):
                check_canvas(self,160,96,1,layout,second)


def canvas_case(width,height,dpr,layout):
    """Generate a separate fast case for one shape, scale, and layout."""
    def test(self):
        """Check every pixel including border intersections and fractional rounding."""
        check_canvas(self,width,height,dpr,layout,37)
    return test


for width,height in ((650,400),(1001,201),(301,901),(401,401)):
    for dpr in (1,1.5,2):
        for layout in ('right','bottom'):
            setattr(SecondsRenderingTests,f'test_{layout}_{width}_{height}_{dpr}',
                    canvas_case(width,height,dpr,layout))
