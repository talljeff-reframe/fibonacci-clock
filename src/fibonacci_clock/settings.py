"""Application settings and atomic local storage, independent of Qt."""

from dataclasses import asdict, dataclass
from enum import Enum
import json
from pathlib import Path
import sys
import tempfile
import os

from . import modes

SECONDS_DISPLAYS = ('none', 'right', 'bottom')


@dataclass(frozen=True)
class Geometry:
    x: int  # Global logical left coordinate.
    y: int  # Global logical top coordinate.
    width: int  # Window width in logical pixels.
    height: int  # Window height in logical pixels.


@dataclass(frozen=True)
class AppSettings:
    geometry: Geometry  # Window position and independent dimensions.
    mode: str = modes.DEFAULT_MODE  # Stable identifier of the selected clock mode.
    seconds_display: str = 'none'  # Optional binary seconds strip placement.
    digital_time: bool = False  # Whether to paint the digital time overlay.


class LoadStatus(Enum):
    VALID = 'valid'
    MISSING = 'missing'
    UNUSABLE = 'unusable'


@dataclass(frozen=True)
class LoadResult:
    status: LoadStatus  # Whether startup needs to create or repair storage.
    settings: AppSettings | None  # Validated preferences before screen reconciliation.


def default_path() -> Path:
    """Resolve the production settings file beneath the user's home."""
    return Path.home() / '.fibonacci-clock' / 'geometry.json'


def load(path: Path) -> LoadResult:
    """Read a record or return a recoverable missing/unusable result."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError('Expected an object')
        fields = [data.get(k) for k in ('version', 'x', 'y', 'width', 'height')]
        if any(type(v) is not int for v in fields):
            raise ValueError('Expected integer fields')
        if fields[0] != 2 or fields[3] <= 0 or fields[4] <= 0:
            raise ValueError('Unsupported version or invalid dimensions')
        mode = data.get('mode', modes.DEFAULT_MODE)
        if not isinstance(mode, str) or mode not in modes.MODES:
            raise ValueError('Unknown or invalid clock mode')
        seconds_display = data.get('seconds_display', 'none')
        if not isinstance(seconds_display, str) or seconds_display not in SECONDS_DISPLAYS:
            raise ValueError('Unknown or invalid seconds display')
        digital_time = data.get('digital_time', False)
        if type(digital_time) is not bool:
            raise ValueError('Invalid digital time preference')
        return LoadResult(LoadStatus.VALID,
                          AppSettings(Geometry(*fields[1:]), mode, seconds_display, digital_time))
    except FileNotFoundError:
        return LoadResult(LoadStatus.MISSING, None)
    except (OSError, ValueError) as error:
        print(f'Cannot load settings: {error}', file=sys.stderr)
        return LoadResult(LoadStatus.UNUSABLE, None)


def save(path: Path, settings: AppSettings) -> bool:
    """Atomically replace a record, preserving the old file on failure."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'version': 2, **asdict(settings.geometry), 'mode': settings.mode,
                       'seconds_display': settings.seconds_display, 'digital_time': settings.digital_time}, stream)
            stream.write('\n')
        os.replace(temporary, path)
        return True
    except OSError as error:
        print(f'Cannot save settings: {error}', file=sys.stderr)
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass  # Cleanup failure must not turn a recoverable save into a crash.
