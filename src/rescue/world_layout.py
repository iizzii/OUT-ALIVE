"""Persistent World Templates: single source of truth for world geometry, semantic zones & camera framing.

Every OUT ALIVE story is rendered as ONE continuous wide cutaway world (2400 x 1220 virtual units)
viewed through a moving virtual camera (1080 x 1220 viewport, stage y = 220..1440 on screen).

This module owns:
  * The 5 procedural world templates (paths, zones, label anchors, art keypoints) shipped to stage.html
  * Semantic zone physics metadata (surface / underground / underwater / sky / water_surface)
  * Story continuity resolution (persistent entity states across beats, zero teleporting)
  * Deterministic camera auto-framing (cam_x, cam_y, cam_zoom) per beat
"""

from __future__ import annotations

import copy
import math
from typing import Any

from src.rescue.config import (
    AIR_ASSETS,
    BELOW_GROUND_KINDS,
    LAND_VEHICLES,
    SURFACE_ONLY_ASSETS,
    TRAVEL_VERBS,
    VESSEL_ASSETS,
    WORLD_TYPES,
)

WORLD_W = 2400
WORLD_H = 1220
VIEW_W = 1080
VIEW_H = 1220
MIN_ZOOM = 0.85
MAX_ZOOM = 2.6
DEFAULT_ZOOM = 1.05

ZONE_KINDS: tuple[str, ...] = ("surface", "underground", "underwater", "sky", "water_surface")

