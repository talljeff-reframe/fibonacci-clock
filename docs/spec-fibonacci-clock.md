# Fibonacci Clock Application Specification

Status: Draft implementation contract  
Date: 2026-12-04  
Target: v1, macOS desktop application

## Abstract

Fibonacci Clock displays local time through six coloured rectangular tiles with encoding weights of 1, 1, 2, 3, 5, and 8. Colours encode hours and individual minutes. The application presents a borderless, resizable window whose tiles fill its canvas in fixed proportions. Clock modes choose valid representations: Easy Reading prioritizes readability and minimal changes, Random samples freely from all valid patterns, and Pretty favours colour variety followed by balanced tile counts. An optional binary seconds strip occupies the right or bottom edge. An independent digital overlay can show local time as HH:MM:SS. Display preferences are remembered between launches.

This document defines the application, its module contracts, and its acceptance criteria for implementers and reviewers. The repository implements the clock model, GUI, controller, persistence, shared command-line launcher, and automated tests. Native acceptance evidence and remaining coverage limitations are recorded in §8.3.

## Contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [Architecture and ownership](#2-architecture-and-ownership)
3. [Clock model and encoding](#3-clock-model-and-encoding)
4. [Presentation and window interaction](#4-presentation-and-window-interaction)
5. [Timekeeping and lifecycle](#5-timekeeping-and-lifecycle)
6. [Settings persistence](#6-settings-persistence)
7. [Environment and launch contract](#7-environment-and-launch-contract)
8. [Acceptance and validation](#8-acceptance-and-validation)

[Appendix A: Implementation mapping](#appendix-a-implementation-mapping)  
[Appendix B: References and decision record](#appendix-b-references-and-decision-record)

## 1. Purpose and scope

The application is a readable desktop clock with Fibonacci hours and minutes and optional binary seconds. Its content consists of coloured tiles, with user interaction available for moving, resizing, and quitting. The terms MUST and MUST NOT identify requirements; descriptive explanations provide rationale.

V1 targets macOS 14 or later, with Apple Silicon as the acceptance platform. It runs from a repository checkout and virtual environment or a self-contained personal-use macOS application bundle. Windows and Linux support, public installers, login startup, alarms, AM/PM indicators, timezone selectors, themes, tile labels, legends, and animations are outside v1 scope. The application has no network dependency at runtime.

The reference photograph illustrates tile placement and time decoding. Section 4 owns the proportional digital layout and palette.

## 2. Architecture and ownership

The application uses one Qt GUI thread. Its bounded encoding computation, timer processing, painting, and settings operations run on that thread; worker threads are unnecessary. The encoding module remains independent of Qt, the operating system, and wall-clock reads.

| Owner / section | Reader question | Requirements owned here | References |
| --- | --- | --- | --- |
| Encoding / §3 | Which patterns represent a time, and which one wins? | Tile identities, arithmetic, model interfaces, candidate generation, Easy Reading selection | Layout in §4 |
| Modes / §3.5 | Which policy selects the pattern? | Ordered registry, stable identifiers, selector contract, Random and Pretty selection | Encoding in §§3.1–3.3 |
| Presentation / §4 | What appears and how is the window manipulated? | Coordinates, palette, painting, dimensions, input, display preference controls, screen-aware geometry reconciliation | Pattern from §3; geometry record from §6 |
| Controller / §5 | When does the displayed time change? | Time source, startup, sampling, transitions, shutdown, fatal errors, display preference changes, restoration coordination | Selection in §3; geometry policy in §4; storage in §6 |
| Settings / §6 | What survives a launch? | Storage schema, record validation, file creation/replacement, write failures | Geometry supplied by §4 through the controller |
| Launcher / §7 | How is the application installed and run? | Interpreter/dependencies, command and exit contract | Lifecycle in §5 |
| Validation / §8 | What evidence establishes conformance? | Test scenarios and acceptance evidence | Authoritative behaviour in §§3–7 |

The module interfaces in §3 are repository-owned contracts for the controller and tests, not a separately distributed library API. Other modules expose only the internal calls needed for these responsibilities. The OS supplies local time and desktop geometry; Qt supplies event delivery, drawing, and window integration.

## 3. Clock model and encoding

### 3.1 Tile identities and colour contributions

A tile's value is its encoding weight. Section 4 defines its display area independently. A pattern assigns exactly one colour to each of six distinct tiles. Both unit tiles retain separate identities even though they have equal arithmetic weight.

The canonical tile order is `one_left`, `one_right`, `two`, `three`, `five`, `eight`, with values `(1, 1, 2, 3, 5, 8)`. All pattern tuples, comparison operations, and model tests use this order.

| Colour | Tie-break Order | Hour contribution for value v | Minute contribution for value v |
| --- | ---: | ---: | ---: |
| White | 0 | 0 | 0 |
| Red | 1 | v | 0 |
| Blue | 2 | v | 5v |
| Green | 3 | 0 | 5v |
| Yellow | 4 | 0 | v |
| Purple | 5 | 0 | −v |

Tie-break order defines the final lexicographic comparison for Easy Reading in §3.3. Patterns are compared in canonical tile order; at the first differing tile, the colour with the lower tie-break value comes first. This ordering resolves ties remaining after readability and tile-change preferences have been applied. It has no effect on time arithmetic, readability scores, or the cost of changing a tile.

Let R, G, B, Y, and P be the sums of tile values assigned the corresponding colours. Decoding MUST use `hours = R + B` and `minutes = 5 × (G + B) + Y − P`. White is inactive.

An assignment is a valid clock pattern exactly when its decoded hour is an integer from 1 through 12 and its decoded minute is an integer from 0 through 59. Decoding MUST use the arithmetic result directly, without carrying, borrowing, or applying modulo. Yellow and purple contributions are unrestricted beyond these validity conditions; both colours can occur in the same pattern.

### 3.2 Canonical Python module interface

The following block defines the interface shape of `fibonacci_clock.encoding`. Bodies are supplied by the implementation. The enum values are also the tie-break values in §3.1.

```python
from dataclasses import dataclass
from enum import IntEnum
from typing import TypeAlias


class Colour(IntEnum):
    WHITE = 0
    RED = 1
    BLUE = 2
    GREEN = 3
    YELLOW = 4
    PURPLE = 5


Pattern: TypeAlias = tuple[Colour, Colour, Colour, Colour, Colour, Colour]


@dataclass(frozen=True)
class ClockTime:
    hour: int  # Display hour, from 1 through 12.
    minute: int  # Display minute, from 0 through 59.


def decode(pattern: Pattern) -> tuple[int, int]: ...


def candidates(time: ClockTime) -> tuple[Pattern, ...]: ...


def select_pattern(
    time: ClockTime,
    previous: Pattern | None = None,
) -> Pattern: ...
```

Callers construct `ClockTime` and pass it to candidate generation or selection. Construction MUST reject non-integer values, including booleans, with `TypeError`, and integers outside the defined ranges with `ValueError`.

`decode` accepts a tuple of exactly six `Colour` members and returns raw arithmetic totals, including totals outside clock ranges. Pattern inputs to `decode` and `select_pattern` MUST reject a non-tuple or a non-`Colour` member with `TypeError`, and incorrect tuple length with `ValueError`. `previous=None` is accepted only by selection. A well-formed previous pattern need not decode to a valid time; its colours still define the comparison basis.

`candidates` MUST return every valid assignment for its input time exactly once, in lexicographic tie-break order. This enumeration order is separate from selection preference. It returns an immutable tuple. Candidate and selection functions require a `ClockTime` instance, otherwise raising `TypeError`.

### 3.3 Candidate enumeration and Easy Reading selection

The implementation MUST enumerate the 6⁶ = 46,656 possible assignments once per process, lazily on the first candidate request, and index valid assignments by decoded `ClockTime`. The index is retained for the process lifetime. Every target time MUST have at least one candidate; an empty bucket is an internal invariant failure reported as `RuntimeError`.

Easy Reading selection, exposed by `select_pattern`, evaluates complete valid patterns together, so hour choices cannot prematurely consume tiles needed for minutes. Readability favours five-minute contributions from green and blue, additive corrections from yellow, and subtraction from purple only when necessary. Hours favour red over shared blue contributions, subject to those minute-reading preferences.

For candidate c, let P(c), Y(c), and B(c) be the sums of values assigned purple, yellow, and blue respectively. These measure arithmetic contributions, not tile counts or areas. For previous pattern p, let D(c, p) be the number of tile indices i for which `c[i] != p[i]`; with no previous pattern, define D as zero for every candidate.

Selection MUST minimize the following tuple lexicographically, in this exact priority order:

1. **P(c): purple subtraction.** Prefer a pattern without purple whenever one exists; otherwise minimize the number of minutes subtracted.
2. **Y(c): yellow addition.** Among patterns with the minimum purple total, minimize additive correction, maximizing the portion of minutes built from green and blue.
3. **B(c): shared hour contribution.** Among patterns tied above, minimize blue's hour contribution, maximizing red's contribution to the fixed hour total.
4. **D(c, p): changed tiles.** Among equally readable patterns, minimize the number of colours that change. Every tile has equal change cost regardless of its value or area.
5. **Canonical pattern tuple.** Resolve remaining ties using the tile order and colour tie-break values in §3.1.

These priorities are strict, not a weighted sum. A readability improvement wins even when it changes more tiles. Avoiding purple can require a yellow total greater than four; the unrestricted correction policy in §3.1 still applies. With no previous pattern, selection uses the same readability priorities and final tie-break, rather than simply taking the first enumerated candidate.

Selection optimizes the requested time relative to the displayed pattern without planning ahead across future minutes. A previous pattern is retained when it is valid for the target time and has the best readability score. A valid but less readable previous pattern can be replaced. This makes encoding deterministic for a given time and previous pattern while allowing different histories to produce different displays.

### 3.4 Worked example

The reference photograph assigns `(PURPLE, GREEN, WHITE, BLUE, YELLOW, RED)` in canonical order. The red 8 and blue 3 yield hour 11. The green 1 and blue 3 yield 20 minutes, yellow 5 adds 5, and purple 1 subtracts 1. The displayed time is **11:24**. The white 2 contributes zero.

This demonstrates decoding, not preferred selection. For an Easy Reading startup, §3.3 selects `(RED, YELLOW, RED, BLUE, RED, YELLOW)` for 11:24: red totals 8, blue totals 3, and yellow totals 9. Its readability score `(P, Y, B) = (0, 9, 3)` wins because purple is avoidable. This example makes the strict subtraction-last preference explicit.

### 3.5 Clock modes and selector contract

`modes.py` owns the ordered, read-only `MODES` registry. Keys are stable stored identifiers; each value contains a menu label and selector. `DEFAULT_MODE` is `easy_reading`.

| Identifier | Label | Policy |
| --- | --- | --- |
| `easy_reading` | Easy Reading | Apply §3.3 through the encoding module's `select_pattern`. |
| `random` | Random | Choose uniformly from the complete `candidates(time)` tuple using the supplied random generator's `choice` method. |
| `pretty` | Pretty | Maximize colour variety, then balance tile counts, and choose uniformly among tied patterns as defined below. |

Random selection MUST be independent of the previous pattern, readability scores, and change counts. The same pattern can be chosen on repeated requests for the same time. Each valid assignment has equal probability; colours and tile assignments are sampled together as a complete pattern.

Pretty MUST evaluate every valid candidate using counts of tiles in each of the six colours, including white. Every tile contributes one count regardless of display area or Fibonacci value. Let D be the number of colours with a nonzero count, and C the six counts sorted in descending order, including zero counts. Minimize `(-D, C)` lexicographically: first maximize distinct colours, then minimize the largest repetition, followed by the next largest, and so on. Colour identity has no preference in this score.

For example, count distributions rank in this order, omitting trailing zeros: `1–1–1–1–1–1`, `2–1–1–1–1`, `2–2–1–1`, `3–1–1–1`, `2–2–2`. Four distinct colours therefore beat three even if one colour occurs three times. Repetition has no hard limit; only valid patterns for the requested time participate.

Pretty MUST preserve canonical candidate order while collecting every pattern with the minimum score, then call the supplied random generator's `choice` with that tuple. Each tied pattern has equal probability. Previous patterns, Easy Reading scores, and change counts do not affect Pretty selection. Repeated requests can choose the same pattern. Section 5 owns when selection occurs for every mode.

The canonical interface of `fibonacci_clock.modes` is:

```python
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from random import Random
from fibonacci_clock.encoding import ClockTime, Pattern

Selector = Callable[[ClockTime, Pattern | None, Random], Pattern]


@dataclass(frozen=True)
class ClockMode:
    label: str  # User-facing menu label.
    selector: Selector  # Complete valid-pattern selection policy.


DEFAULT_MODE: str
MODES: Mapping[str, ClockMode]


def select(
    mode: str,
    time: ClockTime,
    previous: Pattern | None,
    rng: Random,
) -> Pattern: ...
```

The controller calls `select` with a registered identifier, a valid target time, the displayed pattern or `None` at startup, and one process-local `random.Random` instance. Selectors MUST return a well-formed pattern decoding to the target time. The dispatcher validates the returned pattern using `decode`, raising `RuntimeError` for a different decoded time and propagating malformed-pattern errors. Unknown identifiers raise `KeyError`. These internal contract violations follow §5's fatal-error path; persisted identifiers are validated separately by §6.

The controller accepts an injected random generator for tests. Easy Reading ignores that dependency. The registry supplies the window's ordered identifier/label pairs and the settings loader's accepted identifiers. Adding a mode consists of implementing a selector and adding one registry entry; controller dispatch and menu construction remain generic. Selectors depend on the clock model and receive no Qt objects, settings paths, or window geometry.

## 4. Presentation and window interaction

### 4.1 Geometry and palette

The canvas is the entire window content. The Fibonacci area occupies the complete canvas when the binary strip is hidden, or the space remaining beside the seconds strip defined in §4.4. The table uses normalized coordinates within the Fibonacci area, with its origin at the top-left, x increasing rightwards, and y increasing downwards. Multiply horizontal coordinates by the Fibonacci area's width and vertical coordinates by its height. Tile shapes follow the area's aspect ratio.

| Tile | Left | Top | Width | Height | Fraction of Fibonacci area |
| --- | ---: | ---: | ---: | ---: | ---: |
| one_left | 1/4 | 1/4 | 1/8 | 1/4 | 1/32 |
| one_right | 3/8 | 1/4 | 1/8 | 1/4 | 1/32 |
| two | 1/4 | 0 | 1/4 | 1/4 | 1/16 |
| three | 0 | 0 | 1/4 | 1/2 | 1/8 |
| five | 0 | 1/2 | 1/2 | 1/2 | 1/4 |
| eight | 1/2 | 0 | 1/2 | 1 | 1/2 |

The renderer MUST fill these rectangles with opaque sRGB colours: white `#FFFFFF`, red `#FF0000`, green `#00FF00`, blue `#0000FF`, yellow `#FFFF00`, and purple `#800080`. These are digital palette choices, not colour measurements from the photograph.

The window content MUST contain the coloured tile rectangles and their black outlines, with no gaps, padding, casing, or animated transitions. The optional digital overlay in §4.5 is the only text within the canvas. Paint all filled rectangles first, then overlay the unfilled outlines of every Fibonacci tile and enabled seconds cell using an opaque black (`#000000`) pen and no brush. Disable antialiasing. Resizing repaints the existing pattern and seconds without selecting another pattern.

Outline thickness has a constant target of one logical pixel, independent of window size. For device-pixel ratio d, use `max(1, floor(d + 0.5))` physical pixels. Align shared outline centres to the same physical coordinates so overlapping strokes form one line of that thickness. For an odd physical thickness, offset internal stroke centres half a physical pixel toward increasing coordinates; for an even thickness, centre them on the boundary. Inset exterior stroke centres by half the stroke thickness from the canvas edge so the complete outer border remains visible. Use square, miter-joined rectangle corners. Tile interiors retain their fill colour; the outline overlays the existing tile boundary without changing the proportional layout.

Window geometry consists of integer `x`, `y`, `width`, and `height` values in Qt logical pixels. Width and height are independent. The default size is 650 × 400; the minimum width is 260 and the minimum height is 160. Clamp each dimension to its minimum and the chosen screen's available dimension. If the screen is smaller than a minimum, its available dimension takes precedence for that axis. A screen with no positive available width or height is an initialization error.

For a device-pixel ratio d, calculate physical canvas width and height using `floor(logical_dimension × d + 0.5)`. First calculate the seconds partition in §4.4, then calculate shared Fibonacci tile boundaries from the remaining physical dimensions using the same rounding rule. Divide physical coordinates by d for Qt painter coordinates. The outermost boundaries of the combined display coincide with the canvas edges. Each paint MUST cover the actual window dimensions, including sizes applied by the operating system.

### 4.2 Window controls

Use a frameless ordinary top-level Qt window. The window MUST have no title bar, toolbar, status bar, or permanent controls. It participates in normal macOS focus and stacking and is not always on top. OS-managed Dock, application-menu, and window-shadow behaviour is allowed. Set the application name and window title metadata to `Fibonacci Clock` for OS identification.

The outer eight logical pixels are invisible resize hit regions. Corners take precedence over edges. Hover MUST show the corresponding resize cursor. A primary-button drag elsewhere in the content moves the window; a secondary click opens a context menu with `Clock Mode` and `Show Seconds` submenus, a checkable `Show Digital Time` action, a separator, and `Quit`, in that order. Command-Q and the OS quit action invoke the same shutdown path. Escape dismisses the context menu rather than quitting.

The mode submenu MUST list registry labels in registry order, using checkable `QAction` objects in an exclusive `QActionGroup`. Exactly one action is checked, matching the controller's active identifier. Native Qt styling supplies the selection indicator. The window emits a mode-selection request and synchronizes the checked action when the controller publishes the selected mode. §5 owns the resulting selection and save behaviour. Opening or dismissing the menu leaves the pattern unchanged.

The seconds submenu MUST contain `None`, `Right Edge`, and `Bottom Edge`, in that order, with identifiers `none`, `right`, and `bottom`. Use a separate exclusive `QActionGroup` with exactly one checked action matching the controller's seconds layout. The default is `none`. The window emits a seconds-layout request; §5 owns applying and saving it. Native Qt styling supplies both submenus' selection indicators.

The `Show Digital Time` action is independently checkable and defaults to unchecked. Its checked state matches the controller's digital-display preference. The window emits a Boolean request when it is selected; §5 owns applying and saving it.

For moving, use Qt's `startSystemMove()` when supported, with explicit mouse-delta movement as the fallback. A fallback move MUST retain the initial pointer offset and keep at least a 32 × 32 logical-pixel portion visible on a connected screen.

Resizing MUST use pointer capture and explicit geometry updates. Let dx and dy be pointer displacement from drag start in global logical pixels. Left-edge dragging changes tentative width by −dx; right-edge dragging changes it by dx. Top-edge dragging changes tentative height by −dy; bottom-edge dragging changes it by dy. A corner combines its two edges independently. An edge drag preserves the perpendicular dimension.

Round tentative dimensions using `floor(dimension + 0.5)` and clamp them independently to §4.1 limits. Keep each dragged axis's opposite edge anchored; preserve position on an undragged axis. Derive every update from the original drag-start rectangle to avoid accumulated rounding error. Release pointer capture when the drag ends or the window loses interaction capture.

The screen containing the greatest area of the window at drag start supplies the resize limit; ties use the screen containing its centre, then the primary screen. Fullscreen and maximize controls are outside the application's v1 interface.

### 4.3 Geometry ownership and reconciliation

`window.py` owns size limits, screen selection, and geometry reconciliation. Implement these calculations as pure functions accepting plain geometry values and screen available-rectangle snapshots, including primary-screen identity. Qt screen discovery and geometry application belong to the window integration layer. `settings.py` performs file operations and record validation; it consumes no Qt screen objects and duplicates none of these calculations. The controller coordinates loading, reconciliation, window initialization, and saving.

With no usable geometry record, centre the default-sized window in the primary screen's available rectangle, applying §4.1 limits. With a usable record, choose the screen with the largest intersection with the saved rectangle, using the primary screen for ties or no intersection. Clamp width and height independently to that screen's limits, then clamp x and y so the complete window fits its available rectangle. Round centred coordinates using `floor(coordinate + 0.5)`.

Apply the same reconciliation to the live geometry when the desktop's screen arrangement or available geometry changes. End any active drag before applying the reconciled geometry, so its original anchor cannot restore an obsolete screen position. Reconciliation returns geometry values; it performs no persistence itself.

### 4.4 Binary seconds strip

When enabled, the seconds strip MUST occupy one sixteenth of the full canvas width at the right edge, or one sixteenth of its height at the bottom edge. Keep the window geometry unchanged. The Fibonacci area occupies the remaining fifteen sixteenths. With `none`, the Fibonacci area fills the canvas.

For `right`, round `15 × physical_canvas_width / 16` using §4.1's rounding rule to locate the shared divider; the strip extends from that divider to the right canvas edge. Split the full canvas height into six cells using boundaries `round(i × physical_canvas_height / 6)` for i from 0 through 6. For `bottom`, apply the corresponding calculation to height for the divider and width for the six cells. This partition shares integer physical boundaries and covers the entire canvas.

Cell weights MUST be 32, 16, 8, 4, 2, 1, ordered top to bottom at the right edge and left to right at the bottom edge. Encode the sampled second, from 0 through 59, as an unsigned six-bit number. A set bit fills its cell black (`#000000`); a clear bit fills it white (`#FFFFFF`). For example, second 37 sets weights 32, 4, and 1. These cells have no hour or minute contribution.

Use §4.1's common fill-then-outline rendering for both areas. The shared divider and cell borders use the same stroke thickness and physical alignment as Fibonacci tile borders. Exterior strokes are inset at the full canvas perimeter; shared strokes stay centred on their common boundary.

### 4.5 Digital time overlay

When enabled, the digital overlay MUST show the sampled local time in twelve-hour `HH:MM:SS` format, using two digits for every component and no AM/PM indicator. Midnight and noon both use hour `12`. This display is independent of the binary seconds preference.

Paint the overlay after the Fibonacci tiles and binary seconds cells. Use an opaque black rectangle with square corners and white, horizontally and vertically centred text in Qt's system fixed-width font with a monospace style hint and fixed-pitch selection. Enable text antialiasing. The overlay is painted content, so existing mouse movement, resize, and context-menu handling applies over it.

Anchor the rectangle inside the Fibonacci area's top-right corner, keeping it clear of an enabled binary strip. At a 650 × 400 window size, use a 24-logical-pixel font, a 12-pixel offset from the top and right edges, and horizontal/vertical padding of 10/6 pixels. Scale these dimensions by `min(window_width / 650, window_height / 400)`. Round the font pixel size using `floor(size + 0.5)`, with a minimum of one. Use font metrics for the rectangle: six times the widest digit advance plus two colon advances and horizontal padding; font height plus vertical padding. This reserves a constant width as digits change. Clamp rectangle dimensions and position within the rounded Fibonacci area.

The internal presentation interface `set_display(pattern, second, seconds_display, time, digital_time)` accepts a complete pattern, sampled second, binary layout identifier, `ClockTime`, and Boolean overlay preference. `digital_text(time, second)` formats the published sample; geometry and painting helpers use window dimensions and device-pixel ratio. Presentation performs no additional wall-clock read or pattern selection.

## 5. Timekeeping and lifecycle

### 5.1 Source of time and update schedule

The source of truth is the OS wall clock converted to local civil time at each sample. The controller's time provider MUST capture hour, minute, second, and millisecond from a single OS time reading, using `QDateTime.currentDateTime().time()`. Convert a local 24-hour hour h using `(h % 12) or 12` and retain the local minute unchanged. Timezone conversion reflects the OS timezone at each reading.

The canonical provider contract in `fibonacci_clock.controller` is:

```python
from dataclasses import dataclass
from fibonacci_clock.encoding import ClockTime


@dataclass(frozen=True)
class TimeSample:
    time: ClockTime  # Minute-level input for the Fibonacci selector.
    second: int  # Civil second, from 0 through 59.
    millisecond: int  # Fraction of that second, from 0 through 999.


def local_time() -> TimeSample: ...


def next_tick_delay(millisecond: int) -> int: ...
```

The controller accepts an injected zero-argument provider returning `TimeSample`. Construction rejects a non-`ClockTime` time or non-integer second/millisecond, including booleans, with `TypeError`, and out-of-range integers with `ValueError`. `ClockTime` retains §3's hour/minute contract; date, second, and UTC offset are outside the Fibonacci pattern. `next_tick_delay` accepts a validated millisecond component and returns the integer timer delay defined below.

Use one Qt `PreciseTimer` configured as single-shot. After each successful refresh, the controller MUST take a fresh time reading and arm the timer for `1000 - millisecond + 5` milliseconds. The resulting delay ranges from 6 through 1005 milliseconds and targets five milliseconds after the next whole-second boundary. Read again after refresh work so its duration does not accumulate as drift. There is at most one pending deadline; starting the timer replaces its previous deadline.

Startup, application activation, and a change of any display preference perform an immediate refresh and replace that deadline. The same schedule applies with both seconds displays disabled. Shutdown and fatal failure stop the timer, and subsequent callbacks MUST NOT rearm it.

On an awake, responsive system, a minute transition and an enabled binary or digital seconds transition MUST become visible within 500 milliseconds of the boundary. Five milliseconds is the scheduling target; the acceptance tolerance accounts for Qt event and paint delivery. Neither is a hard real-time guarantee under OS suspension or a blocked event loop.

After sleep, a timer delay, a clock adjustment, or a timezone change, publish the actual sampled time directly. Skipped seconds and minutes are not replayed. A backward clock change follows the same rule. Section 5.2 defines when a sample requires a replacement pattern or repaint.

### 5.2 Startup, display publication, and shutdown

Startup proceeds in this order: validate launch arguments; create the Qt application; load application settings; restore all display preferences or their defaults; reconcile geometry through §4.3; build the candidate index; sample local time and select the startup pattern with no previous pattern; initialize the window with its pattern, second, geometry, and menu indicators; perform startup persistence through §6; refresh immediately and arm the timer through §5.1; show the window. Building the index before sampling avoids using a time captured before initialization work.

The controller owns the active mode, process-local random generator, displayed `ClockTime`, `Pattern`, sampled second, seconds layout, and digital-display preference. On a changed `ClockTime`, select a complete pattern through the active mode using the displayed pattern as the previous-pattern input. Publish the replacement pattern and second from the same `TimeSample` together on the GUI thread before requesting a repaint. Each paint event consumes a coherent display, including at a minute rollover.

A second-only change MUST retain the Fibonacci pattern, including in Random and Pretty modes. With either the binary strip or digital overlay enabled, publish the second and request repainting. With both disabled, update the controller's sampled second without requesting a second-only repaint. Unchanged samples retain the display. Exposure and resizing can repaint the existing display without invoking a selector. A twelve-hour offset change or date change with the same `ClockTime` likewise retains the pattern.

Selecting a different clock mode MUST immediately sample local time, select a complete pattern through that mode using the displayed pattern as the previous-pattern input, publish the mode/time/pattern/second together, synchronize the menu indicator, request repainting, and save preferences through §6. This explicit user action can change colours within a minute. Selecting the active mode is a no-op.

Selecting a different seconds layout MUST immediately sample time, apply the layout and sample together, synchronize its menu indicator, request repainting, and save through §6. Select a replacement Fibonacci pattern only if the sampled `ClockTime` changed. Keep the window's dimensions and position unchanged. Selecting the active layout is a no-op. Opening or dismissing either menu leaves the selected pattern unchanged.

Toggling digital time MUST sample immediately, publish the sample and overlay preference together, synchronize its checked action, repaint, and save through §6. Select a replacement Fibonacci pattern only if `ClockTime` changed. Keep geometry unchanged and replace the pending timer deadline through §5.1. A request for the already active Boolean value is a no-op.

Quit MUST stop the timer, end any active drag, attempt the settings save in §6, close the window, and exit successfully. An ordinary window-close event follows this same path. Terminal interruption through Ctrl-C MUST request orderly shutdown; integrate SIGINT handling with the boundary timer's Python callbacks. Forced process termination carries no save guarantee.

Malformed settings and failed saves follow §6 recovery rules. An encoding invariant failure or an unexpected exception in application-owned startup, timer, or paint processing MUST report a concise diagnostic on standard error and terminate with exit status 1; an invalid or stale clock MUST NOT remain displayed as if healthy. Application-owned Qt callback boundaries must route exceptions to this fatal-error path. Fatal shutdown performs no additional settings writes; any completed startup save remains intact.

## 6. Settings persistence

The settings module owns `~/.fibonacci-clock/geometry.json`, resolving `~` to the user's home directory. Window geometry, the selected mode, seconds layout, and digital-display preference are persisted together. Colour history, sampled time, and random-generator state are process-local. This is the sole settings location.

The UTF-8 JSON object has this shape:

```json
{"version": 2, "x": 100, "y": 100, "width": 650, "height": 400, "mode": "easy_reading", "seconds_display": "none", "digital_time": false}
```

Coordinates identify the top-left corner in Qt's global logical coordinate space. The top-level JSON value MUST be an object. Each required geometry/version value MUST be an integer excluding booleans; version MUST equal 2, and width and height MUST both be positive. The optional `mode` field defaults to `easy_reading` when absent. When present it MUST be a string identifying a registered mode; invalid types and unknown identifiers make the whole record unusable. The optional `seconds_display` field defaults to `none` when absent. When present it MUST be a string equal to `none`, `right`, or `bottom`; an invalid type or value makes the entire record unusable. The optional `digital_time` field defaults to `false` when absent. When present it MUST be a JSON Boolean; any other type makes the entire record unusable. Ignore additional keys. Invalid UTF-8, invalid JSON, a non-object value, missing required fields, incorrect types, or another version make the entire record unusable. Offscreen coordinates and oversized positive dimensions are structurally valid and are reconciled by §4.3.

The internal `AppSettings` record contains a `Geometry`, mode identifier, `seconds_display` identifier, and `digital_time` Boolean; `LoadResult` contains the load status and an `AppSettings` record or `None`. Loading MUST report a valid record, a missing file, or an unusable file to the controller. A missing file is a normal first launch. Read errors and unusable records MUST issue one concise warning on standard error and return no record; the controller then obtains default geometry from §4.3 and selects Easy Reading with both seconds displays disabled. These conditions are nonfatal.

When the file is missing or unusable, startup MUST automatically create `~/.fibonacci-clock/` if needed and write the reconciled default geometry, Easy Reading identifier, `none` seconds layout, and `false` digital preference after successful window initialization. An unusable file is replaced in full, rather than partially merged. A valid existing file is retained at startup, including a file with absent optional fields. On each display-preference change and orderly shutdown, save all preferences and live geometry after reconciliation through §4.3 as one complete record. Every write includes `mode`, `seconds_display`, and `digital_time`.

All writes MUST use a temporary file in the settings directory followed by atomic replacement. A directory-creation or write failure MUST warn on standard error, preserve any existing file, clean up the temporary file where possible, and allow normal application operation or successful orderly exit. A failed write leaves the active preferences and display unchanged. A subsequent preference change or orderly shutdown retries a complete-record save. Multiple independently launched instances are permitted; the last successful save wins.

## 7. Environment and launch contract

The implementation baseline is CPython 3.13.x with `PySide6==6.12.1`. Declare `requires-python = ">=3.13,<3.14"` and the pinned runtime dependency in `pyproject.toml`. Use standard setuptools packaging with a `src` layout. PySide6's published macOS wheel targets macOS 14 or later; see Appendix B. Dependency upgrades require rerunning §8 acceptance checks.

The implementation MUST provide these repository-root commands:

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
fibonacci-clock
python -m unittest discover -s tests
```

The named interpreter is a prerequisite. Installation instructions MUST call out Python 3.13 explicitly. The repository's `.gitignore` excludes `.venv/`, Python bytecode, build output, and packaging metadata.

Declare `fibonacci-clock = "fibonacci_clock.__main__:main"` in the `[project.scripts]` table of `pyproject.toml`. The `fibonacci-clock` command and `python -m fibonacci_clock` MUST invoke the same launcher and accept no application configuration arguments. `--help` prints usage and exits 0 without opening a window. Unknown arguments print an error and usage on standard error and exit 2. Successful help, ordinary quit, and Ctrl-C exit 0; runtime fatal errors use §5.2. Missing dependencies are installation errors, resolved through the setup command above.

Testing uses the Python standard library's `unittest`; Qt interaction tests can use `PySide6.QtTest`. Runtime execution requires a graphical macOS login session. Pure encoding tests run independently of a display server. The packaging, shared launcher, clock modules, and application test suite are implemented.

### 7.1 Personal macOS bundle

The build command `.venv/bin/python scripts/build_macos.py` MUST produce an Apple Silicon `Fibonacci Clock.app` and compressed `Fibonacci-Clock-<version>-arm64.dmg` beneath `dist/`. Provision build dependencies through `pip install -e '.[build]'`; `pyproject.toml` pins PyInstaller. The build reads the project version from that file, generates the reference-colour tile icon, bundles Python and the required Qt shared libraries/plugins, and applies local ad-hoc signing. Bundle identifier is `io.github.talljeff-reframe.fibonacci-clock`. The DMG contains the application and an Applications shortcut. Build intermediates reside beneath `build/macos/`; rebuilding replaces generated outputs only.

The bundled launcher imports the shared `main()` entry point. It MUST run independently of the checkout, virtual environment, and launch working directory. Metadata declares macOS 14 as the intended minimum; actual older-OS compatibility requires separate validation. Installation consists of copying the app to Applications; upgrades replace the closed application. Preferences retain §6's location and are shared with source launches. Removal of the application leaves preferences intact.

For bundled launches, diagnostics MUST be written to `~/.fibonacci-clock/app.log`, rotating at 262,144 bytes with two backup files. Failure to create the log is nonfatal. Fatal failures after Qt application creation additionally show a critical error dialog and exit with status 1 through §5. Source launches retain terminal diagnostics. The diagnostics module owns logging and dialog presentation; controller and launcher own shutdown.

Include project and upstream licence texts and attribution records in Resources. This build targets personal use: Developer ID signing, notarization, Intel builds, and public-distribution licence compliance are separate release work.

## 8. Acceptance and validation

Each automated test case MUST complete within five seconds on the acceptance machine under an idle workload. Use injected time and bounded event-loop waits rather than waiting for natural minute boundaries. Share immutable exhaustive-enumeration fixtures and partition coverage into independently meaningful cases as needed to meet this limit. Preserve the full coverage requirements below; the limit is per case, not for the entire suite.

### 8.1 Encoding evidence

An independent enumeration performed while drafting this specification found 28,016 valid assignments across all 720 target times, with between 6 and 80 patterns per time. These counts are reproducible acceptance fixtures, not a substitute for testing the implementation.

The implementation's automated tests MUST:

- Independently enumerate all 46,656 assignments and compare candidate sets for all 720 times, verifying validity, coverage, uniqueness, ordering, and the aggregate counts above.
- Verify the §3.4 example decodes to `(11, 24)`, including the separate positions of the two unit tiles.
- For every target time, compare Easy Reading selection with an independent oracle for the full §3.3 priority tuple using all candidates for the preceding minute as previous patterns (wrapping 12:59 to 1:00). Also use each of the six monochrome assignments as a previous pattern, exercising well-formed inputs outside valid clock ranges. Candidate generation remains cached.
- Verify each priority separately: avoiding purple, minimizing necessary purple, minimizing yellow, preferring red over blue, minimizing changes among equally readable patterns, and applying the final tie-break. Include conflicts where better readability requires more changes.
- Verify startup selection, retention of an equally readable valid previous pattern, replacement of a less readable valid previous pattern, and equal change cost for unit and eight-valued tiles. Assert the 11:24 startup example in §3.4 and the necessity of purple for exactly 13 of the 720 times; 12:59 is one such time.
- Check invalid model inputs and demonstrate that decoding out-of-range totals returns raw values without normalization.

### 8.2 Controller, geometry, and settings tests

Controller tests MUST inject a controllable time provider and drive sample callbacks without real sleeping. Cover launch mid-minute, repeated samples, 11:59 to 12:00, 12:59 to 1:00, midnight, noon, backward changes, skipped minutes, timezone changes, and a resumed clock. Verify that sampling invokes selection only for changed display times, that selection receives the previous displayed pattern, and that each publication replaces all six colours and its sampled second together. Exercise all second values in all modes and verify that second-only updates never invoke selection. With both seconds displays disabled, verify that they request no repaint. Check every millisecond input to `next_tick_delay`, a fresh scheduling read after refresh work, replacement of a pending deadline after activation or preference changes, and no rearming after ordinary or fatal shutdown.

Geometry tests MUST exercise the pure §4 functions with synthetic screen snapshots. Cover all resize edges and corners, anchored geometry, rounding and clamping, negative screen coordinates, removed displays, oversized windows, and available-screen geometry smaller than the nominal minimum. Verify that horizontal edge drags preserve height, vertical edge drags preserve width, and corner drags independently apply both deltas. From 650 × 400, bottom-right drags `(65, −39)` and `(65, −41)` produce 715 × 361 and 715 × 359 respectively. Verify arbitrary-aspect-ratio geometry round trips through shutdown and restoration.

Settings tests MUST use temporary home directories and cover automatic directory/file creation, invalid UTF-8 and JSON, non-object records, invalid fields and versions, read/write failures, atomic replacement, and nonfatal shutdown after a save failure. Controller integration tests MUST verify that missing or unusable files are written with reconciled defaults at startup, valid files are retained at startup, and shutdown writes the reconciled live geometry. Verify a failed startup write is retried at orderly shutdown. Tests MUST leave the user's actual settings untouched.

Rendering tests MUST compare every rendered pixel against an independent expected canvas for default, wide, tall, square, and odd-sized windows at device-pixel ratios 1, 1.5, and 2. Verify complete coverage, tile placement, black exterior edges, shared-border thickness, and clean border intersections. Include a pattern assigning the same colour to all six tiles to establish that every boundary remains visible. Resizing MUST retain the selected pattern and target outline thickness.

GUI timing tests MUST inject an advancing `TimeSample` provider positioned just before a minute transition while the real single-shot Qt timer and paint delivery operate. Measure elapsed monotonic time from the injected transition to completion of the first paint containing the replacement pattern and, when enabled, its second. Assert the §5.1 tolerance and fail the event-loop wait after 1.5 seconds. Cover representative starting fractions and both hidden and visible seconds. This checks timer-to-paint integration without waiting for a natural minute boundary.

Launch tests MUST cover help, unknown arguments, normal quit, Ctrl-C, and injected fatal callback errors with their required exit statuses.

Mode tests MUST cover all 720 times with controlled randomness, asserting that Random passes the complete canonical candidate tuple to `choice` and returns its chosen member. Test repeated selection without forced changes and preserve exhaustive Easy Reading regression coverage. For Pretty, independently derive the complete best-scoring candidate set for each of the 720 times and verify the exact tuple passed to `choice`. Cover variety priority, balance ordering, white's equal treatment, independence from tile position and colour identity, and independence from history. Use controlled choices to establish that every tied winner is eligible. Avoid statistical pass/fail assertions.

Controller/menu tests MUST cover immediate switching at a minute boundary, same-mode no-ops, switching back to Easy Reading with the displayed previous pattern, exactly one checked action, restored mode indication, and no rerandomization on repaints, resize, activation, or menu opening. Test a registry-only additional selector to establish generic dispatch, persistence validation, and menu generation. Settings tests MUST cover all modes, absent-mode defaults preserving geometry, invalid modes triggering whole-record recovery, immediate complete-record saves, and retry after save failure.

Seconds tests MUST verify all 60 binary values and both bit orders, complete pixel coverage of both layouts at §8.2's shapes and scales, and shared divider and cell-border rendering. Verify immediate menu switching without geometry changes, exclusive indicators, same-option no-ops, saved layout restoration, absent-field defaults preserving geometry, invalid-field whole-record recovery, complete-record writes, and retry after save failure.

Digital-overlay tests MUST cover leading zeros, hour/minute rollovers, all combinations of binary layouts and clock modes, coherent publication, and second-only repainting with the binary strip hidden. Verify toggle indication, immediate persistence, restored state, absent-field defaults, invalid-field recovery, and retry after save failure. At minimum, default, wide, tall, square, and odd window dimensions and device-pixel ratios 1, 1.5, and 2, verify contained placement, white text on opaque black, stable width, scaling, and clearance from the binary strip. Inspect representative rendered previews and exercise the native menu action.

Packaging checks MUST verify shared entry-point behavior, bounded logging, unwritable-log recovery, and bundled fatal dialogs. Build and inspect the signed app, architecture, runtime dependencies, metadata, licence resources, and DMG. Copy the app from the mounted DMG to a temporary location and launch outside the development environment using isolated preferences. Record evidence and distinguish macOS deployment-target metadata from tested OS compatibility.

### 8.3 macOS acceptance

Before marking the implementation complete, record the macOS version, Python version, PySide6 version, architecture, and tested display scales. Manually verify:

- The default display and reference pattern have the specified arrangement, colours, and no permanent controls.
- Every edge and corner resizes its corresponding dimensions independently; primary dragging moves; resize cursors, both submenu selections, the digital toggle, context-menu Quit, Command-Q, and OS quit work.
- Run the short instrumented GUI timing cases in the native session and confirm that second changes retain Fibonacci colours while the enabled strip advances. Use test-injected time to exercise transitions without waiting for natural minute boundaries.
- Sleep/resume and system time or timezone changes recover through the sample loop without replaying skipped minutes.
- Retina rendering and movement between available display scales leave no cracks or stale pixels. Record a coverage limitation if a second display scale is unavailable.
- Size and position survive relaunch, and disconnecting a monitor leaves the clock reachable.

Offscreen Qt tests supplement native macOS validation. On the development Apple Silicon Mac (macOS 26.7.3, Python 3.13.13, PySide6 6.12.1), native Qt tests pass for timer-to-paint delivery, proportional tile rendering, independent corner resizing, arbitrary-aspect-ratio restoration, controller transitions, mode (including Pretty) and seconds-submenu mouse selection, immediate preference updates, binary seconds rollover, single-shot timer delivery, digital-toggle mouse selection, digital timer-to-paint delivery, and persistence coordination. Whole-canvas automated rendering checks cover default, wide, tall, square, and odd-sized canvases at device-pixel ratios 1, 1.5, and 2, including both seconds-strip layouts and all 60 second values at scale 1. Full manual coverage of OS-native movement, application-menu quit, physical sleep/resume, monitor disconnection, and movement between display scales remains outstanding. Automated clock-jump and synthetic-screen tests cover the corresponding model behaviour; they do not establish those hardware interactions.

The personal arm64 bundle was built and ad-hoc-signature verified on the development Mac. The 29.5 MiB DMG mounted successfully; its copied app launched through macOS from a temporary location with a clean environment and isolated settings. Easy Reading, Random, and Pretty restored preferences, with digital time enabled and binary layouts none/bottom/right respectively, and SIGINT completed orderly saves. Inspection of 58 native runtime binaries found no Homebrew or checkout dependency paths. The app occupies approximately 70 MiB. Bundled diagnostics have automated log and dialog-dispatch coverage; full manual interaction with the packaged UI and older-macOS validation remain outstanding.

## Appendix A: Implementation mapping

| Location | Responsibility |
| --- | --- |
| `src/fibonacci_clock/encoding.py` | §3 types, arithmetic, candidate index, selection |
| `src/fibonacci_clock/modes.py` | §3.5 ordered mode registry, selector policies, generic dispatch |
| `src/fibonacci_clock/window.py` | §4 Fibonacci, binary seconds, and digital overlay painting, exclusive preference menus, interaction, Qt screen integration, pure geometry policy and reconciliation |
| `src/fibonacci_clock/controller.py` | §5 TimeSample provider, boundary timer, coherent display publication, preference switching, restoration and shutdown coordination |
| `src/fibonacci_clock/settings.py` | §6 application-settings validation, loading, directory creation, atomic saving |
| `src/fibonacci_clock/__main__.py` | §7 argument parsing and application assembly |
| `src/fibonacci_clock/diagnostics.py` | §7.1 bundled log rotation and fatal dialogs |
| `scripts/` | §7.1 build entry, app/DMG assembly, icon generation and upstream licence resources |
| `src/fibonacci_clock/__init__.py` | Package marker; no GUI startup or time sampling on import |
| `tests/` | Independent model oracle, controller/settings/launch tests, Qt tests |
| `pyproject.toml`, `README.md`, `.gitignore` | Packaging, operational instructions, generated-file exclusions |

## Appendix B: References and decision record

- The project discussion establishes time arithmetic and proportional layout. The physical-clock photograph illustrates decoding. The self-contained tables in §§3–4 are the implementation source of truth.
- [PySide6 6.12.1 package metadata](https://pypi.org/project/PySide6/6.12.1/) supplies the chosen release and macOS wheel baseline, checked 2026-12-04.
- [Qt QWindow documentation](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QWindow.html) describes system movement/resizing operations and their platform-dependent support. Explicit resizing in §4 applies independent dimension limits.
- [Qt window flags](https://doc.qt.io/qtforpython-6/PySide6/QtCore/Qt.html) defines the frameless-window facility used by the presentation layer.

The application profile targets macOS with a borderless, freely resizable window, proportional tiles, local hours 1–12, and ordinary stacking with remembered geometry. Section 3 owns valid assignments, mode policies, and the mode registry; §4 owns presentation and dimension limits; §5 owns update timing; §6 owns settings; and §7 owns the runtime baseline. Section 8 records validation requirements and coverage limitations.
