"""Mount and smoke-test the generated app using isolated temporary preferences."""
from pathlib import Path
import json, os, signal, subprocess, tempfile, time, plistlib, tomllib

def main():
    """Check a copied app independently of the checkout and real preferences."""
    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root / 'pyproject.toml').read_text())['project']['version']
    dmg = root / f'dist/Fibonacci-Clock-{version}-arm64.dmg'
    with tempfile.TemporaryDirectory(prefix='clock-bundle-') as directory:
        base = Path(directory)
        mount = base / 'mounted'
        mount.mkdir()
        subprocess.run(['hdiutil', 'attach', '-nobrowse', '-readonly', '-mountpoint', str(mount), str(dmg)], check=True)
        try:
            app = base / 'Fibonacci Clock.app'
            subprocess.run(['ditto', str(mount / app.name), str(app)], check=True)
        finally:
            subprocess.run(['hdiutil', 'detach', str(mount)], check=True)
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)
        info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        assert info['CFBundleShortVersionString'] == version
        assert (app / 'Contents/Resources/Licenses/Python.txt').exists()
        executable = app / 'Contents/MacOS/Fibonacci Clock'
        env = {'HOME': str(base), 'PATH': '/usr/bin:/bin', 'TMPDIR': str(base)}
        help_result = subprocess.run([str(executable), '--help'], cwd=base, env=env, capture_output=True, text=True, timeout=10)
        assert help_result.returncode == 0
        for mode, layout in [('easy_reading', 'none'), ('random', 'bottom'), ('pretty', 'right')]:
            home = base / mode
            config = home / '.fibonacci-clock/geometry.json'
            config.parent.mkdir(parents=True)
            record = {'version': 2, 'x': 100, 'y': 100, 'width': 401, 'height': 301, 'mode': mode, 'seconds_display': layout, 'digital_time': True}
            config.write_text(json.dumps(record))
            launched = subprocess.Popen(['/usr/bin/open', '-n', '-W', '--env', 'HOME=' + str(home), '--env', 'PATH=/usr/bin:/bin', str(app)], cwd=base, env=env)
            pid = None
            try:
                for _ in range(50):
                    listing = subprocess.check_output(['ps', '-axo', 'pid=,command='], text=True)
                    matches = [line.strip().split(None, 1) for line in listing.splitlines() if str(executable) in line]
                    if matches:
                        pid = int(matches[0][0])
                        break
                    time.sleep(0.1)
                assert pid is not None, 'Finder launch failed'
                time.sleep(1.5)
                os.kill(pid, signal.SIGINT)
                launched.wait(timeout=10)
                assert json.loads(config.read_text()) == record
                assert (home / '.fibonacci-clock/app.log').exists()
                print('Finder launch, isolated preferences, restore and orderly quit:', mode, layout)
            finally:
                if launched.poll() is None:
                    if pid:
                        os.kill(pid, signal.SIGTERM)
                    launched.wait(timeout=5)
        print('Copied DMG app runs with clean environment outside repository.')
if __name__ == '__main__':
    main()