# ---------------------------------------------------------------------------
# World templates
#   paths: {id: {type: ground|air|vertical, pts|x+y0+y1}}
#     ground -> x-monotonic polyline; actors stand with feet flush on y(x)
#     air    -> x-monotonic flight line; actors hover centered
#     vertical -> fixed x shaft from y0 (top) to y1 (bottom); actors hang centered on a cable
#   zones: {id: {kind, path, span:[a,b] (x for ground/air, y for vertical), float, approach}}
#     float    -> actors swim/hover centered instead of standing
#     approach -> side rescuers arrive from ("left"/"right"); survivors pack on the far side
#   links: path junctions [{a, b, x, y}] used for collision-free routing between paths
#   anchors: tiny architectural map-label anchors (placed in rock/sky where no actors stand)
#   ground_line: outer sky/earth boundary (rain is clipped strictly ABOVE this line)
# ---------------------------------------------------------------------------
WORLD_LAYOUTS: dict[str, dict[str, Any]] = {
    "cave_cutaway": {
        "world_type": "cave_cutaway",
        "px_per_m": 44.0,
        "surface_y": 340,
        "ground_line": [[-900, 346], [0, 346], [150, 343], [240, 340], [380, 340], [500, 338],
                        [800, 342], [1100, 336], [1400, 340], [1800, 334], [2200, 340], [2400, 344], [3300, 344]],
        "paths": {
            "surface": {"type": "ground", "pts": [[-900, 346], [0, 346], [150, 343], [240, 340], [380, 340],
                                                  [500, 338], [800, 342], [1100, 336], [1400, 340], [1800, 334],
                                                  [2200, 340], [2400, 344], [3300, 344]]},
            "cave": {"type": "ground", "pts": [[240, 348], [380, 470], [520, 600], [700, 760], [820, 900],
                                               [1000, 960], [1150, 975], [1300, 960], [1480, 900], [1600, 800],
                                               [1700, 700], [1760, 680], [2260, 680]]},
            "sky": {"type": "air", "pts": [[-900, 150], [3300, 150]]},
        },
        "art": {
            # The roof dips into a tight sump choke (x ~930..1370, ~110 units of headroom): once
            # water_level >= 0.55 the water touches the rock ceiling and the exit is sealed underwater.
            # The refuge chamber roof sits low (~200 units) for claustrophobic framing.
            "cave_ceiling": [[380, 340], [520, 390], [700, 550], [820, 690], [930, 800], [1040, 852],
                             [1150, 862], [1260, 855], [1370, 815], [1480, 735], [1600, 610], [1700, 520],
                             [1760, 488], [2000, 466], [2260, 460]],
            "seal_level": 0.55,
            "choke_x0": 930,
            "choke_x1": 1370,
            "end_wall_x": 2300,
            "water_dry_y": 990,
            "water_full_y": 700,
        },
        "links": [{"a": "surface", "b": "cave", "x": 240, "y": 344}],
        "zones": {
            "surface_left": {"kind": "surface", "path": "surface", "span": [470, 1180], "approach": "left"},
            "surface_right": {"kind": "surface", "path": "surface", "span": [1320, 2250], "approach": "left"},
            "cave_entrance": {"kind": "underground", "path": "cave", "span": [300, 560], "approach": "left"},
            "cave_passage": {"kind": "underground", "path": "cave", "span": [560, 800], "approach": "left"},
            "flooded_sump": {"kind": "underwater", "path": "cave", "span": [860, 1440], "float": True,
                             "approach": "left"},
            "dry_ledge": {"kind": "underground", "path": "cave", "span": [1800, 2230], "approach": "left"},
            "sky_path": {"kind": "sky", "path": "sky", "span": [300, 2200], "float": True, "approach": "left"},
        },
        "anchors": {
            "surface": {"x": 1540, "y": 292, "text": "SURFACE"},
            "cave_entrance": {"x": 150, "y": 410, "text": "CAVE ENTRANCE"},
            "flooded_passage": {"x": 1150, "y": 1040, "text": "FLOODED PASSAGE"},
            "dry_ledge": {"x": 2010, "y": 745, "text": "DRY LEDGE"},
        },
        "roles": {"survivor": "dry_ledge", "rescue_base": "surface_left", "underwater": "flooded_sump",
                  "sky": "sky_path", "surface": "surface_left", "underground": "cave_entrance", "exit": "cave_entrance"},
    },
    "tunnel_collapse": {
        "world_type": "tunnel_collapse",
        "px_per_m": 40.0,
        "surface_y": 860,
        "ground_line": [[-900, 860], [320, 860], [320, 560], [520, 420], [800, 300], [1100, 200], [1400, 170],
                        [1700, 215], [1900, 240], [2200, 280], [2400, 300], [3300, 320]],
        "paths": {
            "road": {"type": "ground", "pts": [[-900, 860], [0, 860], [2260, 860]]},
            "ridge": {"type": "ground", "pts": [[320, 560], [520, 420], [800, 300], [1100, 200], [1400, 170],
                                                [1700, 215], [1900, 240], [2200, 280], [2400, 300], [3300, 320]]},
            "drill_shaft": {"type": "vertical", "x": 1880, "y0": 238, "y1": 860},
            "sky": {"type": "air", "pts": [[-900, 110], [3300, 110]]},
        },
        "art": {
            "portal_x": 320,
            "bore_top": 580,
            "bore_bottom": 860,
            "bore_end_x": 2260,
            "collapse_x0": 950,
            "collapse_x1": 1350,
            "drill_x": 1880,
        },
        "links": [
            {"a": "ridge", "b": "drill_shaft", "x": 1880, "y": 238},
            {"a": "drill_shaft", "b": "road", "x": 1880, "y": 860},
        ],
        "zones": {
            "surface_left": {"kind": "surface", "path": "road", "span": [20, 290], "approach": "left"},
            "tunnel_left": {"kind": "underground", "path": "road", "span": [420, 900], "approach": "left"},
            "collapse_zone": {"kind": "underground", "path": "road", "span": [960, 1340], "approach": "left"},
            "tunnel_trapped": {"kind": "underground", "path": "road", "span": [1560, 2220], "approach": "left"},
            "drill_zone": {"kind": "surface", "path": "ridge", "span": [1700, 2060], "approach": "left"},
            "surface_right": {"kind": "surface", "path": "ridge", "span": [2100, 2380], "approach": "left"},
            "sky_path": {"kind": "sky", "path": "sky", "span": [200, 2200], "float": True, "approach": "left"},
        },
        "anchors": {
            "surface": {"x": 640, "y": 220, "text": "SURFACE"},
            "tunnel_portal": {"x": 170, "y": 930, "text": "TUNNEL PORTAL"},
            "collapse_zone": {"x": 1150, "y": 935, "text": "COLLAPSE ZONE"},
            "trapped_chamber": {"x": 1890, "y": 935, "text": "TRAPPED WORKERS"},
        },
        "roles": {"survivor": "tunnel_trapped", "rescue_base": "tunnel_left", "underwater": "tunnel_left",
                  "sky": "sky_path", "surface": "surface_left", "underground": "tunnel_left", "exit": "surface_left"},
    },
    "shaft_vertical": {
        "world_type": "shaft_vertical",
        "px_per_m": 36.0,
        "surface_y": 262,
        "ground_line": [[-900, 262], [3300, 262]],
        "paths": {
            "surface": {"type": "ground", "pts": [[-900, 262], [3300, 262]]},
            "shaft": {"type": "vertical", "x": 1060, "y0": 262, "y1": 1150},
            "chamber": {"type": "ground", "pts": [[820, 1150], [1420, 1150]]},
            "rescue_bore": {"type": "vertical", "x": 1340, "y0": 262, "y1": 1150},
            "sky": {"type": "air", "pts": [[-900, 110], [3300, 110]]},
        },
        "art": {
            "shaft_x": 1060,
            "shaft_half_w": 46,
            "bore_x": 1340,
            "bore_half_w": 40,
            "chamber_x0": 820,
            "chamber_x1": 1420,
            "chamber_top": 920,
            "chamber_floor": 1150,
            "water_dry_y": 1160,
            "water_full_y": 960,
        },
        "links": [
            {"a": "surface", "b": "shaft", "x": 1060, "y": 262},
            {"a": "shaft", "b": "chamber", "x": 1060, "y": 1150},
            {"a": "surface", "b": "rescue_bore", "x": 1340, "y": 262},
            {"a": "rescue_bore", "b": "chamber", "x": 1340, "y": 1150},
        ],
        "zones": {
            "surface_left": {"kind": "surface", "path": "surface", "span": [300, 900], "approach": "right"},
            "shaft_top": {"kind": "surface", "path": "surface", "span": [960, 1180], "approach": "left"},
            "surface_right": {"kind": "surface", "path": "surface", "span": [1460, 2150], "approach": "left"},
            "shaft_mid": {"kind": "underground", "path": "shaft", "span": [520, 820], "approach": "left"},
            "rescue_bore": {"kind": "underground", "path": "rescue_bore", "span": [450, 950], "approach": "left"},
            "shaft_bottom": {"kind": "underground", "path": "chamber", "span": [860, 1300], "approach": "right"},
            "sky_path": {"kind": "sky", "path": "sky", "span": [300, 2100], "float": True, "approach": "left"},
        },
        "anchors": {
            "surface": {"x": 1800, "y": 205, "text": "SURFACE"},
            "shaft": {"x": 900, "y": 640, "text": "SHAFT"},
            "refuge_chamber": {"x": 1120, "y": 1195, "text": "REFUGE CHAMBER"},
            "rescue_bore": {"x": 1500, "y": 700, "text": "RESCUE BORE"},
        },
        "roles": {"survivor": "shaft_bottom", "rescue_base": "surface_left", "underwater": "shaft_bottom",
                  "sky": "sky_path", "surface": "surface_left", "underground": "shaft_mid", "exit": "shaft_top"},
    },
    "water_aviation": {
        "world_type": "water_aviation",
        "px_per_m": 21.0,
        "surface_y": 650,
        "ground_line": [[-900, 650], [3300, 650]],
        "paths": {
            "water": {"type": "ground", "pts": [[-900, 650], [3300, 650]]},
            "dock": {"type": "ground", "pts": [[-900, 602], [420, 602]]},
            "underwater": {"type": "ground", "pts": [[-900, 930], [3300, 930]]},
            "sky": {"type": "air", "pts": [[-900, 270], [3300, 270]]},
        },
        "art": {"waterline_y": 650, "dock_x0": 0, "dock_x1": 420, "dock_y": 602},
        "links": [{"a": "dock", "b": "water", "x": 420, "y": 626}],
        "zones": {
            "sky_path": {"kind": "sky", "path": "sky", "span": [200, 2200], "float": True, "approach": "left"},
            "shore_left": {"kind": "surface", "path": "dock", "span": [60, 390], "approach": "right"},
            "water_left": {"kind": "water_surface", "path": "water", "span": [540, 980], "approach": "left"},
            "water_surface": {"kind": "water_surface", "path": "water", "span": [1080, 1880], "approach": "left"},
            "water_right": {"kind": "water_surface", "path": "water", "span": [1940, 2340], "approach": "right"},
            "underwater": {"kind": "underwater", "path": "underwater", "span": [500, 2000], "float": True,
                           "approach": "left"},
        },
        "anchors": {
            "river": {"x": 1200, "y": 1080, "text": "RIVER"},
            "skyline": {"x": 1900, "y": 470, "text": "CITY SKYLINE"},
            "flight_path": {"x": 600, "y": 190, "text": "FLIGHT PATH"},
        },
        "roles": {"survivor": "water_surface", "rescue_base": "water_left", "underwater": "underwater",
                  "sky": "sky_path", "surface": "shore_left", "underground": "water_surface", "exit": "shore_left"},
    },
    "mountain_canyon": {
        "world_type": "mountain_canyon",
        "px_per_m": 34.0,
        "surface_y": 760,
        "ground_line": [[-900, 760], [0, 760], [860, 760], [930, 1100], [1120, 1100], [1190, 800], [1420, 720],
                        [1520, 560], [1960, 540], [2060, 660], [2400, 700], [3300, 700]],
        "paths": {
            "terrain": {"type": "ground", "pts": [[-900, 760], [0, 760], [860, 760], [930, 1100], [1120, 1100],
                                                  [1190, 800], [1420, 720], [1520, 560], [1960, 540],
                                                  [2060, 660], [2400, 700], [3300, 700]]},
            "sky": {"type": "air", "pts": [[-900, 170], [3300, 170]]},
        },
        "art": {"crevasse_x0": 860, "crevasse_x1": 1190, "crevasse_floor": 1100},
        "links": [],
        "zones": {
            "surface_left": {"kind": "surface", "path": "terrain", "span": [120, 780], "approach": "right"},
            "crevasse_bottom": {"kind": "underground", "path": "terrain", "span": [950, 1100], "approach": "left"},
            "high_ledge": {"kind": "surface", "path": "terrain", "span": [1560, 1940], "approach": "left"},
            "slope_right": {"kind": "surface", "path": "terrain", "span": [2080, 2380], "approach": "left"},
            "sky_path": {"kind": "sky", "path": "sky", "span": [300, 2200], "float": True, "approach": "left"},
        },
        "anchors": {
            "summit": {"x": 1720, "y": 120, "text": "SUMMIT RIDGE"},
            "crevasse": {"x": 1025, "y": 1165, "text": "CREVASSE"},
            "high_ledge": {"x": 1750, "y": 615, "text": "HIGH LEDGE"},
            "base_camp": {"x": 450, "y": 835, "text": "BASE CAMP"},
        },
        "roles": {"survivor": "crevasse_bottom", "rescue_base": "surface_left", "underwater": "crevasse_bottom",
                  "sky": "sky_path", "surface": "surface_left", "underground": "crevasse_bottom", "exit": "surface_left"},
    },
    "urban_disaster": {
        "world_type": "urban_disaster",
        "px_per_m": 34.0,
        "surface_y": 760,
        "ground_line": [[-900, 760], [880, 760], [1040, 610], [1200, 520], [1360, 600], [1520, 760], [3300, 760]],
        "paths": {
            "street": {"type": "ground", "pts": [[-900, 760], [880, 760], [1040, 610], [1200, 520], [1360, 600],
                                                 [1520, 760], [3300, 760]]},
            "pocket": {"type": "ground", "pts": [[1110, 760], [1560, 760]]},
            "sky": {"type": "air", "pts": [[-900, 140], [3300, 140]]},
        },
        "art": {"pile_x0": 880, "pile_x1": 1520, "pocket_x0": 1100, "pocket_x1": 1310, "pocket_top": 636,
                "street_y": 760, "breach_x1": 1560, "breach_top": 676},
        "links": [{"a": "street", "b": "pocket", "x": 1560, "y": 760}],
        "zones": {
            "street_left": {"kind": "surface", "path": "street", "span": [150, 820], "approach": "left"},
            "rubble_top": {"kind": "surface", "path": "street", "span": [1100, 1300], "approach": "right"},
            "void_pocket": {"kind": "underground", "path": "pocket", "span": [1120, 1300], "approach": "right"},
            "street_right": {"kind": "surface", "path": "street", "span": [1620, 2300], "approach": "left"},
            "sky_path": {"kind": "sky", "path": "sky", "span": [300, 2200], "float": True, "approach": "left"},
        },
        "anchors": {
            "collapsed_building": {"x": 1200, "y": 430, "text": "COLLAPSED BUILDING"},
            "void_pocket": {"x": 1205, "y": 825, "text": "VOID POCKET"},
            "street": {"x": 480, "y": 825, "text": "STREET"},
        },
        "roles": {"survivor": "void_pocket", "rescue_base": "street_right", "underwater": "street_left",
                  "sky": "sky_path", "surface": "street_right", "underground": "void_pocket", "exit": "street_right"},
    },
}

