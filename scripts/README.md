# Packaging scripts and licence resources

This directory contains the tools and checked-in resources used to build the
personal-use macOS application and DMG. The [application specification](../docs/spec-fibonacci-clock.md#71-personal-macos-bundle)
owns the packaging contract; the [repository README](../README.md#build-a-macos-application)
explains installation and use.

## Directory contents

| Path | Purpose |
| --- | --- |
| `app_entry.py` | PyInstaller entry script. Imports the application's shared `main()` function; keeps launch behavior in the application package. |
| `build_macos.py` | Generates the icon, stages licences, writes the PyInstaller configuration, builds and verifies the locally signed app, and creates the DMG. |
| `verify_macos.py` | Mounts the DMG, copies the app to a temporary location, checks its signature and metadata, and exercises launches and saved preferences with isolated settings. |
| `licenses/` | Versioned upstream licence texts, attribution records, and a project-written notice included in the app. These are build inputs, not executable code. |

## Build and verify

Run from the repository root on an Apple Silicon Mac with the project's Python
3.13 environment:

```sh
.venv/bin/python -m pip install -e '.[build]'
.venv/bin/python scripts/build_macos.py
.venv/bin/python scripts/verify_macos.py
```

The build uses the pinned PyInstaller dependency from `pyproject.toml` and macOS
`iconutil`, `codesign`, `ditto`, and `hdiutil`. Verification also uses `open` and
`ps` and requires a graphical login session. It briefly opens temporary test
windows, exercises all three clock modes with selected binary/digital display
preferences, and quits them using SIGINT. It does not install the app or modify
your saved clock preferences. These smoke checks supplement the unit tests and
manual GUI acceptance.

Generated content goes outside `scripts/`:

| Location | Contents |
| --- | --- |
| `build/macos/` | Icon images and `.icns`, staged licences, generated PyInstaller spec/cache/work files, and DMG staging directory. |
| `dist/Fibonacci Clock.app` | Self-contained, locally ad-hoc-signed Apple Silicon application. |
| `dist/Fibonacci-Clock-<version>-arm64.dmg` | Compressed disk image containing the app and an Applications shortcut. The version comes from `pyproject.toml`. |

Rebuilding replaces generated outputs. Keep `build/` and `dist/` out of version
control; make changes to the scripts or source resources instead. This workflow
produces a personal-use build, without Developer ID signing or notarization.

## Licence resources

The checked-in [notice](licenses/NOTICE.txt) records upstream source locations.
The resources were collected from the Qt and PySide release `v6.12.1`:

- `licenses/qtbase/` contains the upstream Qt licence-text collection.
- `licenses/pyside-setup/` contains the upstream PySide6/Shiboken licence-text collection.
- `licenses/qt-attributions/` preserves upstream `qt_attribution.json` records
  for Qt Core, GUI, and plugin components, including third-party software credits
  and licence references.
- `licenses/NOTICE.txt` explains what is bundled and identifies its sources.

The collections retain upstream material beyond a precisely audited subset of
this application's dependencies. A file's presence does not mean that every
component covered by that licence is included in the executable.

During each build, `build_macos.py`:

1. Copies `scripts/licenses/` into `build/macos/Licenses/`.
2. Adds the repository's MIT `LICENSE` as `Fibonacci-Clock-MIT.txt`, the build
   interpreter's licence as `Python.txt`, and installed PyInstaller licence files.
3. Passes the staged directory to PyInstaller as application data.
4. Copies the completed app into the DMG, carrying the licence resources with it.

The resulting files are accessible in Finder through **Show Package Contents**:

```text
Fibonacci Clock.app/Contents/Resources/Licenses/
```

Builds use the checked-in Qt/PySide license text file resources without downloading them again.

When upgrading dependencies, review and update these resources against the
matching upstream releases, preserve upstream text, and update the provenance in
`NOTICE.txt`. If removing or renaming licence inputs, clear the generated licence
staging directory before rebuilding: the current staging copy merges existing
files rather than deleting obsolete ones.

Including these files records notices and licence terms; it is not a complete
public-distribution compliance process. Before public release, review the actual
bundled components, corresponding-source delivery, replacement/relinking rights,
and signing/notarization requirements described in the specification.
