"""App colours from the desktop theme behind one interface (docs/ROADMAP.md rule 4)."""

import asyncio
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from watchfiles import awatch

OMARCHY = Path.home() / ".local/state/omarchy/current/theme/colors.toml"

# colors.toml key → CSS var in web/src/theme.css.
VARS = {
    "background": "--bg",
    "dark_background": "--dk",
    "darker_background": "--dkr",
    "lighter_background": "--lt",
    "selection": "--sel",
    "muted": "--mu",
    "foreground": "--fg",
    "light_foreground": "--fg2",
    "dark_foreground": "--fg3",
    "accent": "--ac",
    "red": "--r",
    "yellow": "--y",
    "orange": "--o",
    "green": "--g",
    "cyan": "--c",
    "blue": "--b",
    "magenta": "--m",
}
DERIVED = {"--dk", "--dkr", "--lt", "--fg2", "--fg3", "--o"}  # no key in the old format
HEX = re.compile(r"#[0-9a-fA-F]{6}")
# Old-format colors.toml has no named colours: the standard terminal meaning of each slot.
# A named key wins.
OLD_KEYS = {
    "red": "color1",
    "green": "color2",
    "yellow": "color3",
    "blue": "color4",
    "magenta": "color5",
    "cyan": "color6",
    "muted": "color8",
    "selection": "selection_background",
}


def luminance(color: str) -> float:
    """WCAG relative luminance of `#rrggbb`."""
    rgb = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def mix(a: str, b: str, t: float) -> str:
    """`#rrggbb` of `t` parts `a` and the rest `b`."""
    mixed = (round(int(a[i : i + 2], 16) * t + int(b[i : i + 2], 16) * (1 - t)) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*mixed)


def derive(css: dict[str, str], mode: str) -> None:
    """Fill the vars an old-format theme has no key for, from its background and foreground."""
    bg, fg = css.get("--bg"), css.get("--fg")
    if bg is None or fg is None:
        return
    shade = (0.06, 0.12) if mode == "light" else (0.2, 0.35)
    css.setdefault("--dk", mix("#000000", bg, shade[0]))
    css.setdefault("--dkr", mix("#000000", bg, shade[1]))
    css.setdefault("--lt", mix(fg, bg, 0.08))
    css.setdefault("--fg2", mix(fg, bg, 0.7))
    css.setdefault("--fg3", mix(fg, bg, 0.25))
    if "--r" in css and "--y" in css:
        css.setdefault("--o", mix(css["--r"], css["--y"], 0.5))


# About 4.5 (WCAG AA). 4.2: the Everforest red chip is 4.27 and Everforest is the reference look.
MIN_CONTRAST = 4.2
TEXT = ("--fg2",)  # --fg is the reference: it is never moved
STATES = ("--r", "--y", "--o", "--g", "--b", "--c", "--m")  # chip text, deadline red


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ratios(css: dict[str, str], var: str) -> list[tuple[str, float]]:
    """Contrast of `var` on each surface it is drawn on. A chip is 16 % of itself over --dk."""
    bg, dk, color = css["--bg"], css["--dk"], css[var]
    if var in STATES:
        return [("chip", contrast(color, mix(color, dk, 0.16))), ("page", contrast(color, bg))]
    return [("page", contrast(color, bg)), ("panel", contrast(color, dk))]


def readable(css: dict[str, str]) -> None:
    """Pull text and state colours under MIN_CONTRAST toward --fg until they pass. Every theme."""
    if not {"--bg", "--fg", "--dk"} <= css.keys():
        return
    for var in (*TEXT, *STATES):
        for _ in range(20):
            if var not in css or min(r for _, r in ratios(css, var)) >= MIN_CONTRAST:
                break
            css[var] = mix(css["--fg"], css[var], 0.1)


class ThemeSource(Protocol):
    path: Path  # shown in /errors next to a warning

    def colors(self) -> dict[str, str]:
        """Keys as colors.toml names them. Raises OSError or ValueError when unreadable."""
        ...


class OmarchyTheme:
    def __init__(self, path: Path = OMARCHY):
        self.path = path

    def colors(self) -> dict[str, str]:
        with self.path.open("rb") as f:
            return tomllib.load(f)


class FakeTheme:
    """Everforest, the defaults in web/src/theme.css."""

    path = Path("fake-theme")

    def colors(self) -> dict[str, str]:
        return {
            "mode": "dark",
            "background": "#2d353b",
            "dark_background": "#21272c",
            "darker_background": "#181d20",
            "lighter_background": "#343f44",
            "selection": "#3d484d",
            "muted": "#475258",
            "foreground": "#d3c6aa",
            "light_foreground": "#9da9a0",
            "dark_foreground": "#4f585e",
            "accent": "#7fbbb3",
            "red": "#e67e80",
            "yellow": "#dbbc7f",
            "orange": "#e09d7f",
            "green": "#a7c080",
            "cyan": "#83c092",
            "blue": "#7fbbb3",
            "magenta": "#d699b6",
        }


def read(source: ThemeSource) -> tuple[dict, list[str]]:
    """`({vars, mode}, warnings)`. Fails soft: a var left out keeps its theme.css default."""
    try:
        colors = source.colors()
    except FileNotFoundError:
        return {"vars": {}, "mode": "dark"}, ["theme file not found: default colours"]
    except (OSError, ValueError) as exc:  # tomllib.TOMLDecodeError is a ValueError
        return {"vars": {}, "mode": "dark"}, [f"cannot read theme: {exc}"]
    css, warnings = {}, []
    for name, var in VARS.items():
        value = colors.get(name, colors.get(OLD_KEYS.get(name, "")))
        if value is None and var in DERIVED:
            continue  # derive() fills it
        if value is None:
            warnings.append(f"theme has no {name}: {var} keeps its default")
        elif isinstance(value, str) and HEX.fullmatch(value):
            css[var] = value
        else:
            warnings.append(f"theme {name} = {value!r} is not #rrggbb: {var} keeps its default")
    mode = colors.get("mode")
    if mode not in ("dark", "light"):  # old format has no mode: judge by the background
        mode = "light" if "--bg" in css and luminance(css["--bg"]) > 0.4 else "dark"
    derive(css, mode)
    readable(css)
    return {"vars": css, "mode": mode}, warnings


def for_phone(source: ThemeSource) -> dict | None:
    """`theme` in `phone/state.json`: every colour, a left out one as in theme.css. None: the theme
    cannot be read, and the app keeps its last colours."""
    found = read(source)[0]
    if not found["vars"]:
        return None
    css = read(FakeTheme())[0]["vars"] | found["vars"]
    return {"mode": found["mode"], "colors": {k.removeprefix("--"): v for k, v in css.items()}}


async def watch(source: OmarchyTheme, emit: Callable[[dict], None], stop: asyncio.Event) -> None:
    """Emit a `theme` event when the colours change, until `stop`."""
    # omarchy-theme-set does `rm -rf current/theme; mv next-theme current/theme`: the file is
    # replaced, not edited, so watch its grandparent folder and re-read on any change under it.
    root = source.path.parent.parent
    if not root.is_dir():
        return  # shortcut: no Omarchy at start means no watching; restart hubd after installing it
    last = read(source)[0]

    def relevant(_: object, path: str) -> bool:
        return Path(path).name in ("theme", "theme.name", "colors.toml")

    async for _ in awatch(root, watch_filter=relevant, debounce=100, stop_event=stop):
        now = read(source)[0]
        if now != last:  # a switch fires several file events; one theme event
            last = now
            emit({"type": "theme", **now})