# Legacy seed / backdrop theme names -> world templates
LEGACY_THEME_TO_WORLD: dict[str, str] = {
    "cave_underwater": "cave_cutaway",
    "tunnel_cross_section": "tunnel_collapse",
    "road_impact": "tunnel_collapse",
    "shaft_vertical": "shaft_vertical",
    "flood_street": "water_aviation",
    "fire_building": "tunnel_collapse",
    "mountain_ridge": "mountain_canyon",
    "urban_collapse": "urban_disaster",
    "earthquake": "urban_disaster",
    "building_collapse": "urban_disaster",
    "underground_shaft": "shaft_vertical",
    "storm_water": "water_aviation",
    "vehicle_collapse": "tunnel_collapse",
    "fire_smoke": "tunnel_collapse",
}


def normalize_world_type(value: str | None, *fallbacks: str | None) -> str:
    """Return a valid world_type from an LLM value, seed theme hint, or crisis theme (in priority order)."""
    for cand in (value, *fallbacks):
        key = str(cand or "").strip().lower()
        if key in WORLD_TYPES:
            return key
        if key in LEGACY_THEME_TO_WORLD:
            return LEGACY_THEME_TO_WORLD[key]
    return "cave_cutaway"


def get_world_layout(world_type: str) -> dict[str, Any]:
    """Deep copy of the world template (shipped verbatim to stage.html as payload.worldLayout)."""
    wt = normalize_world_type(world_type)
    layout = copy.deepcopy(WORLD_LAYOUTS[wt])
    layout["width"] = WORLD_W
    layout["height"] = WORLD_H
    layout["view_w"] = VIEW_W
    layout["view_h"] = VIEW_H
    return layout


