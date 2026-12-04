"""Build a locally signed Apple Silicon app and compressed install disk image."""

from pathlib import Path
import os
from importlib.metadata import distribution
import platform
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    """Run one required build step and stop on failure."""
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def make_icon(destination):
    """Render the reference tile colours into all macOS icon resolutions."""
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtCore import QRectF
    from fibonacci_clock.window import paint_pattern
    from fibonacci_clock.encoding import Colour
    iconset = destination / 'Clock.iconset'
    iconset.mkdir(exist_ok=True)
    pattern = tuple(Colour(c) for c in (5, 3, 0, 2, 4, 1))
    for size in (16, 32, 128, 256, 512):
        for factor in (1, 2):
            pixels = size * factor
            image = QImage(pixels, pixels, QImage.Format.Format_ARGB32)
            image.fill(0)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor('white'))
            painter.setPen(QColor('white'))
            painter.drawRoundedRect(QRectF(pixels*.05, pixels*.05, pixels*.9, pixels*.9), pixels*.12, pixels*.12)
            painter.translate(pixels*.1, pixels*.24)
            paint_pattern(painter, pattern, pixels*.8, pixels*.52, 1)
            painter.end()
            suffix = '@2x' if factor == 2 else ''
            image.save(str(iconset / f'icon_{size}x{size}{suffix}.png'))
    run('iconutil', '-c', 'icns', iconset, '-o', destination / 'Clock.icns')


def main():
    """Assemble the bundle, verify signing, and stage a drag-install DMG."""
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise SystemExit('Build on an Apple Silicon Mac using Python 3.13.')
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version']
    work = ROOT / 'build' / 'macos'
    work.mkdir(parents=True, exist_ok=True)
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(work / 'cache')
    make_icon(work)
    notices = work / 'Licenses'
    shutil.copytree(ROOT / 'scripts' / 'licenses', notices, dirs_exist_ok=True)
    shutil.copy2(ROOT / 'LICENSE', notices / 'Fibonacci-Clock-MIT.txt')
    # Python's own licence is supplied with the build interpreter.
    python_licenses = [base / name for base in (Path(sys.base_prefix), *Path(sys.base_prefix).parents)
                       for name in ('LICENSE.txt', 'LICENSE')]
    python_license = next((path for path in python_licenses if path.is_file()), None)
    if python_license is None:
        raise SystemExit('Cannot locate the build interpreter licence.')
    shutil.copy2(python_license, notices / 'Python.txt')
    package = distribution('pyinstaller')
    for file in package.files:
        if 'license' in str(file).lower() or 'copying' in str(file).lower():
            source = Path(package.locate_file(file))
            if source.is_file():
                target = notices / 'PyInstaller' / str(file)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    spec = work / 'clock.spec'
    spec.write_text(f'''from pathlib import Path
root = Path({str(ROOT)!r})
a = Analysis([str(root/'scripts/app_entry.py')], pathex=[str(root/'src')],
             datas=[({str(notices)!r}, 'Licenses')], excludes=['PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtNetwork', 'PySide6.QtOpenGL', 'PySide6.QtDBus'])
# Keep only the native platform/style plugins and their Qt dependencies.
def required(entry):
    name = entry[0]
    if '/plugins/' in name:
        return name.endswith(('/platforms/libqcocoa.dylib', '/styles/libqmacstyle.dylib'))
    for part in Path(name).parts:
        if part.startswith('Qt') and part != 'Qt':
            if part.split('.')[0] not in ('QtCore', 'QtGui', 'QtWidgets', 'QtDBus'):
                return False
    return True
a.binaries = [entry for entry in a.binaries if required(entry)]
a.datas = [entry for entry in a.datas if required(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Fibonacci Clock',
          console=False, target_arch='arm64', codesign_identity=None)
coll = COLLECT(exe, a.binaries, a.datas, name='Fibonacci Clock')
app = BUNDLE(coll, name='Fibonacci Clock.app', icon={str(work/'Clock.icns')!r},
             bundle_identifier='io.github.talljeff-reframe.fibonacci-clock',
             info_plist={{'CFBundleShortVersionString': {version!r}, 'CFBundleVersion': {version!r},
                         'LSMinimumSystemVersion': '14.0', 'NSHighResolutionCapable': True}})
''')
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--workpath', work / 'pyinstaller',
        '--distpath', ROOT / 'dist', spec)
    app = ROOT / 'dist' / 'Fibonacci Clock.app'
    run('codesign', '--verify', '--deep', '--strict', app)
    # Restrict replacement to this script's generated staging directory.
    stage = work / 'dmg-stage'
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    run('ditto', app, stage / app.name)
    (stage / 'Applications').symlink_to('/Applications')
    dmg = ROOT / 'dist' / f'Fibonacci-Clock-{version}-arm64.dmg'
    run('hdiutil', 'create', '-volname', 'Fibonacci Clock', '-srcfolder', stage,
        '-ov', '-format', 'UDZO', dmg)
    print(f'Built {dmg} ({dmg.stat().st_size / 1024**2:.1f} MiB)')


if __name__ == '__main__':
    main()
