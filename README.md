# Fibonacci Clock

A Python desktop Fibonacci clock for macOS, displaying local time as coloured tiles in a scalable window.

The [application specification](docs/spec-fibonacci-clock.md) defines its behaviour and architecture. See [AGENTS.md](AGENTS.md) for repository layout and contributor guidance.

## Goals

- Provide a compact desktop clock with a minimal visual interface.
- Keep the Python application straightforward to run and develop locally.
- Maintain a clear specification and testable implementation.

## Quick start

Run these commands from the repository root. Use **Python 3.13** on **macOS 14 or later** with a graphical login session.

1. Create and activate the virtual environment:

   ```sh
   python3.13 -m venv .venv
   source .venv/bin/activate
   ```

2. Install the application and its dependencies in editable mode:

   ```sh
   python -m pip install -e .
   ```

3. Launch the clock:

   ```sh
   fibonacci-clock
   ```

Activate the environment with `source .venv/bin/activate` in each new shell. Dependencies and the `fibonacci-clock` command are declared in [pyproject.toml](pyproject.toml). Editable installation picks up source changes without reinstalling; rerun installation after dependency or entry-point changes.

Use `python3.13` to create the environment; the system's default `python3` may be a different version. For scripts without shell activation, use `.venv/bin/python` and `.venv/bin/fibonacci-clock` explicitly. `python -m fibonacci_clock` is an equivalent launch command.

## Using the clock

Right-click the clock and open **Clock Mode** to select **Easy Reading**, **Random**, or **Pretty**. Use **Show Seconds** to choose **None**, **Right Edge**, or **Bottom Edge**. Toggle **Show Digital Time** for a digital overlay, independently of binary seconds. Checked items show your selections, which are remembered between launches. Use **Quit** in the same menu or press Command-Q to exit.

## Environment verification

Check the interpreter and Qt binding:

```sh
python --version
python -c "import PySide6; print(PySide6.__version__)"
```

Run these checks in the activated environment. Python should be 3.13.x, and PySide6 should match the dependency declared in `pyproject.toml`. If installation fails, check that the interpreter and macOS version meet the prerequisites.

## Testing

Run the automated test suite:

```sh
python -m unittest discover -s tests
```

Tests use Python's standard-library `unittest` and PySide6's bundled Qt test tools. See the [acceptance and validation section](docs/spec-fibonacci-clock.md#8-acceptance-and-validation) for native macOS checks.

## Repository notes

- [AGENTS.md](AGENTS.md) describes repository organization, development conventions, and validation practices.
- [docs/spec-fibonacci-clock.md](docs/spec-fibonacci-clock.md) is the source of truth for application requirements.
- [docs/s-l1600-1.webp](docs/s-l1600-1.webp) is the physical-clock reference image.
- `.venv/` and generated build files are local artifacts and belong outside version control.