def world_zone_names(world_type: str) -> tuple[str, ...]:
    return tuple(WORLD_LAYOUTS[normalize_world_type(world_type)]["zones"].keys())


def zone_spec(world_type: str, zone: str) -> dict[str, Any] | None:
    return WORLD_LAYOUTS[normalize_world_type(world_type)]["zones"].get(str(zone or ""))


def zone_kind(world_type: str, zone: str) -> str:
    spec = zone_spec(world_type, zone)
    return str(spec["kind"]) if spec else ""


def _ground_y(pts: list[list[float]], x: float) -> float:
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x0 <= x <= x1:
            u = 0.0 if x1 == x0 else (x - x0) / (x1 - x0)
            return float(y0 + (y1 - y0) * u)
    return float(pts[-1][1])


def zone_point(world_type: str, zone: str, frac: float = 0.5) -> tuple[float, float]:
    """World (x, y) of a zone at fraction along its span (ground feet point / hover centre)."""
    wt = normalize_world_type(world_type)
    layout = WORLD_LAYOUTS[wt]
    spec = layout["zones"].get(zone)
    if spec is None:
        return (WORLD_W / 2.0, WORLD_H / 2.0)
    path = layout["paths"][spec["path"]]
    a, b = spec["span"]
    c = a + (b - a) * max(0.0, min(1.0, frac))
    if path["type"] == "vertical":
        return (float(path["x"]), float(c))
    return (float(c), _ground_y(path["pts"], c))


