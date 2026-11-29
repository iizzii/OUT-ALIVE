"""Stage 4: Licensed image sourcing (Wikimedia Commons) + Data Card fallback."""

from __future__ import annotations

import hashlib
import json
import textwrap
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

ALLOWED_LICENSES = {"cc0", "public domain", "cc by", "cc-by", "cc by-sa", "cc-by-sa"}
_ALLOWED_IMAGE_HOSTS = ("upload.wikimedia.org", "commons.wikimedia.org")


@dataclass
class VerifiedImage:
    path: Path
    source_url: str
    author: str
    license_name: str
    is_data_card: bool = False


def _is_allowed_license(lic: str) -> bool:
    low = lic.lower()
    return any(tok in low for tok in ALLOWED_LICENSES)


def _load_font(size: int, *, prefer_devanagari: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    deva_fonts = [
        Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
        Path("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf"),
    ]
    latin_fonts = [
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ]
    candidates = [*deva_fonts, *latin_fonts] if prefer_devanagari else [*latin_fonts, *deva_fonts]
    for candidate in candidates:
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def search_wikimedia_commons(
    query: str,
    cache_dir: Path = Path("cache/images"),
    limit: int = 3,
    timeout: float = 10.0,
) -> list[VerifiedImage]:
    """Search Wikimedia Commons for openly licensed images matching `query`."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    params = urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": 6,
        "gsrlimit": limit * 2,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1080,
        "format": "json",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    results: list[VerifiedImage] = []
    try:
        req = Request(url, headers={"User-Agent": "News246Bot/1.0"})
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            meta = info.get("extmetadata") or {}
            lic = (meta.get("LicenseShortName") or {}).get("value", "")
            author = (meta.get("Artist") or {}).get("value", "Wikimedia Commons")
            img_url = str(info.get("thumburl") or info.get("url") or "").strip()
            parsed = urlparse(img_url)
            if (
                not img_url
                or parsed.scheme != "https"
                or parsed.hostname not in _ALLOWED_IMAGE_HOSTS
                or not _is_allowed_license(lic)
            ):
                continue
            h = hashlib.sha256(img_url.encode("utf-8")).hexdigest()[:16]
            out_path = cache_dir / f"{h}.jpg"
            if not out_path.exists():
                img_req = Request(img_url, headers={"User-Agent": "News246Bot/1.0"})
                with urlopen(img_req, timeout=timeout) as r:
                    raw = r.read(15 * 1024 * 1024)
                out_path.write_bytes(raw)
                # Verify downloaded bytes decode as a real, sufficiently sharp image
                try:
                    with Image.open(out_path) as im:
                        if im.width < 480 or im.height < 320:
                            out_path.unlink(missing_ok=True)
                            continue
                        im.convert("RGB").save(out_path, format="JPEG", quality=92)
                except Exception:
                    out_path.unlink(missing_ok=True)
                    continue
            results.append(VerifiedImage(path=out_path, source_url=img_url, author=author[:80], license_name=lic))
            if len(results) >= limit:
                break
    except Exception:
        return results
    return results


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    s = str(hex_color or "#3B82F6").strip().lstrip("#")
    if len(s) != 6:
        return (59, 130, 246)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


# Stylized continent polygons in normalized [0..1, 0..1] world-map coordinates
_CONTINENT_POLYGONS: dict[str, list[tuple[float, float]]] = {
    "AMERICAS_N": [
        (0.08, 0.16), (0.28, 0.14), (0.34, 0.24), (0.29, 0.38),
        (0.23, 0.45), (0.17, 0.44), (0.12, 0.34),
    ],
    "AMERICAS_S": [
        (0.24, 0.49), (0.34, 0.54), (0.36, 0.68), (0.30, 0.84),
        (0.25, 0.80), (0.23, 0.62),
    ],
    "EUROPE": [
        (0.45, 0.17), (0.58, 0.15), (0.61, 0.27), (0.55, 0.34),
        (0.46, 0.33), (0.44, 0.25),
    ],
    "AFRICA": [
        (0.45, 0.37), (0.57, 0.38), (0.62, 0.50), (0.57, 0.72),
        (0.51, 0.74), (0.45, 0.55),
    ],
    "MIDDLE_EAST": [
        (0.57, 0.33), (0.66, 0.33), (0.67, 0.44), (0.60, 0.46), (0.56, 0.40),
    ],
    "ASIA": [
        (0.61, 0.15), (0.87, 0.18), (0.91, 0.33), (0.84, 0.48),
        (0.74, 0.50), (0.67, 0.43), (0.61, 0.30),
    ],
    "OCEANIA": [
        (0.78, 0.62), (0.90, 0.63), (0.92, 0.75), (0.82, 0.77), (0.77, 0.70),
    ],
}

_REGION_BEACON_COORDS: dict[str, tuple[float, float]] = {
    "EUROPE": (0.52, 0.25),
    "ASIA": (0.77, 0.34),
    "MIDDLE EAST": (0.61, 0.39),
    "AMERICAS": (0.23, 0.36),
    "AFRICA": (0.53, 0.53),
    "GLOBAL": (0.54, 0.36),
}


def generate_region_map_visual(
    region_tag: str,
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1400, 2488),
) -> VerifiedImage:
    """Render a zero-text broadcast editorial world radar map focused on *region_tag*."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    accent = _hex_to_rgb(accent_hex)
    reg = str(region_tag or "GLOBAL").upper()
    bx_norm, by_norm = _REGION_BEACON_COORDS.get(reg, _REGION_BEACON_COORDS["GLOBAL"])

    # Map viewport occupies upper-middle broadcast canvas cleanly
    map_top = int(h * 0.16)
    map_h = int(h * 0.46)
    bx = int(w * bx_norm)
    by = map_top + int(map_h * by_norm)

    base = Image.new("RGBA", (w, h), (9, 14, 26, 255))
    draw = ImageDraw.Draw(base)

    # Rich studio vertical gradient + ambient accent wash
    for y in range(0, h, 4):
        frac = y / float(h)
        r = int(8 + 10 * (1.0 - frac) + accent[0] * 0.08 * (1.0 - abs(frac - 0.38)))
        g = int(13 + 12 * (1.0 - frac) + accent[1] * 0.08 * (1.0 - abs(frac - 0.38)))
        b = int(24 + 18 * (1.0 - frac) + accent[2] * 0.10 * (1.0 - abs(frac - 0.38)))
        draw.rectangle([0, y, w, min(h, y + 4)], fill=(min(255, r), min(255, g), min(255, b), 255))

    # Cartographic editorial grid lines
    grid_col = (255, 255, 255, 18)
    for gx in range(0, w, 100):
        draw.line([(gx, 0), (gx, h)], fill=grid_col, width=1)
    for gy in range(0, h, 100):
        draw.line([(0, gy), (w, gy)], fill=grid_col, width=1)

    # Stylized world continents (active region highlighted with accent tint)
    active_keys = {
        "EUROPE": {"EUROPE"},
        "ASIA": {"ASIA", "OCEANIA"},
        "MIDDLE EAST": {"MIDDLE_EAST"},
        "AMERICAS": {"AMERICAS_N", "AMERICAS_S"},
        "AFRICA": {"AFRICA"},
        "GLOBAL": set(_CONTINENT_POLYGONS.keys()),
    }.get(reg, set(_CONTINENT_POLYGONS.keys()))

    for poly_name, pts in _CONTINENT_POLYGONS.items():
        scaled = [(int(px * w), map_top + int(py * map_h)) for px, py in pts]
        if poly_name in active_keys:
            fill_c = (
                int(accent[0] * 0.42 + 22),
                int(accent[1] * 0.42 + 28),
                int(accent[2] * 0.42 + 40),
                215,
            )
            outline_c = (*accent, 235)
        else:
            fill_c = (28, 38, 58, 175)
            outline_c = (72, 92, 124, 150)
        draw.polygon(scaled, fill=fill_c, outline=outline_c)

    # Glowing broadcast radar rings + crosshairs centered on active region beacon
    for rad, alpha in ((340, 22), (240, 38), (150, 62), (82, 110), (36, 175)):
        draw.ellipse(
            [bx - rad, by - rad, bx + rad, by + rad],
            fill=(*accent, max(8, alpha // 3)),
            outline=(*accent, alpha),
            width=3,
        )
    draw.line([(0, by), (w, by)], fill=(*accent, 52), width=2)
    draw.line([(bx, 0), (bx, h)], fill=(*accent, 52), width=2)
    draw.ellipse([bx - 14, by - 14, bx + 14, by + 14], fill=(255, 255, 255, 255))

    base.convert("RGB").save(out_path, format="JPEG", quality=92)
    return VerifiedImage(
        path=out_path,
        source_url=f"map://{reg.lower().replace(' ', '_')}",
        author="News246 Graphics",
        license_name="Editorial Map",
        is_data_card=False,
    )


def generate_data_card(
    headline: str,
    source_name: str,
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1080, 1920),
) -> VerifiedImage:
    """Generate a clean branded data card fallback when no licensed photo is available."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (15, 20, 32))
    draw = ImageDraw.Draw(img)
    use_hi = any("\u0900" <= ch <= "\u097f" for ch in headline)
    title_font = _load_font(56, prefer_devanagari=use_hi)
    sub_font = _load_font(32, prefer_devanagari=False)
    draw.rectangle([80, 340, size[0] - 80, 354], fill=accent_hex)
    lines = textwrap.wrap(headline[:120], width=24)[:4]
    y = 400
    for line in lines:
        draw.text((80, y), line, fill=(255, 255, 255), font=title_font)
        y += 72
    draw.text((80, y + 28), f"Source: {source_name}", fill=(180, 195, 215), font=sub_font)
    img.save(out_path, quality=92)
    return VerifiedImage(
        path=out_path,
        source_url="generated://data-card",
        author=source_name,
        license_name="Generated Data Card",
        is_data_card=True,
    )
