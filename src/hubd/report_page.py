"""A report as a calm page for the browser: Anis's `mdread` script, taken into the repo (1704).

Theme colours, one column, pictures with captions, videos. No script in the markdown runs and
nothing loads from the internet but pictures.
"""

# ruff: noqa: E501  (the CSS and the page are lines of the script, kept as they are)
import html
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from hubd import theme

NO_PANDOC = "pandoc is not installed: a report cannot be opened as a page"

THEME = theme.OMARCHY

# CSS var: (keys in colors.toml, the second one is the old format; value when the theme has none)
VARS = {
    "bg": (("background",), "#2d353b"),
    "fg": (("foreground",), "#d3c6aa"),
    "dkr": (("darker_background",), "color-mix(in srgb, #000 25%, var(--bg))"),
    "fg2": (("light_foreground",), "color-mix(in srgb, var(--fg) 70%, var(--bg))"),
    "sel": (("selection", "selection_background"), "#3d484d"),
    "mu": (("muted", "color8"), "#475258"),
    "ac": (("accent",), "#7fbbb3"),
}

# A line that is only a picture or video becomes a figure with its caption; text lines around it stay text.
FIGURES = r"""
-- Raw HTML shows as text: a `<meta refresh>` would leave for the internet in spite of the policy.
function RawBlock(x) return pandoc.CodeBlock(x.text) end
function RawInline(x) return pandoc.Str(x.text) end
local video = { mp4 = true, webm = true, mov = true, mkv = true, m4v = true, ogv = true }
function Para(p)
  local out, text, line = pandoc.List(), pandoc.List(), pandoc.List()
  local function flush()
    if #text > 0 then out:insert(pandoc.Para(text)) end
    text = pandoc.List()
  end
  local function endline(brk)
    if #line == 1 and line[1].t == "Image" then
      flush()
      local x = line[1]
      local ext = (x.src:match("%.(%w+)$") or ""):lower()
      local shown = video[ext] and x or pandoc.Link({ x }, x.src)
      out:insert(pandoc.Figure({ pandoc.Plain({ shown }) }, { pandoc.Plain(x.caption) }))
    else
      text:extend(line)
      if brk then text:insert(brk) end
    end
    line = pandoc.List()
  end
  for _, x in ipairs(p.content) do
    if x.t == "SoftBreak" or x.t == "LineBreak" then endline(x) else line:insert(x) end
  end
  endline()
  flush()
  return out
end
"""

CSS = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.65 'IBM Plex Sans', system-ui, sans-serif; }
main { max-width: 860px; margin: 0 auto; padding: 32px 24px 80px; overflow-wrap: anywhere; }
h1, h2, h3, h4 { font-weight: 600; line-height: 1.35; margin: 24px 0 8px; }
h1 { font-size: 24px; margin-top: 0; padding-bottom: 12px; border-bottom: 1px solid var(--sel); }
h2 { font-size: 18px; } h3, h4 { font-size: 15px; }
p, ul, ol { margin: 0 0 12px; } ul, ol { padding-left: 22px; } li { margin: 3px 0; }
a { color: var(--ac); } :focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
code, pre { font-family: 'Liberation Mono', ui-monospace, monospace; font-size: 13px; }
:not(pre) > code { background: var(--dkr); border-radius: 4px; padding: 1px 5px; }
pre { overflow-x: auto; padding: 10px 14px; background: var(--dkr); border: 1px solid var(--sel); border-radius: 8px; }
figure { margin: 8px 0 20px; }
img, video { max-width: 100%; }
figure img, figure video { display: block; width: 100%; max-height: 80vh; object-fit: contain; background: var(--dkr); border: 1px solid var(--sel); border-radius: 8px; }
figcaption { margin-top: 5px; font-size: 13px; color: var(--fg2); }
table { display: block; overflow-x: auto; border-collapse: collapse; margin: 8px 0 12px; }
th, td { padding: 4px 12px; border: 1px solid var(--sel); } th { background: var(--dkr); }
blockquote { margin: 0 0 12px; padding: 2px 14px; border-left: 3px solid var(--mu); color: var(--fg2); }
hr { border: 0; border-top: 1px solid var(--sel); }
"""


def colors() -> str:
    try:
        found_colors = tomllib.loads(THEME.read_text())
    except (OSError, ValueError):
        found_colors = {}
    css = f"color-scheme: {'light' if found_colors.get('mode') == 'light' else 'dark'};"
    for var, (keys, default) in VARS.items():
        found = (str(found_colors[k]) for k in keys if k in found_colors)
        css += (
            f"--{var}: {next((c for c in found if re.fullmatch('#[0-9a-fA-F]{6}', c)), default)};"
        )
    return css


def render(text: str, base: Path, title: str) -> str:
    """The page of the markdown `text`; its pictures and videos are looked for in `base`.

    Raises `OSError` without pandoc, `SubprocessError` when pandoc fails.
    """
    if not (pandoc := shutil.which("pandoc")):
        raise FileNotFoundError(NO_PANDOC)
    with tempfile.NamedTemporaryFile("w", suffix=".lua") as lua:
        lua.write(FIGURES)
        lua.flush()
        body = subprocess.run(
            [pandoc, "-f", "gfm", "-t", "html", "--wrap=none", f"--lua-filter={lua.name}"],
            input=text, check=True, capture_output=True, encoding="utf-8", timeout=30,
        ).stdout  # fmt: skip
    # The policy: a script inside the markdown never runs, and nothing loads from the internet but pictures.
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src file: https: data:; media-src file:; style-src 'unsafe-inline'">
<base href="{html.escape(base.as_uri())}/"><title>{html.escape(title)}</title>
<style>:root {{ {colors()} }}{CSS}</style></head><body><main>{body}</main></body></html>"""
