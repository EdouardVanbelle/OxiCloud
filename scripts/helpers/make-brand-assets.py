#!/usr/bin/env python3
"""Regenerate every derived brand asset from the masters in `brand/`.

`brand/` holds the hand-authored SVG masters and nothing else. Everything a
build or a browser actually loads — the SPA's logo set, the favicon, the
docs site's logo, the README's PNG — is OUTPUT, produced here. Before this
existed the "master" was `frontend/static/logo/logo-plain.svg`, a served
asset that other assets were derived from by hand, which is why the mark
drifted across eleven sites.

Run it with `just brand-assets`, or directly:

    python3 scripts/helpers/make-brand-assets.py

Needs ImageMagick (`magick`) for the rasters; the SVG outputs are pure
string composition and need nothing. With `--svg-only` it skips the raster
step, which is what you want if magick is missing or you only touched a
master's geometry.

WHY `<g transform>` AND NOT A NESTED `<svg>`. A nested viewport
(`<svg x y width height viewBox>`) is the tidier construct and browsers
honour it — but ImageMagick renders SVG with its own MSVG engine, which
ignores the nested viewport and drops the art at its natural size in the
corner. The rasters below are what actually ship, so the compositions use a
transform computed from the master's own viewBox instead: same result,
rendered the same way by every engine. Caught by looking at the output
rather than trusting it.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "brand"
LOGO_DIR = ROOT / "frontend" / "static" / "logo"

# Ground, from the palette the masters already use. Declared once so a
# palette change in `brand/` does not leave the generated backgrounds behind.
GROUND = "#f8f9fa"

SVG_OPEN = re.compile(r"<svg\b[^>]*>", re.I)
TITLE = re.compile(r"<title>.*?</title>", re.I | re.S)


def master(name: str) -> tuple[str, str]:
    """Return (viewBox, inner markup) for a master, title stripped.

    The title is dropped because every composition supplies its own — a
    nested `<title>` would be read as the parent's accessible name by some
    screen readers and ignored by others.
    """
    text = (BRAND / name).read_text(encoding="utf-8")
    open_tag = SVG_OPEN.search(text)
    if not open_tag:
        raise SystemExit(f"{name}: no <svg> element")
    view_box = re.search(r'viewBox="([^"]+)"', open_tag.group(0))
    if not view_box:
        raise SystemExit(f"{name}: master has no viewBox, cannot be embedded")
    inner = text[open_tag.end() :].rsplit("</svg>", 1)[0]
    return view_box.group(1), TITLE.sub("", inner).strip()


def doc(view_box: str, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" '
        f'role="img" aria-label="{title}"><title>{title}</title>'
        f"{body}</svg>\n"
    )


def embed(name: str, x: float, y: float, w: float, h: float) -> str:
    """Place a master into the box (x, y, w, h), centred, aspect preserved.

    This is `preserveAspectRatio="xMidYMid meet"` written out by hand,
    because the nested viewport that would express it is not rendered by
    ImageMagick. The scale comes from the master's own viewBox, so a master
    whose geometry changes still lands correctly.
    """
    view_box, inner = master(name)
    min_x, min_y, vw, vh = (float(t) for t in view_box.replace(",", " ").split())
    scale = min(w / vw, h / vh)
    dx = x + (w - vw * scale) / 2 - min_x * scale
    dy = y + (h - vh * scale) / 2 - min_y * scale
    return f'<g transform="translate({dx:g} {dy:g}) scale({scale:g})">{inner}</g>'


DARK_SCHEME_BLOCK = re.compile(
    r"@media\s*\(prefers-color-scheme\s*:\s*dark\)\s*\{(?:[^{}]|\{[^{}]*\})*\}",
    re.I,
)


def pin_light(markup: str) -> str:
    """Drop `prefers-color-scheme: dark` rules, keeping the light defaults.

    `favicon.svg` adapts its outline per scheme, which is right for an SVG a
    browser renders live and impossible for an .ico, which carries fixed
    pixels. Baking the choice here rather than leaning on the renderer: a
    `color-scheme: light` wrapper does NOT stop headless Chrome matching the
    dark rule, which it did — producing an off-white outline that vanished
    against a pale tab bar, leaving two floating dots.
    """
    return DARK_SCHEME_BLOCK.sub("", markup)


def normalise(markup: str) -> str:
    """Collapse markup to a form no formatter can change.

    Prettier reflows `app.html` and writes `<path … />` where this emits
    `<path …/>`, plus newlines between elements. Both are whitespace, but
    only at tag boundaries — so collapsing runs is not enough, the spaces
    adjacent to `<`, `>` and `/>` have to go too. Without this, prettier and
    this script rewrite each other on alternate runs and the drift gate
    flags a brand change that never happened.
    """
    text = " ".join(markup.split())
    text = re.sub(r"\s*/>", "/>", text)
    text = re.sub(r"\s+>", ">", text)
    return re.sub(r">\s+<", "><", text)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"  {path.relative_to(ROOT)}  ({len(text.encode()):,} B)")


def build_svgs() -> None:
    print("SVG compositions:")

    # The plain logo: mark on its light disc. 500x500 and a 200-radius circle
    # reproduce what the previous asset used, so anything sizing on the
    # viewBox keeps working. The mark spans 230 units — inside the disc with
    # room for the stroke, which would otherwise clip against the edge.
    write(
        LOGO_DIR / "logo-plain.svg",
        doc(
            "0 0 500 500",
            f'<circle cx="250" cy="250" r="200" fill="{GROUND}"/>'
            # 320, not 230: the mark's art spans 88% of its own box, so an
            # embed of 320 puts ~282 units of art inside a 400-unit disc —
            # just within the inscribed square (400/√2 ≈ 283), so the nodes
            # reach the edge without the diagonal poking out. At 230 it sat
            # at 57% of the disc and read as a small mark on a big white
            # circle.
            # Nudged 14 units UP from geometric centre. The house is
            # bottom-heavy — a pointed apex against a wide base and two
            # lower nodes — so centring it by its bounding box leaves it
            # sitting low in the disc. Optical centring is what the eye
            # reads as centred.
            + embed("enoiko-mark.svg", 90, 76, 320, 320),
            "Enoiko",
        ),
    )

    # Maskable: Android crops this to an arbitrary shape, so the background
    # is full-bleed and the art stays inside the central 80% safe zone. The
    # mark spans 300 of 500 units (60%), which survives a circular crop.
    write(
        LOGO_DIR / "logo-maskable.svg",
        doc(
            "0 0 500 500",
            f'<rect width="500" height="500" fill="{GROUND}"/>'
            + embed("enoiko-mark.svg", 100, 100, 300, 300),
            "Enoiko",
        ),
    )

    # Open Graph card. 1200x630 is the size every scraper expects; the
    # lockup is centred at 900 wide, which leaves the art clear of the
    # crops Twitter and Slack apply to the short edges.
    lock_w, lock_h = 900, 900 * 1396 / 4561
    write(
        LOGO_DIR / "og-image.svg",
        doc(
            "0 0 1200 630",
            f'<rect width="1200" height="630" fill="{GROUND}"/>'
            + embed("enoiko-logo.svg", (1200 - lock_w) / 2, (630 - lock_h) / 2, lock_w, lock_h),
            "Enoiko",
        ),
    )

    # The SVG favicon the browser actually uses. `rel="icon"
    # type="image/svg+xml"` outranks `favicon.ico` everywhere that supports
    # it, so without this the tab showed `logo-plain.svg` — the disc form —
    # and the carefully simplified .ico was never displayed.
    #
    # Copied from the master WITH its `prefers-color-scheme` rule intact:
    # unlike an .ico, an SVG favicon is re-rendered live, so the outline can
    # follow the browser's theme. That is the one place the adaptive master
    # pays off.
    shutil.copyfile(BRAND / "favicon.svg", LOGO_DIR / "favicon.svg")
    print("  frontend/static/logo/favicon.svg  (copy of brand/favicon.svg)")

    # Safari's pinned-tab icon is MASKED to a single colour, so it must be a
    # monochrome silhouette on transparency — handing it the full-colour
    # mark gives an unpredictable flattening. Everything becomes solid
    # black; Safari recolours it from the link's `color` attribute.
    view_box, inner = master("favicon.svg")
    mono = re.sub(r'fill="#[0-9a-fA-F]{6}"', 'fill="#000"', inner)
    mono = re.sub(r'stroke:#[0-9a-fA-F]{6}', 'stroke:#000', mono)
    mono = DARK_SCHEME_BLOCK.sub("", mono)
    mono = mono.replace('class="w"', 'class="w" stroke="#000"')
    write(LOGO_DIR / "favicon-mask.svg", doc(view_box, mono, "Enoiko"))

    # The docs site shows the same disc as the SPA. A copy rather than a
    # symlink: VitePress publishes `public/` verbatim and a symlink would
    # not survive the static deploy.
    shutil.copyfile(LOGO_DIR / "logo-plain.svg", ROOT / "docs" / "public" / "logo.svg")
    print("  docs/public/logo.svg  (copy of logo-plain.svg)")


CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "chromium",
    "google-chrome",
    "google-chrome-stable",
]


def find_chrome() -> str | None:
    for c in CHROME_CANDIDATES:
        if "/" in c and Path(c).exists():
            return c
        found = shutil.which(c)
        if found:
            return found
    for d in sorted(Path.home().glob("Library/Caches/ms-playwright/chromium-*")):
        exe = d / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium"
        if exe.exists():
            return str(exe)
    return None


def rasterise(chrome: str, src: Path, out: Path, width: int, height: int) -> None:
    """SVG -> PNG at an exact pixel size, via headless Chrome.

    **Not ImageMagick.** Its built-in MSVG engine silently drops
    `<path fill="none" stroke=…>`, which is the slate outline that gives
    this mark both its structure and its contrast — the rasters came out as
    a scatter of orange dots. Measured, not guessed: that construct renders
    to a mean pixel value of exactly 1.0 (blank) while filled paths,
    circles and lines all draw.

    The SVG is wrapped in an HTML page with exact dimensions rather than
    screenshotted directly, because Chrome otherwise uses the SVG's
    intrinsic size — these masters carry only a viewBox, so it falls back
    to 300x150 and crops.

    `color-scheme: light` is pinned deliberately: `favicon.svg` adapts its
    outline via `prefers-color-scheme`, headless Chrome reports dark, and an
    .ico cannot carry both. Light gives the slate outline, which reads on
    the pale tab bars of both themes.
    """
    html = out.with_suffix(".tmp.html")
    svg = src.read_text(encoding="utf-8")
    html.write_text(
        "<!doctype html><meta charset=utf-8>"
        "<style>:root{color-scheme:light}"
        "html,body{margin:0;padding:0;background:transparent}"
        f"svg{{display:block;width:{width}px;height:{height}px}}</style>{svg}",
        encoding="utf-8",
    )
    try:
        subprocess.run(
            [
                chrome, "--headless", "--disable-gpu", "--hide-scrollbars",
                "--force-color-profile=srgb",
                "--default-background-color=00000000",
                f"--window-size={width},{height}",
                f"--screenshot={out}", f"file://{html}",
            ],
            check=True, capture_output=True,
        )
    finally:
        html.unlink(missing_ok=True)
    print(f"  {out.relative_to(ROOT)}  ({out.stat().st_size:,} B)")


def build_rasters() -> None:
    chrome = find_chrome()
    if not chrome:
        print(
            "\nNo Chrome/Chromium found — SVGs written, rasters skipped.\n"
            "  ImageMagick cannot stand in: its MSVG engine drops the mark's\n"
            "  outline entirely. Install Chrome, or run Playwright's:\n"
            "    (cd tests/e2e && npx playwright install chromium)"
        )
        return
    print(f"\nRasters (via {Path(chrome).name}):")
    rasterise(chrome, LOGO_DIR / "logo-maskable.svg", LOGO_DIR / "maskable-192.png", 192, 192)
    rasterise(chrome, LOGO_DIR / "logo-maskable.svg", LOGO_DIR / "maskable-512.png", 512, 512)
    # Apple applies rounded corners but no mask, so this uses the disc.
    rasterise(chrome, LOGO_DIR / "logo-plain.svg", LOGO_DIR / "apple-touch-icon.png", 180, 180)
    rasterise(chrome, LOGO_DIR / "og-image.svg", LOGO_DIR / "og-image.png", 1200, 630)
    # README logo at a column width. The committed one was 2.4 MB.
    rasterise(chrome, BRAND / "enoiko-logo.svg", ROOT / "images" / "enoiko-logo.png", 960, 294)

    # favicon.ico carries 16/32/48 so clients fetching `/favicon.ico`
    # directly get a real ICO — `ocs_handler.rs` advertises that URL to
    # NextCloud clients. Rendered per size rather than downscaled from one,
    # so the 16px keeps its outline instead of smearing.
    ico = ROOT / "frontend" / "static" / "favicon.ico"
    # Straight from `brand/favicon.svg` — the simplified master: a thicker
    # outline and two circles rather than the full mark's six, which is what
    # survives at 16px. No disc and no intermediate composition; the master
    # is already the icon.
    #
    # The one transform is `pin_light`: the master adapts its outline via
    # `prefers-color-scheme`, an .ico carries fixed pixels, and headless
    # Chrome reports dark — which rendered an off-white outline that vanished
    # against a pale tab bar.
    src = ico.with_name("favicon-src.tmp.svg")
    src.write_text(pin_light((BRAND / "favicon.svg").read_text(encoding="utf-8")), encoding="utf-8")
    sizes = []
    try:
        for n in (48, 32, 16):
            png = ico.with_name(f"favicon-{n}.tmp.png")
            rasterise(chrome, src, png, n, n)
            sizes.append(png)
    finally:
        src.unlink(missing_ok=True)
    subprocess.run(["magick", *map(str, sizes), str(ico)], check=True)
    for png in sizes:
        png.unlink(missing_ok=True)
    print(f"  frontend/static/favicon.ico  ({ico.stat().st_size:,} B)")



# ── Inlined copies ──────────────────────────────────────────────────────────
# Some consumers cannot use <img src>, so the glyph has to live in their
# markup. Each marks a region; this rewrites what is between the markers, so
# `brand/` stays the one source even where the bytes are duplicated.
#
#   <!-- brand:mark:start -->…generated…<!-- brand:mark:end -->
#
# The consumer keeps the wrapper's attributes (id, size, aria) in the table
# below rather than in its own file, so every inline copy's shape is visible
# in one place instead of drifting five ways.
def markers(kind: str) -> tuple[str, str]:
    """A file may host more than one region — `app.html` holds both the
    splash glyph and the no-JavaScript wordmark."""
    return f"<!-- brand:{kind}:start -->", f"<!-- brand:{kind}:end -->"

INLINE_SITES: list[tuple[str, str, str, bool, str]] = [
    # The splash paints before any JS runs, so an <img> would be a second
    # request on the critical path — the whole point of inlining it.
    # INNER ONLY: the splash's <svg> also carries the animated orbit, which
    # is loader chrome and hand-written in both this file and
    # `LoaderMark.svelte`. Only the glyph comes from the master.
    ("frontend/src/app.html", "enoiko-mark.svg", "", True, "glyph"),
    # Askama-rendered magic-link pages. Served from routes that do not mount
    # the SPA's static tree, so a relative <img src> would 404; all four
    # were byte-identical copies of the same stale glyph.
    *(
        (f"templates/magic_link/{name}.html", "enoiko-mark.svg", 'class="brand-mark"', False, "mark")
        for name in (
            "page_generic_error",
            "page_expired_or_used",
            "page_cross_browser_confirm",
            "page_resend_confirmation",
        )
    ),
]


def inline_mark(
    path: str, master_name: str, attrs: str, inner_only: bool = False, kind: str = "mark"
) -> None:
    file = ROOT / path
    text = file.read_text(encoding="utf-8")
    MARK_START, MARK_END = markers(kind)
    start, end = text.find(MARK_START), text.find(MARK_END)
    if start == -1 or end == -1:
        raise SystemExit(
            f"{path}: no {MARK_START} / {MARK_END} markers.\n"
            "  Wrap the inline <svg> in them once; this keeps it in step after that."
        )
    view_box, inner = master(master_name)
    if kind == "glyph":
        outline = re.search(r'<path[^>]*\bd="([^"]+)"', inner)
        if not outline:
            raise SystemExit(f"{master_name}: no outline path to inline")
        inner = (
            '<path id="app-splash__glyph" '
            'transform="translate(60 56.6) scale(0.62) translate(-60 -60)" '
            f'd="{outline.group(1)}"/>'
        )
    if "wordmark" in master_name:
        inner = inner.replace('fill="#2b3a4a"', 'fill="currentColor"')
    svg = (
        inner
        if inner_only
        else f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" {attrs}>{inner}</svg>'
    )
    current = text[start + len(MARK_START) : end]
    # Formatters own the whitespace inside these regions; this owns the
    # glyph. Comparing with whitespace collapsed means prettier can reflow
    # `app.html` without this rewriting it on the next run, and vice versa.
    if normalise(current) == normalise(svg):
        print(f"  {path} (already current)")
        return
    file.write_text(
        text[: start + len(MARK_START)] + svg + text[end:], encoding="utf-8"
    )
    print(f"  {path}")


def disc_exports() -> str:
    """The mark on its ground disc — the same composition as `logo-plain.svg`.

    The sidebar wants the disc form, and building it in the component would
    mean the geometry (320 of 500, nudged 14 up) living in two places that
    could drift. Exporting it from the single composition keeps the inline
    copy and the file byte-identical in shape.
    """
    inner = f'<circle cx="250" cy="250" r="200" fill="{GROUND}"/>' + embed(
        "enoiko-mark.svg", 90, 76, 320, 320
    )
    return (
        "\n/** The mark on its ground disc — same geometry as logo-plain.svg. */\n"
        'export const BRAND_DISC_VIEWBOX = "0 0 500 500";\n'
        f"export const BRAND_DISC_INNER = {inner!r};\n"
    )


def wordmark_exports() -> str:
    """The wordmark, with the letters switched to `currentColor`.

    The master paints them slate (`#2b3a4a`), which is right for a standalone
    asset and wrong inside the UI — it would stay dark on a dark background.
    Inheriting the surrounding text colour makes one wordmark work in both
    themes; the i-dot keeps its ember so the brand accent survives.

    This replaces the hand-split `<span>Eno</span>iko` treatments, where the
    product name was markup rather than type: five copies, each a chance to
    letter it differently, and invisible to any search for the brand name
    because a tag sat in the middle of the word.
    """
    view_box, inner = master("enoiko-wordmark.svg")
    inner = inner.replace('fill="#2b3a4a"', 'fill="currentColor"')
    return (
        "\n/** The `enoiko` wordmark, as outlines — no webfont needed. */\n"
        f"export const BRAND_WORDMARK_VIEWBOX = {view_box!r};\n".replace("'", '"')
        + f"export const BRAND_WORDMARK_INNER = {inner!r};\n"
    )


def build_ts_module() -> None:
    """Emit the Svelte side's shared constants from the same master.

    `frontend/src/lib/icons/brandMark.ts` already existed as the place new
    code imports the glyph from — it was simply hand-maintained, and held
    the old cloud path. Generating it closes the loop: components import it,
    `app.html` and the askama templates get the markup inlined, and all of
    them come from `brand/enoiko-mark.svg`.

    Three exports because consumers need different shapes of the same art:
    the full inner markup for anything drawing the whole mark, the outline
    path alone for a single-path consumer such as a stroke-animated loader,
    and the viewBox both need.
    """
    view_box, inner = master("enoiko-mark.svg")
    outline = re.search(r'<path[^>]*\bd="([^"]+)"', inner)
    if not outline:
        raise SystemExit("enoiko-mark.svg: no <path d=…> to use as the outline")
    out = ROOT / "frontend" / "src" / "lib" / "icons" / "brandMark.ts"
    out.write_text(
        "// GENERATED by scripts/helpers/make-brand-assets.py — do not edit.\n"
        "// Source: brand/enoiko-mark.svg. Run `just brand-assets` after changing it.\n"
        "//\n"
        "// Components import from here. `src/app.html` and the askama\n"
        "// magic-link pages cannot — they render before or without any bundle —\n"
        "// so the same master is inlined into them by the same script, and\n"
        "// `check-brand-drift.mjs` asserts all of it still agrees.\n"
        "\n"
        f"export const BRAND_MARK_VIEWBOX = {view_box!r};\n".replace("'", '"')
        + "\n/** The whole mark: outline, connectors and nodes. */\n"
        f"export const BRAND_MARK_INNER = {inner!r};\n".replace("\\'", "'")
        + "\n/** The outline alone, for a single-path consumer such as the loader. */\n"
        f"export const BRAND_MARK_PATH = {outline.group(1)!r};\n".replace("'", '"')
        + disc_exports()
        + wordmark_exports(),
        encoding="utf-8",
    )
    print(f"  {out.relative_to(ROOT)}")


def build_inlines() -> None:
    print("\nInlined copies:")
    for path, master_name, attrs, inner_only, kind in INLINE_SITES:
        inline_mark(path, master_name, attrs, inner_only, kind=kind)
    # The no-JavaScript fallback cannot import `Wordmark.svelte` any more
    # than the splash can import `BrandGlyph.svelte` — that page renders
    # with no bundle at all, which is the entire point of it.
    inline_mark(
        "frontend/src/app.html",
        "enoiko-wordmark.svg",
        'class="noscript-wordmark" role="img" aria-label="Enoiko"',
        kind="wordmark",
    )


def main() -> int:
    if not BRAND.is_dir():
        raise SystemExit(f"no masters at {BRAND}")
    build_svgs()
    print("\nShared constants:")
    build_ts_module()
    build_inlines()
    if "--svg-only" not in sys.argv:
        build_rasters()
    print("\nDone. Review the diff before committing — these are the assets users see.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
