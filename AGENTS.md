# Repository Guidelines

## Project Structure & Module Organization

- `src/fibonacci_clock/` is the application package. Follow the module mapping in [the specification](docs/spec-fibonacci-clock.md#appendix-a-implementation-mapping): `encoding.py` for the clock model, `modes.py` for selection policies, `window.py` for presentation and interaction, `controller.py` for lifecycle coordination, `settings.py` for persistence, `diagnostics.py` for bundled logging and error dialogs, and `__main__.py` for launch assembly.
- Keep pure clock logic independent of Qt and operating-system services. Keep GUI ownership and concurrency aligned with the specification.
- `tests/` contains automated tests. Keep model tests independent of a graphical session and separate native GUI acceptance from automated checks.
- `docs/` contains project specifications and supporting documentation. `docs/s-l1600-1.webp` is the physical-clock reference image; the specification owns the implementation requirements.
- `scripts/` contains macOS packaging and bundle-verification tools plus checked-in upstream licence resources. See [scripts/README.md](scripts/README.md) for commands, file responsibilities, and licence handling.
- `build/` contains generated packaging intermediates, icons, staged licences, and DMG staging content. `dist/` contains generated application bundles and disk images. Both directories are ignored; edit their inputs rather than generated files.
- `.venv/` contains the local Python environment and is a generated directory.

## Documentation and Specs

- Read [docs/spec-fibonacci-clock.md](docs/spec-fibonacci-clock.md) before implementing or changing application behaviour. It is the authoritative implementation contract.
- Keep specifications aligned with code, tests, interfaces, ownership boundaries, and actual implementation status. Update affected documentation in the same change.
- Keep [README.md](README.md) focused on project orientation, repository setup, launch, and testing. Keep this file focused on contributor and agent practices. Link to application requirements rather than duplicating them.
- Before substantially rewriting a specification, establish its readers, ownership boundaries, interface contracts, and section structure. Follow the existing specification's heading hierarchy: one `#` title, `##` main sections, and `###` subsections.
- Place each normative requirement in its owning section and reference it elsewhere. Define terminology before use and make requirements testable.
- Finish substantial specification changes with an editorial and consistency audit. Use direct positive prose; retain negative requirements where they express invalid cases or real ownership boundaries.
- Keep implementation mappings and examples synchronized with the requirements they support.

## Build, Test, and Development Commands

Run commands from the repository root:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
fibonacci-clock
python -m unittest discover -s tests
```

- Activate `.venv` before using the commands above. In automation, use `.venv/bin/python` and `.venv/bin/fibonacci-clock` explicitly.
- Declare dependencies and console entry points in `pyproject.toml`. Install the project in editable mode to provision the environment; avoid separate dependency-install lists in documentation.
- `python -m fibonacci_clock` provides the same entry point as `fibonacci-clock`.
- Use `.venv/bin/python -c "import PySide6; print(PySide6.__version__)"` to check the installed Qt binding version.
- For app/DMG work, follow [the packaging guide](scripts/README.md). Declare build dependencies in the `build` extra of `pyproject.toml`; keep packaging logic separate from application behavior.
- Keep dependency declarations and setup instructions consistent with the specification. Add tools and dependencies only when the work requires them.

## Coding Style & Naming Conventions

- Use four-space indentation and PEP 8 conventions. Use `snake_case` for functions and variables, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants.
- Keep modules and functions focused without excessive decomposition. Prefer a `_helpers.py` module when several modules genuinely share helper logic.
- Give each function and method a concise purpose docstring or comment. In longer functions, explain important invariants, non-obvious branches, and error paths.
- Prefer module-level helper functions for logic that requires no instance state; reserve private methods for behaviour tied to class invariants or internal storage.
- Place module-level helpers after the main public classes and interfaces unless another order materially improves readability.
- Document constructor parameters, non-enum data fields, and class state variables with concise end-of-line comments at their definitions. Explain purpose rather than repeating the name or type.
- No formatter or linter is configured. Keep changes consistent with surrounding code.

## Testing Guidelines

- Use standard-library `unittest`, with files named `test_*.py` and test methods named `test_*`. Use `PySide6.QtTest` for Qt interaction where useful.
- Add or update meaningful tests when encoding, selection, lifecycle, persistence, or module interfaces change. Follow the acceptance criteria in the specification.
- Use controlled time providers and temporary settings directories; isolate tests from the user's clock configuration and saved window geometry.
- Keep independent test oracles separate from the production implementation they validate.
- Offscreen Qt checks supplement native macOS validation. Record the environment and any coverage limitations when reporting GUI acceptance.
- For documentation-only changes, check links, examples, formatting, and consistency; application tests are unnecessary unless behaviour or executable examples changed.

## Commit & Pull Request Guidelines

- Write short, sentence-case commit messages ending with a period, such as “Add repository guidance.”
- Describe the concrete change and its purpose in PRs. Include validation commands and results, and link relevant issues or specification sections.
- Include screenshots when visual presentation changes.
- Preserve unrelated user edits and keep each change focused on its requested scope.

## Configuration & Data Notes

- The specification owns settings paths, formats, and recovery behaviour. Consult it before changing persistence.
- Keep virtual environments, bytecode, build artifacts, package metadata, and personal settings out of version control.
- Keep `scripts/licenses/` as versioned build inputs. Preserve upstream licence and attribution contents, record provenance, and review them when upgrading bundled dependencies. Update the source resources rather than the staged copies under `build/`.
- Use temporary locations for validation data and avoid overwriting the user's saved application settings.
