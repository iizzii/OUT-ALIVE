"""Real Natural Earth 110m GeoJSON vector map & national flag-color backdrop renderer."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from src.geo.countries import CountryInfo, get_country

_DEFAULT_GEOJSON = Path(__file__).resolve().parents[2] / "assets" / "geo" / "world_countries.geojson"


def _hex_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "#3B82F6").strip().lstrip("#")
    if len(s) != 6:
        return (59, 130, 246)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _mercator_y(lat_deg: float) -> float:
    clamped = max(-78.0, min(78.0, float(lat_deg)))
    rad = math.radians(clamped)
    return math.log(math.tan(math.pi / 4.0 + rad / 2.0))


def _ring_centroid(ring: list[tuple[float, float]]) -> tuple[float, float]:
    if not ring:
        return (0.0, 0.0)
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return (sum(lons) / len(lons), sum(lats) / len(lats))


def _ring_bbox(ring: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return (min(lons), min(lats), max(lons), max(lats))


@functools.lru_cache(maxsize=2)
def _load_world_features(geojson_path: str = str(_DEFAULT_GEOJSON)) -> list[dict[str, Any]]:
    path = Path(geojson_path)
    if not path.exists():
        raise FileNotFoundError(f"Natural Earth GeoJSON asset not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    features: list[dict[str, Any]] = []
    for feat in data.get("features") or []:
        props = feat.get("properties") or {}
        iso2 = str(props.get("ISO_A2_EH") or props.get("ISO_A2") or "").strip().upper()
        if iso2 in ("", "-99"):
            iso2 = str(props.get("WB_A2") or props.get("POSTAL") or "").strip().upper()
        if iso2 == "-99":
            iso2 = ""
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        rings: list[list[tuple[float, float]]] = []
        if gtype == "Polygon" and coords:
            rings.append([(float(p[0]), float(p[1])) for p in coords[0]])
        elif gtype == "MultiPolygon":
            for poly in coords:
                if poly and poly[0]:
                    rings.append([(float(p[0]), float(p[1])) for p in poly[0]])
        if rings:
            features.append({
                "iso2": iso2,
                "name": str(props.get("NAME") or props.get("ADMIN") or ""),
                "rings": rings,
            })
    return features


def _compute_viewport(
    features: list[dict[str, Any]],
    target_iso2s: list[str],
    width: int,
    height: int,
    *,
    min_lon_span: float = 24.0,
) -> tuple[float, float, float, float]:
    """Compute Mercator viewport ``(lon_min, lon_max, my_min, my_max)`` matching canvas aspect."""
    aspect = width / float(height)
    target_set = {c.upper() for c in target_iso2s if c}
    selected_lons: list[float] = []
    selected_lats: list[float] = []

    if target_set:
        for feat in features:
            iso2 = feat["iso2"]
            if iso2 not in target_set:
                continue
            cinfo = get_country(iso2)
            # Keep mainland rings near canonical country coordinates (avoids overseas islands/antimeridian stretch)
            candidate_rings = []
            if cinfo is not None:
                for ring in feat["rings"]:
                    clon, clat = _ring_centroid(ring)
                    if abs(clon - cinfo.lon) <= 32.0 and abs(clat - cinfo.lat) <= 26.0:
                        candidate_rings.append(ring)
            if not candidate_rings:
                # Fallback: pick largest ring by coordinate count
                candidate_rings = [max(feat["rings"], key=len)]
            for ring in candidate_rings:
                x0, y0, x1, y1 = _ring_bbox(ring)
                selected_lons.extend([x0, x1])
                selected_lats.extend([y0, y1])

        # Also include canonical pins for small nations (e.g., SG, QA, BH) absent from 110m polygons
        for iso2 in target_set:
            cinfo = get_country(iso2)
            if cinfo is not None:
                selected_lons.extend([cinfo.lon - 3.5, cinfo.lon + 3.5])
                selected_lats.extend([cinfo.lat - 3.0, cinfo.lat + 3.0])

    if not selected_lons or not selected_lats:
        # Global world overview
        lon_c = 15.0
        lon_span = 260.0 if aspect > 1.0 else 155.0
        my_c = _mercator_y(16.0)
        my_span = math.radians(lon_span) / aspect
        return (lon_c - lon_span / 2.0, lon_c + lon_span / 2.0, my_c - my_span / 2.0, my_c + my_span / 2.0)

    lon_min, lon_max = min(selected_lons), max(selected_lons)
    lat_min, lat_max = max(-72.0, min(selected_lats)), min(75.0, max(selected_lats))
    my_min, my_max = _mercator_y(lat_min), _mercator_y(lat_max)

    lon_c = (lon_min + lon_max) / 2.0
    my_c = (my_min + my_max) / 2.0

    # Add clean editorial breathing margin around highlighted country/countries
    lon_span = max(min_lon_span, (lon_max - lon_min) * 1.95)
    my_span = max(math.radians(min_lon_span * 0.72), (my_max - my_min) * 1.95)

    # Enforce exact Mercator isotropic scale matching target canvas aspect ratio
    rad_lon_span = math.radians(lon_span)
    if (rad_lon_span / my_span) < aspect:
        rad_lon_span = my_span * aspect
        lon_span = math.degrees(rad_lon_span)
    else:
        my_span = rad_lon_span / aspect

    return (
        lon_c - lon_span / 2.0,
        lon_c + lon_span / 2.0,
        my_c - my_span / 2.0,
        my_c + my_span / 2.0,
    )


def _draw_natural_earth_map(
    *,
    target_iso2s: list[str],
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int],
    high_contrast_viewport: bool,
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    features = _load_world_features()
    target_set = {c.upper() for c in target_iso2s if c}
    target_infos: list[CountryInfo] = [c for iso in target_iso2s if (c := get_country(iso)) is not None]

    # National flag color palette tinting (primary + secondary blended softly into studio midnight)
    if target_infos:
        p_rgb = _hex_rgb(target_infos[0].flag_primary)
        s_rgb = _hex_rgb(target_infos[0].flag_secondary)
        # Avoid pure white/black overwhelming the accent highlight
        if sum(p_rgb) > 680 or sum(p_rgb) < 45:
            p_rgb = _hex_rgb(accent_hex)
        if sum(s_rgb) > 680 or sum(s_rgb) < 45:
            s_rgb = _hex_rgb(accent_hex)
    else:
        p_rgb = _hex_rgb(accent_hex)
        s_rgb = (24, 58, 112)

    accent_rgb = _hex_rgb(accent_hex)
    base = Image.new("RGBA", (w, h), (9, 14, 26, 255))
    draw = ImageDraw.Draw(base)

    # Subtle ambient national-flag gradient backdrop (scrimmed dark for guaranteed contrast)
    tint_strength = 0.17 if high_contrast_viewport else 0.13
    for y in range(0, h, 4):
        fy = y / float(h)
        mix_r = p_rgb[0] * (1.0 - fy) + s_rgb[0] * fy
        mix_g = p_rgb[1] * (1.0 - fy) + s_rgb[1] * fy
        mix_b = p_rgb[2] * (1.0 - fy) + s_rgb[2] * fy
        r = int(min(255, 8 + 7 * (1.0 - fy) + mix_r * tint_strength))
        g = int(min(255, 13 + 9 * (1.0 - fy) + mix_g * tint_strength))
        b = int(min(255, 24 + 14 * (1.0 - fy) + mix_b * tint_strength))
        draw.rectangle([0, y, w, min(h, y + 4)], fill=(r, g, b, 255))

    lon_min, lon_max, my_min, my_max = _compute_viewport(
        features,
        list(target_set),
        w,
        h,
        min_lon_span=20.0 if high_contrast_viewport else 32.0,
    )
    lon_span = max(1e-5, lon_max - lon_min)
    my_span = max(1e-5, my_max - my_min)

    def _proj(lon: float, lat: float) -> tuple[float, float]:
        px = (lon - lon_min) / lon_span * w
        py = (my_max - _mercator_y(lat)) / my_span * h
        return (px, py)

    # Sleek studio dark cartography — ZERO harsh coordinate wireframe grid lines!
    # Pass 1: Draw all non-target Natural Earth countries cleanly in muted broadcast slate
    land_fill = (20, 31, 50, 220) if high_contrast_viewport else (16, 25, 42, 170)
    land_border = (52, 72, 104, 155) if high_contrast_viewport else (38, 56, 84, 95)
    for feat in features:
        if feat["iso2"] in target_set:
            continue
        for ring in feat["rings"]:
            pts = [_proj(lon, lat) for lon, lat in ring]
            if len(pts) < 3:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) < -40 or min(xs) > w + 40 or max(ys) < -40 or min(ys) > h + 40:
                continue
            draw.polygon(pts, fill=land_fill, outline=land_border)

    # Pass 2: Highlight exact target country/countries with crisp glowing flag-tinted vector boundaries
    hl_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(hl_layer)
    for feat in features:
        if feat["iso2"] not in target_set:
            continue
        cinfo = get_country(feat["iso2"])
        hl_col = _hex_rgb(cinfo.flag_primary) if cinfo else accent_rgb
        if sum(hl_col) < 55 or sum(hl_col) > 700:
            hl_col = accent_rgb
        fill_alpha = 142 if high_contrast_viewport else 80
        border_col = (
            min(255, int(hl_col[0] * 0.7 + 75)),
            min(255, int(hl_col[1] * 0.7 + 75)),
            min(255, int(hl_col[2] * 0.7 + 75)),
            245,
        )
        for ring in feat["rings"]:
            pts = [_proj(lon, lat) for lon, lat in ring]
            if len(pts) < 3:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) < -40 or min(xs) > w + 40 or max(ys) < -40 or min(ys) > h + 40:
                continue
            hdraw.polygon(pts, fill=(*hl_col, fill_alpha))
            hdraw.line([*pts, pts[0]], fill=border_col, width=3 if high_contrast_viewport else 2)

    # Pass 3: Subtle bilateral connector arc + compact glowing location pin (ZERO giant flat circles!)
    pin_pts: list[tuple[float, float]] = []
    for cinfo in target_infos:
        px, py = _proj(cinfo.lon, cinfo.lat)
        if 12 <= px <= w - 12 and 12 <= py <= h - 12:
            pin_pts.append((px, py))

    if len(pin_pts) == 2:
        hdraw.line([pin_pts[0], pin_pts[1]], fill=(*accent_rgb, 185), width=2)

    pin_outer = 16 if high_contrast_viewport else 12
    pin_mid = 8 if high_contrast_viewport else 6
    pin_core = 4 if high_contrast_viewport else 3
    for px, py in pin_pts:
        hdraw.ellipse([px - pin_outer, py - pin_outer, px + pin_outer, py + pin_outer], fill=(*accent_rgb, 48), outline=(*accent_rgb, 165), width=2)
        hdraw.ellipse([px - pin_mid, py - pin_mid, px + pin_mid, py + pin_mid], fill=(*accent_rgb, 155), outline=(255, 255, 255, 235), width=2)
        hdraw.ellipse([px - pin_core, py - pin_core, px + pin_core, py + pin_core], fill=(255, 255, 255, 255))

    composited = Image.alpha_composite(base, hl_layer)
    composited.convert("RGB").save(out_path, format="JPEG", quality=92)
    return out_path


def render_newsroom_studio_backdrop(
    *,
    primary_hex: str,
    secondary_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1080, 1920),
    highlight_iso2s: list[str] | None = None,
) -> Path:
    """Render a layered dark TV newsroom studio backdrop (architectural depth + glowing LED columns + faint glass-wall map)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    p_rgb = _hex_rgb(primary_hex)
    s_rgb = _hex_rgb(secondary_hex)

    # 1. Subtle studio architectural depth gradient (deep navy/slate studio room with soft ceiling wash)
    base = Image.new("RGBA", (w, h), (7, 11, 22, 255))
    draw = ImageDraw.Draw(base)
    for y in range(0, h, 4):
        fy = y / float(h)
        # Soft radial studio warmth near upper-center video wall, darker behind desk
        wall_glow = math.exp(-((fy - 0.34) ** 2) / 0.085)
        r = int(min(255, 7 + 8 * wall_glow + s_rgb[0] * 0.14 * (1.0 - fy * 0.6) + p_rgb[0] * 0.07 * wall_glow))
        g = int(min(255, 11 + 10 * wall_glow + s_rgb[1] * 0.14 * (1.0 - fy * 0.6) + p_rgb[1] * 0.07 * wall_glow))
        b = int(min(255, 22 + 16 * wall_glow + s_rgb[2] * 0.18 * (1.0 - fy * 0.6) + p_rgb[2] * 0.07 * wall_glow))
        draw.rectangle([0, y, w, min(h, y + 4)], fill=(r, g, b, 255))

    # 2. Architectural studio glass wall panels (subtle vertical frosted glass bay reflections, NOT a wireframe grid)
    panel_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(panel_layer)
    for px in (180, 360, 720, 900):
        pdraw.line([(px, 0), (px, int(h * 0.72))], fill=(255, 255, 255, 10), width=2)
    # Soft recessed ceiling architectural truss horizon bar
    pdraw.rectangle([0, 128, w, 134], fill=(*s_rgb, 48))
    pdraw.rectangle([0, 134, w, 138], fill=(*p_rgb, 65))

    # 3. Faint world-map glass wall reflection across mid-upper studio wall
    features = _load_world_features()
    target_set = {c.upper() for c in (highlight_iso2s or []) if c}
    lon_min, lon_max, my_min, my_max = _compute_viewport(features, [], w, int(h * 0.52), min_lon_span=200.0)
    lon_span = max(1e-5, lon_max - lon_min)
    my_span = max(1e-5, my_max - my_min)
    map_top = int(h * 0.14)
    map_h = int(h * 0.44)
    for feat in features:
        is_hl = feat["iso2"] in target_set
        f_col = (*p_rgb, 42) if is_hl else (150, 180, 220, 14)
        o_col = (*p_rgb, 78) if is_hl else (160, 190, 230, 22)
        for ring in feat["rings"]:
            pts = [
                ((lon - lon_min) / lon_span * w, map_top + (my_max - _mercator_y(lat)) / my_span * map_h)
                for lon, lat in ring
            ]
            if len(pts) >= 3:
                pdraw.polygon(pts, fill=f_col, outline=o_col)

    # 4. Glowing vertical architectural LED light strips along left & right studio walls
    for strip_x, col in ((14, p_rgb), (w - 22, p_rgb), (28, s_rgb), (w - 32, s_rgb)):
        # Soft outer bloom
        for rad, alpha in ((22, 16), (12, 28), (5, 55)):
            pdraw.rectangle([strip_x - rad, 140, strip_x + 6 + rad, int(h * 0.78)], fill=(*col, alpha))
        pdraw.rectangle([strip_x, 140, strip_x + 5, int(h * 0.78)], fill=(*col, 190))

    # Horizontal studio ambient accent glow strip tucked cleanly between captions & anchor silhouette (y ~ 1148..1152)
    for gy_off, alpha in ((20, 14), (10, 28), (3, 55)):
        pdraw.rectangle([48, 1148 - gy_off, w - 48, 1152 + gy_off], fill=(*p_rgb, alpha))
    pdraw.rectangle([48, 1148, w - 48, 1152], fill=(*p_rgb, 175))

    composited = Image.alpha_composite(base, panel_layer)
    composited.convert("RGB").save(out_path, format="JPEG", quality=93)
    return out_path


def render_country_backdrop_map(
    iso2s: list[str],
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1350, 2400),
) -> Path:
    """Render a subtle dark flag-tinted Natural Earth vector world map backdrop for 9:16 canvas."""
    return _draw_natural_earth_map(
        target_iso2s=iso2s,
        accent_hex=accent_hex,
        out_path=out_path,
        size=size,
        high_contrast_viewport=False,
    )


def render_country_viewport_map(
    iso2s: list[str],
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1064, 600),
) -> Path:
    """Render a sharp zoomed 16:9 Natural Earth vector map fallback for the story visual viewport (no harsh grid)."""
    return _draw_natural_earth_map(
        target_iso2s=iso2s,
        accent_hex=accent_hex,
        out_path=out_path,
        size=size,
        high_contrast_viewport=True,
    )