def zone_bbox(world_type: str, zone: str) -> tuple[float, float, float, float]:
    """Approximate world bbox (x0, y0, x1, y1) occupied by actors standing/hovering in a zone."""
    pts = [zone_point(world_type, zone, f) for f in (0.0, 0.25, 0.5, 0.75, 1.0)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    spec = zone_spec(world_type, zone) or {}
    head = 120 if spec.get("float") else 210
    foot = 120 if spec.get("float") else 50
    return (min(xs) - 90, min(ys) - head, max(xs) + 90, max(ys) + foot)


def default_zone_for(world_type: str, asset_id: str, role: str) -> str:
    """Physically plausible default zone for an asset/role inside a world template."""
    wt = normalize_world_type(world_type)
    roles = WORLD_LAYOUTS[wt]["roles"]
    aid = str(asset_id or "").lower()
    if aid in AIR_ASSETS and aid != "helicopter":
        return roles["sky"]
    if aid in VESSEL_ASSETS:
        for zname, spec in WORLD_LAYOUTS[wt]["zones"].items():
            if spec["kind"] == "water_surface":
                return zname
        return roles["surface"]
    if aid in SURFACE_ONLY_ASSETS or role == "backdrop":
        return roles["surface"] if aid != "helicopter" else roles["surface"]
    if aid in ("diver_swimming", "diver_guiding_survivor"):
        return roles["underwater"]
    if role == "victim":
        return roles["survivor"]
    if role in ("rescuer", "vehicle", "equipment"):
        return roles["rescue_base"]
    if role == "hazard":
        return roles["underground"]
    return roles["rescue_base"]


def physically_valid_zone(world_type: str, asset_id: str, zone: str) -> bool:
    """Zone physics: surface assets never underground/underwater; divers never on dry surface; vessels float."""
    kind = zone_kind(world_type, zone)
    if not kind:
        return False
    aid = str(asset_id or "").lower()
    if aid in SURFACE_ONLY_ASSETS and kind in BELOW_GROUND_KINDS:
        return False
    if aid in SURFACE_ONLY_ASSETS and kind == "sky" and aid not in AIR_ASSETS:
        return False
    # Land vehicles / ground base props are strictly forbidden on open water (must sit on shore_pier / surface)
    if aid in LAND_VEHICLES and kind == "water_surface":
        return False
    if aid in ("diver_swimming", "diver_guiding_survivor", "child_swimming_guided") and kind == "surface":
        return False
    # Hulls float: in worlds that have open water they may only sit on water_surface zones (never on a dock)
    if aid in VESSEL_ASSETS and kind != "water_surface" and any(
        z["kind"] == "water_surface" for z in WORLD_LAYOUTS[normalize_world_type(world_type)]["zones"].values()
    ):
        return False
    return not (aid in VESSEL_ASSETS and kind in ("underground", "sky"))


def nearest_valid_zone(world_type: str, asset_id: str, role: str, zone: str) -> str:
    """Return zone if physically valid, else the closest valid zone (by world distance)."""
    if physically_valid_zone(world_type, asset_id, zone):
        return zone
    wt = normalize_world_type(world_type)
    ref = zone_point(wt, zone) if zone_spec(wt, zone) else zone_point(wt, default_zone_for(wt, asset_id, role))
    best = default_zone_for(wt, asset_id, role)
    best_d = math.inf
    for zname in WORLD_LAYOUTS[wt]["zones"]:
        if not physically_valid_zone(wt, asset_id, zname):
            continue
        px, py = zone_point(wt, zname)
        d = math.hypot(px - ref[0], py - ref[1])
        if d < best_d:
            best, best_d = zname, d
    return best


def clamp_camera(cam_x: float, cam_y: float, zoom: float) -> tuple[float, float, float]:
    """Keep the viewport inside the (sky/rock-extended) world with crisp framing."""
    z = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
    vw = VIEW_W / z
    vh = VIEW_H / z
    x = WORLD_W / 2.0 if vw >= WORLD_W else max(vw / 2.0, min(WORLD_W - vw / 2.0, float(cam_x)))
    y_lo = vh / 2.0 - 180.0
    y_hi = WORLD_H - vh / 2.0 + 40.0
    y = (y_lo + y_hi) / 2.0 if y_lo > y_hi else max(y_lo, min(y_hi, float(cam_y)))
    return (round(x, 1), round(y, 1), round(z, 3))


def auto_frame(
    world_type: str,
    zones: list[str],
    zoom_hint: float | None = None,
    extend_approach: list[str] | None = None,
) -> dict[str, float]:
    """Frame zones crisply (zoom >= 0.85): the FIRST zone is the hero zone and always stays fully in shot.

    Instead of zooming out into a cramped middle band, the camera keeps a phone-friendly zoom and
    biases toward the hero zone; secondary zones are included only as far as the viewport allows.
    `extend_approach` zones get 480 units of extra room on their approach side (arriving rescuers).
    """
    wt = normalize_world_type(world_type)
    valid = [z for z in zones if zone_spec(wt, z)]
    if not valid:
        valid = [WORLD_LAYOUTS[wt]["roles"]["survivor"]]
    boxes = []
    for z in valid:
        x0, y0, x1, y1 = zone_bbox(wt, z)
        if extend_approach and z in extend_approach:
            if (zone_spec(wt, z) or {}).get("approach", "left") == "right":
                x1 += 480
            else:
                x0 -= 480
        boxes.append((x0, y0, x1, y1))
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    fit = min(VIEW_W / max(1.0, (x1 - x0) + 120.0), VIEW_H / max(1.0, (y1 - y0) + 200.0))
    zoom = max(MIN_ZOOM, min(fit, DEFAULT_ZOOM if not zoom_hint else float(zoom_hint)))
    vw = VIEW_W / zoom
    vh = VIEW_H / zoom
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    hx0, hy0, hx1, hy1 = boxes[0]
    # Keep the hero zone fully in frame even when the union does not fit
    if hx1 - hx0 <= vw - 60:
        cx = max(hx1 - vw / 2.0 + 30.0, min(hx0 + vw / 2.0 - 30.0, cx))
    else:
        cx = (hx0 + hx1) / 2.0
    if hy1 - hy0 <= vh - 60:
        cy = max(hy1 - vh / 2.0 + 30.0, min(hy0 + vh / 2.0 - 30.0, cy))
    ccx, ccy, ccz = clamp_camera(cx, cy, zoom)
    return {"x": ccx, "y": ccy, "zoom": ccz}


def camera_contains(camera: dict[str, Any], point: tuple[float, float], margin: float = 40.0) -> bool:
    z = max(0.01, float(camera.get("zoom", 1.0)))
    vw = VIEW_W / z
    vh = VIEW_H / z
    cx = float(camera.get("x", 0))
    cy = float(camera.get("y", 0))
    return (abs(point[0] - cx) <= vw / 2.0 - margin) and (abs(point[1] - cy) <= vh / 2.0 - margin)


def resolve_story_continuity(script: dict[str, Any]) -> list[dict[str, dict[str, Any]]]:
    """Resolve persistent, explicit per-beat entity states (in place) and return them per beat.

    Rules (zero teleporting, zero vanishing):
      * An entity not mentioned in a beat PERSISTS in its previous zone (idle) if it was visible.
      * If an entity was visible in the previous beat in zone A and is now in zone B, its
        `from_zone` is forced to A so stage.html animates it along a collision-free route.
      * Water level continuity: beat N water_level_start == beat N-1 water_level_end.
    """
    entities = {str(e.get("id")): e for e in (script.get("entities") or []) if isinstance(e, dict)}
    beats = [b for b in (script.get("beats") or []) if isinstance(b, dict)]
    prev: dict[str, dict[str, Any]] = {}
    resolved: list[dict[str, dict[str, Any]]] = []
    prev_water_end: float | None = None
    prev_sink_end: float | None = None
    prev_rubble = False
    prev_breach = False

    for beat in beats:
        env = beat.get("environment")
        if not isinstance(env, dict):
            env = {}
            beat["environment"] = env
        if prev_water_end is not None:
            env["water_level_start"] = prev_water_end
        prev_water_end = float(env.get("water_level_end", env.get("water_level_start", 0.0)) or 0.0)
        if prev_sink_end is not None:
            env["vessel_sink_start"] = prev_sink_end
        else:
            env["vessel_sink_start"] = float(env.get("vessel_sink_start", 0.0) or 0.0)
        prev_sink_end = max(
            float(env["vessel_sink_start"]),
            float(env.get("vessel_sink_end", env["vessel_sink_start"]) or 0.0),
        )
        env["vessel_sink_end"] = round(max(0.0, min(1.0, prev_sink_end)), 2)
        # Collapses and breaches are permanent world events once they happen
        if prev_rubble:
            env["rubble_collapsed"] = True
        if prev_breach:
            env["breach_open"] = True
        prev_rubble = bool(env.get("rubble_collapsed", False))
        prev_breach = bool(env.get("breach_open", False))

        explicit: dict[str, dict[str, Any]] = {}
        for st in beat.get("entity_states") or []:
            if isinstance(st, dict) and str(st.get("entity_id")) in entities:
                explicit[str(st["entity_id"])] = st

        cur: dict[str, dict[str, Any]] = {}
        for eid in entities:
            p = prev.get(eid)
            if eid in explicit:
                st = dict(explicit[eid])
                st["visible"] = bool(st.get("visible", True))
                if not st.get("zone") and p:
                    st["zone"] = p["zone"]
                if p and p.get("visible") and st["visible"]:
                    st["from_zone"] = p["zone"] if p["zone"] != st.get("zone") else ""
                elif not st["visible"]:
                    st["from_zone"] = ""
            elif p and p.get("visible"):
                st = {
                    "entity_id": eid,
                    "visible": True,
                    "zone": p["zone"],
                    "from_zone": "",
                    "motion": "huddle_shake" if p.get("motion") == "huddle_shake" else "idle_breathe",
                    "headlamp": bool(p.get("headlamp", False)),
                    "facing": p.get("facing", "auto"),
                    "trigger_p": 0.0,
                    "sfx_cue": "none",
                    "persisted": True,
                }
            else:
                st = {"entity_id": eid, "visible": False, "zone": (p or {}).get("zone", ""), "from_zone": "",
                      "motion": "static_anchor", "headlamp": False, "facing": "auto", "trigger_p": 0.0,
                      "sfx_cue": "none"}
            cur[eid] = st
        beat["entity_states"] = [cur[eid] for eid in entities]
        resolved.append(cur)
        prev = cur
    return resolved


def entity_visible_beat_counts(script: dict[str, Any]) -> dict[str, int]:
    """Number of visual beats each entity is visible in (after continuity resolution on a copy)."""
    tmp = copy.deepcopy(script)
    per_beat = resolve_story_continuity(tmp)
    counts: dict[str, int] = {}
    for beat_states in per_beat:
        for eid, st in beat_states.items():
            if st.get("visible"):
                counts[eid] = counts.get(eid, 0) + 1
    return counts


def active_zones_for_beat(world_type: str, beat: dict[str, Any], entities: dict[str, dict[str, Any]]) -> list[str]:
    """Zones that matter for framing a beat: moving or primary (victim/rescuer/vehicle) visible entities."""
    moving: list[str] = []
    primary: list[str] = []
    for st in beat.get("entity_states") or []:
        if not st.get("visible"):
            continue
        ent = entities.get(str(st.get("entity_id")), {})
        role = str(ent.get("role") or "")
        if role == "backdrop":
            continue
        zone = str(st.get("zone") or "")
        if st.get("from_zone"):
            moving.extend([str(st["from_zone"]), zone])
        elif str(st.get("motion") or "") in TRAVEL_VERBS or role in ("victim", "rescuer"):
            primary.append(zone)
    zones = moving or primary
    seen: list[str] = []
    for z in zones:
        if z and z not in seen and zone_spec(world_type, z):
            seen.append(z)
    return seen
