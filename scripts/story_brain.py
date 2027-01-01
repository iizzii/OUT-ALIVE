#!/usr/bin/env python3
"""OUT-ALIVE 'In This Town' Story Brain, Bundle Validator, & Three.js Asset/Arena Forge."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from llm_router import chat_json, extract_json_object

ROOT = Path(__file__).resolve().parent.parent
ARENAS_FILE = ROOT / "src" / "data" / "custom_arenas.json"
ASSETS_FILE = ROOT / "src" / "data" / "custom_assets.json"
STORIES_DIR = ROOT / "stories"

ENUMS: dict[str, list[str]] = {
    "sets": [
        "suburban_night_street",
        "ceremony_two_doors",
        "living_room_midnight",
        "bedroom_window_midnight",
        "town_square_fog",
        "school_corridor",
        "dark_woods_edge",
        "harbor_lighthouse_cliff",
        "grand_town_plaza",
        "cliffside_bridge_fog",
        "midnight_cemetery_gates",
    ],
    "moods": [
        "sodium_fog_night",
        "moonlight_dread",
        "cozy_warm_unsettling",
        "blood_red_reveal",
        "overcast_liminal_day",
        "christmas_midnight_snow",
        "fluorescent_flicker",
        "golden_hour_dread",
        "storm_blackout",
        "sunrise_relief",
    ],
    "weather": ["none", "snow", "rain", "fog_wisps", "ash_embers", "dust_motes"],
    "voices": [
        "narrator",
        "narrator_female",
        "boy",
        "girl",
        "kid",
        "male",
        "female",
        "dad",
        "mom",
        "parent",
        "elder",
        "elder_female",
        "stranger",
        "ghost",
        "entity",
        "giant",
    ],
    "genders": ["male", "female", "neutral"],
    "age_groups": ["kid", "teen", "adult", "elder", "supernatural"],
    "crowd_behaviors": [
        "stroll",
        "watch_freeze",
        "flee_panic",
        "gather_plaza",
        "chase_active",
        "huddle_fear",
        "silhouettes",
    ],
    "expressions": [
        "deadpan",
        "uneasy",
        "wide_eyed_dread",
        "eerie_smile",
        "hollow_shadow",
        "shocked",
        "crying",
        "suspicious",
        "sleeping",
        "blank_doorman",
        "unsettling_santa",
        "skeletal_santa",
    ],
    "outfits": [
        "kid_hoodie",
        "pajamas_robe",
        "winter_coat",
        "doorman_trench",
        "santa_dark_coat",
        "town_resident",
        "school_uniform",
        "nightgown",
        "detective_coat",
        "shadow_figure",
    ],
    "hairs": ["messy_boy", "parted_short", "bob_cut", "ponytail", "curly_mop", "long_dark", "bald"],
    "hats": ["none", "beanie", "hood_up", "doorman_tophat", "doorman_fedora", "santa_hat", "cap", "winter_ushanka"],
    "accessories": ["none", "red_ribbon", "backpack", "scarf", "glowing_badge"],
    "held_props": [
        "none",
        "flashlight",
        "polaroid_camera",
        "lantern",
        "key",
        "phone_glow",
        "note_paper",
        "gift_box",
        "red_ribbon_coil",
    ],
    "poses": [
        "idle_breathe",
        "walk",
        "run_panic",
        "hide_crouch",
        "peek_lean",
        "open_door",
        "reach_hand",
        "freeze_stiff",
        "point_tremble",
        "look_back",
        "kneel_inspect",
        "tower_loom",
        "turn_slowly",
        "wave_eerie",
        "sit_edge",
        "snap_photo",
    ],
    "cameras": [
        "establishing_wide",
        "medium_narrator",
        "closeup_dread",
        "low_angle_loom",
        "over_shoulder_doors",
        "peek_pov",
        "two_shot_confrontation",
        "twist_snap_zoom",
        "tracking_walk",
        "detail_prop",
        "slow_orbit_reveal",
        "vertigo_dolly",
        "aerial_vista",
        "colossus_low_angle",
        "crowd_pan_wide",
    ],
    "music_beds": [
        "liminal_piano",
        "eerie_music_box",
        "midnight_drone",
        "ticking_dread",
        "winter_hollow",
    ],
    "film_styles": [
        "cinema_3d",
        "vhs_found_footage",
        "security_cam_cctv",
        "analog_horror_35mm",
        "noir_thriller",
    ],
    "sfx": [
        "none",
        "door_creak",
        "midnight_chime",
        "heavy_knock",
        "sub_boom",
        "heartbeat",
        "footsteps_snow",
        "camera_shutter",
        "whisper_wind",
        "ribbon_snap",
        "static_glitch",
        "gasp_sting",
        "clock_tick",
    ],
}

SET_ANCHORS: dict[str, list[str]] = {
    "suburban_night_street": ["center", "left", "right", "near", "far", "sidewalk_left", "sidewalk_right", "lamppost", "sign", "street_mid"],
    "ceremony_two_doors": ["center", "left", "right", "near", "far", "door_red", "door_grey", "doorman_spot"],
    "living_room_midnight": ["center", "left", "right", "near", "far", "couch_behind", "couch_front", "front_door", "tree"],
    "bedroom_window_midnight": ["center", "left", "right", "near", "far", "bed_edge", "window_inside", "window_outside", "clock"],
    "town_square_fog": ["center", "left", "right", "near", "far", "bench", "phone_booth"],
    "school_corridor": ["center", "left", "right", "near", "far", "corridor_far", "padlock_close"],
    "dark_woods_edge": ["center", "left", "right", "near", "far", "woods_edge", "lamppost"],
    "harbor_lighthouse_cliff": ["center", "left", "right", "near", "far", "pier_tip", "promenade", "cliff_base", "boat_dock", "sea_giant"],
    "grand_town_plaza": ["center", "left", "right", "near", "far", "podium", "crowd_center", "alley_left", "alley_right", "clocktower"],
    "cliffside_bridge_fog": ["center", "left", "right", "near", "far", "bridge_mid", "bridge_far", "car_spot", "railing_edge", "abyss_giant"],
    "midnight_cemetery_gates": ["center", "left", "right", "near", "far", "gate_arch", "chapel_steps", "grave_row", "crypt_shadow"],
}

VIRAL_IDEA_SEEDS: list[str] = [
    "In this town, Santa doesn't bring presents—he takes one thing every Christmas and nobody remembers what it was. I took 400 photos of my house and hid behind the couch.",
    "In this town, never answer when someone calls your name after midnight—even if it sounds exactly like your mom from downstairs.",
    "In this town, every house has an extra door upstairs that only appears when it snows. Nobody opens it until the night the heating stops.",
    "In this town, the last bus arrives at 00:00 and the rule is simple: never board if the driver smiles at you.",
    "In this town, everyone wears a paper number on their coat on their 13th birthday. Mine was the only one written in red ink.",
    "In this town, when the streetlamps blink twice, you have ten seconds to look at the floor and never look up—no matter what lands on the roof.",
    "In this town, every kid gets a wooden music box on Halloween. As long as it plays, the tall man outside the fence cannot cross the lawn.",
    "In this town, the school bell rings one extra time at 3:01 PM. Whoever is still in the hallway has to stay as the hall monitor forever.",
]


def load_custom_arenas() -> dict[str, Any]:
    if not ARENAS_FILE.exists():
        return {"version": 1, "arenas": {}}
    try:
        return json.loads(ARENAS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "arenas": {}}


def save_custom_arenas(reg: dict[str, Any]) -> None:
    ARENAS_FILE.parent.mkdir(parents=True, exist_ok=True)
    ARENAS_FILE.write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8")


def load_custom_assets() -> dict[str, Any]:
    if not ASSETS_FILE.exists():
        return {"version": 1, "assets": {}}
    try:
        return json.loads(ASSETS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "assets": {}}


def save_custom_assets(reg: dict[str, Any]) -> None:
    ASSETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    ASSETS_FILE.write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8")


def slugify_id(raw: str, prefix: str = "") -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", (raw or "").strip().lower()).strip("_")
    s = re.sub(r"_+", "_", s) or "item"
    if prefix and not s.startswith(prefix):
        s = f"{prefix}{s}"
    return s[:48]


def _pick_enum(val: Any, allowed: list[str], default: str) -> str:
    s = str(val or "").strip()
    return s if s in allowed else default


def _vec3(val: Any, default: list[float]) -> list[float]:
    if isinstance(val, (list, tuple)) and len(val) == 3:
        try:
            return [round(float(val[0]), 3), round(float(val[1]), 3), round(float(val[2]), 3)]
        except Exception:
            pass
    return list(default)


def _infer_char_voice_meta(c: dict[str, Any], idx: int) -> tuple[str, str, str]:
    """Return consistent (role, gender, age_group) for every character."""
    name_blob = f" {c.get('id', '')} {c.get('name', '')} ".lower()
    raw_role = _pick_enum(c.get("role"), ENUMS["voices"], "boy" if idx == 0 else "entity")
    raw_gender = str(c.get("gender") or "").strip().lower()
    raw_age = str(c.get("age_group") or "").strip().lower()
    hair = str(c.get("hair") or "").lower()
    scale = float(c.get("scale") or (0.86 if idx == 0 else 1.0))

    female_kw = ("mom", "mother", "mama", "girl", "daughter", "sister", "aunt", "grandma", "woman", "lady", "mrs", "ms", "miss", "nurse")
    male_kw = ("dad", "father", "papa", "boy", "son", "brother", "uncle", "grandpa", "mayor", "man", "officer", "sheriff", "sailor", "keeper", "santa", "doorman")
    ghost_kw = ("ghost", "spirit", "phantom", "wraith", "apparition", "whisper", "banshee", "echo", "shade")
    giant_kw = ("giant", "titan", "colossus", "leviathan", "behemoth", "goliath")
    elder_kw = ("grandpa", "grandma", "elder", "old ", "mayor", "keeper", "warden", "priest")

    if raw_gender not in ENUMS["genders"]:
        if any(k in name_blob for k in female_kw) or raw_role in ("mom", "girl", "female", "elder_female"):
            raw_gender = "female"
        elif any(k in name_blob for k in male_kw) or raw_role in ("dad", "boy", "male", "elder"):
            raw_gender = "male"
        elif hair in ("bob_cut", "ponytail", "long_dark"):
            raw_gender = "female"
        elif raw_role in ("entity", "ghost", "giant"):
            raw_gender = "neutral"
        else:
            raw_gender = "male"

    if raw_age not in ENUMS["age_groups"]:
        if scale >= 2.2 or raw_role in ("entity", "ghost", "giant") or any(k in name_blob for k in ghost_kw + giant_kw):
            raw_age = "supernatural"
        elif any(k in name_blob for k in elder_kw) or raw_role in ("elder", "elder_female"):
            raw_age = "elder"
        elif raw_role in ("kid", "boy", "girl") or scale <= 0.88:
            raw_age = "kid"
        else:
            raw_age = "adult"

    # Normalize ambiguous legacy roles ("kid", "parent") to exact gender/type role
    role = raw_role
    if scale >= 2.2 or any(k in name_blob for k in giant_kw):
        role = "giant"
    elif any(k in name_blob for k in ghost_kw):
        role = "ghost"
    elif role == "kid":
        role = "girl" if raw_gender == "female" else "boy"
    elif role == "parent":
        role = "mom" if raw_gender == "female" else "dad"
    elif role == "elder" and raw_gender == "female":
        role = "elder_female"
    return role, raw_gender, raw_age


def _sanitize_crowd(raw_crowd: Any) -> dict[str, Any] | None:
    if not isinstance(raw_crowd, dict):
        return None
    count = max(0, min(24, int(raw_crowd.get("count", 0) or 0)))
    if count <= 0:
        return None
    out: dict[str, Any] = {
        "count": count,
        "behavior": _pick_enum(raw_crowd.get("behavior"), ENUMS["crowd_behaviors"], "stroll"),
        "center": raw_crowd.get("center") if isinstance(raw_crowd.get("center"), (str, list)) else "center",
        "spread_x": max(1.5, min(30.0, float(raw_crowd.get("spread_x", 6.5) or 6.5))),
        "spread_z": max(1.5, min(30.0, float(raw_crowd.get("spread_z", 6.0) or 6.0))),
        "facing_deg": float(raw_crowd.get("facing_deg", 0) or 0),
        "seed": int(raw_crowd.get("seed", 17) or 17),
    }
    if raw_crowd.get("expression") in ENUMS["expressions"]:
        out["expression"] = raw_crowd["expression"]
    if raw_crowd.get("held_prop") in ENUMS["held_props"]:
        out["held_prop"] = raw_crowd["held_prop"]
    return out


def normalize_episode(ep: dict[str, Any]) -> dict[str, Any]:
    """Bulletproof sanitizer guaranteeing Zod schema compliance so Remotion NEVER crashes."""
    now_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    title = str(ep.get("title") or "In This Town, Never Break the Rule").strip()
    ep_id = slugify_id(str(ep.get("id") or f"ep_{now_tag}_{title[:18]}"))
    fmt = "epic" if str(ep.get("format", "")).lower() == "epic" else "punchy"
    fps = 30

    raw_chars = ep.get("characters") or ep.get("cast") or []
    chars: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    for idx, c in enumerate(raw_chars):
        if not isinstance(c, dict):
            continue
        cid = slugify_id(str(c.get("id") or c.get("name") or f"char_{idx+1}"))
        if cid in seen_cids:
            cid = f"{cid}_{idx+1}"
        seen_cids.add(cid)
        role, gender, age_group = _infer_char_voice_meta(c, idx)
        chars.append({
            "id": cid,
            "name": str(c.get("name") or cid.title()),
            "role": role,
            "gender": gender,
            "age_group": age_group,
            "skin_color": str(c.get("skin_color") or c.get("skin") or "#f2c9a6"),
            "shirt_color": str(c.get("shirt_color") or "#2f5282"),
            "pants_color": str(c.get("pants_color") or "#1e2636"),
            "accent_color": str(c.get("accent_color") or "#d62d3b"),
            "hair_color": str(c.get("hair_color") or "#2e2017"),
            "outfit": _pick_enum(c.get("outfit"), ENUMS["outfits"], "kid_hoodie" if age_group == "kid" else "town_resident"),
            "hair": _pick_enum(c.get("hair"), ENUMS["hairs"], "ponytail" if gender == "female" else "messy_boy"),
            "hat": _pick_enum(c.get("hat"), ENUMS["hats"], "none"),
            "accessory": _pick_enum(c.get("accessory"), ENUMS["accessories"], "none"),
            "scale": max(0.6, min(14.0, float(c.get("scale", 0.86 if age_group == "kid" else 1.0) or 0.9))),
        })

    if not chars:
        chars.append({
            "id": "kid",
            "name": "Eli",
            "role": "boy",
            "gender": "male",
            "age_group": "kid",
            "skin_color": "#f2c9a6",
            "shirt_color": "#2f5282",
            "pants_color": "#1e2636",
            "accent_color": "#d62d3b",
            "hair_color": "#2e2017",
            "outfit": "kid_hoodie",
            "hair": "messy_boy",
            "hat": "none",
            "accessory": "none",
            "scale": 0.85,
        })
        seen_cids.add("kid")

    chars_by_id = {c["id"]: c for c in chars}

    default_cid = chars[0]["id"]
    raw_shots = ep.get("shots") or []
    shots: list[dict[str, Any]] = []
    cursor_f = 0

    for idx, s in enumerate(raw_shots):
        if not isinstance(s, dict):
            continue
        text = str(s.get("text") or "").strip()
        if not text:
            continue
        wc = max(4, len(text.split()))
        est_frames = max(65, int(round((wc / 2.55 + 0.35) * fps)))
        sf_i = int(s["start_frame"]) if isinstance(s.get("start_frame"), (int, float)) and s["start_frame"] >= cursor_f else cursor_f
        ef_i = int(s["end_frame"]) if isinstance(s.get("end_frame"), (int, float)) and s["end_frame"] > sf_i + 15 else (sf_i + est_frames - 1)
        cursor_f = ef_i + 1

        actors_out: list[dict[str, Any]] = []
        for a in s.get("actors") or []:
            if not isinstance(a, dict):
                continue
            aid = slugify_id(str(a.get("id") or default_cid))
            if aid not in seen_cids:
                aid = default_cid
            a_item: dict[str, Any] = {
                "id": aid,
                "anchor": a.get("anchor") if isinstance(a.get("anchor"), (str, list)) else "center",
                "offset": _vec3(a.get("offset"), [0, 0, 0]),
                "facing_deg": float(a.get("facing_deg", 0) or 0),
                "head_yaw_deg": float(a.get("head_yaw_deg", 0) or 0),
                "head_pitch_deg": float(a.get("head_pitch_deg", 0) or 0),
                "pose": _pick_enum(a.get("pose"), ENUMS["poses"], "idle_breathe"),
                "expression": _pick_enum(a.get("expression"), ENUMS["expressions"], "uneasy"),
                "held_prop": _pick_enum(a.get("held_prop"), ENUMS["held_props"], "none"),
            }
            if a.get("accessory_override") in ENUMS["accessories"]:
                a_item["accessory_override"] = a["accessory_override"]
            if isinstance(a.get("motion"), dict):
                m = a["motion"]
                a_item["motion"] = {
                    "from_anchor": m.get("from_anchor", a_item["anchor"]),
                    "to_anchor": m.get("to_anchor", a_item["anchor"]),
                    "start_prog": max(0.0, min(1.0, float(m.get("start_prog", 0) or 0))),
                    "end_prog": max(0.05, min(1.0, float(m.get("end_prog", 1) or 1))),
                    "speed": max(0.2, min(4.0, float(m.get("speed", 1) or 1))),
                }
            actors_out.append(a_item)

        extra_props_out: list[dict[str, Any]] = []
        for pr in s.get("extra_props") or []:
            if not isinstance(pr, dict) or not pr.get("asset_id"):
                continue
            extra_props_out.append({
                "asset_id": str(pr["asset_id"]).strip(),
                "anchor": pr.get("anchor") if isinstance(pr.get("anchor"), (str, list)) else "center",
                "offset": _vec3(pr.get("offset"), [0, 0, -1.0]),
                "scale": max(0.2, min(5.0, float(pr.get("scale", 1.0) or 1.0))),
                "rot_y_deg": float(pr.get("rot_y_deg", 0) or 0),
            })

        ss_in = s.get("scene_state") if isinstance(s.get("scene_state"), dict) else {}
        ss_out: dict[str, Any] = {
            "red_door_open": max(0.0, min(1.0, float(ss_in.get("red_door_open", 0) or 0))),
            "grey_door_open": max(0.0, min(1.0, float(ss_in.get("grey_door_open", 0) or 0))),
            "front_door_open": max(0.0, min(1.0, float(ss_in.get("front_door_open", 0) or 0))),
            "window_glow": max(0.0, min(2.0, float(ss_in.get("window_glow", 1) if ss_in.get("window_glow") is not None else 1))),
            "lamp_flicker": bool(ss_in.get("lamp_flicker", False)),
            "clock_time": str(ss_in.get("clock_time") or "11:59")[:5],
            "reveal_shadow_outside": bool(ss_in.get("reveal_shadow_outside", False)),
            "searchlight_on": bool(ss_in.get("searchlight_on", True)) if ss_in.get("searchlight_on") is not None else True,
            "blackout": bool(ss_in.get("blackout", False)),
        }
        if ss_in.get("sign_text"):
            ss_out["sign_text"] = str(ss_in["sign_text"])[:32]
        if ss_in.get("camera_flash_prog") is not None:
            ss_out["camera_flash_prog"] = max(0.0, min(1.0, float(ss_in["camera_flash_prog"])))

        voice = _pick_enum(s.get("voice"), ENUMS["voices"], "narrator")
        speaker_id = str(s.get("speaker_id") or "").strip() or None
        if speaker_id and speaker_id not in seen_cids:
            speaker_id = None
        if speaker_id and voice not in ("narrator", "narrator_female"):
            sp_char = chars_by_id.get(speaker_id)
            if sp_char:
                voice = sp_char["role"]

        crowd_out = _sanitize_crowd(s.get("crowd"))

        shot_obj: dict[str, Any] = {
            "id": f"s{idx+1:02d}",
            "act": max(1, min(5, int(s.get("act", 1) or 1))),
            "set": _pick_enum(s.get("set"), ENUMS["sets"], "suburban_night_street"),
            "mood": _pick_enum(s.get("mood"), ENUMS["moods"], _pick_enum(ep.get("mood"), ENUMS["moods"], "sodium_fog_night")),
            "weather": _pick_enum(s.get("weather"), ENUMS["weather"], _pick_enum(ep.get("weather"), ENUMS["weather"], "fog_wisps")),
            "start_frame": sf_i,
            "end_frame": ef_i,
            "voice": voice,
            "text": text,
            "emphasis_words": [str(w) for w in (s.get("emphasis_words") or [])[:4] if str(w).strip()],
            "words": s.get("words") if isinstance(s.get("words"), list) else [],
            "camera": _pick_enum(s.get("camera"), ENUMS["cameras"], "medium_narrator"),
            "dolly_strength": max(-0.4, min(0.5, float(s.get("dolly_strength", 0.14) or 0.14))),
            "dutch_deg": max(-18.0, min(18.0, float(s.get("dutch_deg", 0) or 0))),
            "shake_strength": max(0.0, min(1.0, float(s.get("shake_strength", 0) or 0))),
            "sfx": _pick_enum(s.get("sfx"), ENUMS["sfx"], "none"),
            "sfx_at_prog": max(0.0, min(1.0, float(s.get("sfx_at_prog", 0.12) or 0.12))),
            "scene_state": ss_out,
            "actors": actors_out,
            "extra_props": extra_props_out,
        }
        if crowd_out:
            shot_obj["crowd"] = crowd_out
        if s.get("custom_arena"):
            shot_obj["custom_arena"] = str(s["custom_arena"]).strip()
        if speaker_id:
            shot_obj["speaker_id"] = speaker_id
        if s.get("focus_actor") and slugify_id(str(s["focus_actor"])) in seen_cids:
            shot_obj["focus_actor"] = slugify_id(str(s["focus_actor"]))
        elif actors_out:
            shot_obj["focus_actor"] = actors_out[0]["id"]
        if s.get("focus_anchor"):
            shot_obj["focus_anchor"] = s["focus_anchor"]
        sub_cuts_out: list[dict[str, Any]] = []
        for sc in s.get("sub_cuts") or []:
            if not isinstance(sc, dict):
                continue
            sc_item: dict[str, Any] = {
                "at_prog": max(0.05, min(0.95, float(sc.get("at_prog", 0.55) or 0.55))),
                "camera": _pick_enum(sc.get("camera"), ENUMS["cameras"], "closeup_dread"),
            }
            if sc.get("focus_actor") and slugify_id(str(sc["focus_actor"])) in seen_cids:
                sc_item["focus_actor"] = slugify_id(str(sc["focus_actor"]))
            if sc.get("focus_anchor"):
                sc_item["focus_anchor"] = sc["focus_anchor"]
            if sc.get("dolly_strength") is not None:
                sc_item["dolly_strength"] = max(-0.4, min(0.5, float(sc["dolly_strength"])))
            if sc.get("dutch_deg") is not None:
                sc_item["dutch_deg"] = max(-18.0, min(18.0, float(sc["dutch_deg"])))
            if sc.get("shake_strength") is not None:
                sc_item["shake_strength"] = max(0.0, min(1.0, float(sc["shake_strength"])))
            if sc.get("mood") in ENUMS["moods"]:
                sc_item["mood"] = sc["mood"]
            if isinstance(sc.get("actors"), list):
                sc_actors: list[dict[str, Any]] = []
                for sa in sc["actors"]:
                    if not isinstance(sa, dict):
                        continue
                    aid = slugify_id(str(sa.get("id") or default_cid))
                    if aid not in seen_cids:
                        aid = default_cid
                    sc_actors.append({
                        "id": aid,
                        "anchor": sa.get("anchor") if isinstance(sa.get("anchor"), (str, list)) else "center",
                        "offset": _vec3(sa.get("offset"), [0, 0, 0]),
                        "facing_deg": float(sa.get("facing_deg", 0) or 0),
                        "head_yaw_deg": float(sa.get("head_yaw_deg", 0) or 0),
                        "head_pitch_deg": float(sa.get("head_pitch_deg", 0) or 0),
                        "pose": _pick_enum(sa.get("pose"), ENUMS["poses"], "idle_breathe"),
                        "expression": _pick_enum(sa.get("expression"), ENUMS["expressions"], "uneasy"),
                        "held_prop": _pick_enum(sa.get("held_prop"), ENUMS["held_props"], "none"),
                    })
                sc_item["actors"] = sc_actors
            if isinstance(sc.get("extra_props"), list):
                sc_item["extra_props"] = [
                    {
                        "asset_id": str(pr["asset_id"]).strip(),
                        "anchor": pr.get("anchor") if isinstance(pr.get("anchor"), (str, list)) else "center",
                        "offset": _vec3(pr.get("offset"), [0, 0, 0]),
                        "scale": max(0.2, min(5.0, float(pr.get("scale", 1.0) or 1.0))),
                        "rot_y_deg": float(pr.get("rot_y_deg", 0) or 0),
                    }
                    for pr in sc["extra_props"]
                    if isinstance(pr, dict) and pr.get("asset_id")
                ]
            sc_crowd = _sanitize_crowd(sc.get("crowd"))
            if sc_crowd:
                sc_item["crowd"] = sc_crowd
            sub_cuts_out.append(sc_item)
        if sub_cuts_out:
            shot_obj["sub_cuts"] = sub_cuts_out
        shots.append(shot_obj)

    if not shots:
        raise ValueError("Episode has zero valid shots.")

    out: dict[str, Any] = {
        "id": ep_id,
        "title": title,
        "town_name": str(ep.get("town_name") or "Hollow Creek").strip(),
        "rule_hook": str(ep.get("rule_hook") or shots[0]["text"]).strip(),
        "format": fmt,
        "fps": fps,
        "duration_frames": max(150, shots[-1]["end_frame"] + 1),
        "mood": _pick_enum(ep.get("mood"), ENUMS["moods"], "sodium_fog_night"),
        "weather": _pick_enum(ep.get("weather"), ENUMS["weather"], "fog_wisps"),
        "music_bed": _pick_enum(ep.get("music_bed"), ENUMS["music_beds"], "liminal_piano"),
        "film_style": _pick_enum(ep.get("film_style"), ENUMS["film_styles"], "cinema_3d"),
        "youtube_title": str(ep.get("youtube_title") or f"{title} #shorts").strip()[:98],
        "youtube_description": str(ep.get("youtube_description") or f"{title} — Original 'In This Town' 3D story.").strip(),
        "youtube_tags": [str(t).lstrip("#") for t in (ep.get("youtube_tags") or ["inthistown", "robloxstory", "scarystories", "shorts"])][:12],
        "characters": chars,
        "shots": shots,
    }
    if ep.get("instagram_caption"):
        out["instagram_caption"] = str(ep["instagram_caption"]).strip()
    if ep.get("pinned_comment"):
        out["pinned_comment"] = str(ep["pinned_comment"]).strip()
    if isinstance(ep.get("audio_sync"), dict):
        out["audio_sync"] = ep["audio_sync"]
    if ep.get("audio_file"):
        out["audio_file"] = str(ep["audio_file"])
    if isinstance(ep.get("custom_arenas"), dict):
        out["custom_arenas"] = ep["custom_arenas"]
    if isinstance(ep.get("custom_assets"), dict):
        out["custom_assets"] = ep["custom_assets"]
    return out


def build_master_bundle_prompt(idea: str = "", fmt: str = "punchy") -> str:
    arenas_reg = load_custom_arenas().get("arenas", {})
    assets_reg = load_custom_assets().get("assets", {})
    existing_arenas = ", ".join(sorted(arenas_reg.keys())) or "(none)"
    existing_assets = ", ".join(sorted(assets_reg.keys())) or "(none)"
    shot_guide = "10 to 13 shots (125–175 words, ~50–68 seconds)" if fmt == "punchy" else "18 to 24 shots (270–380 words, ~110–155 seconds Kip-Stories epic)"
    idea_txt = idea.strip() or "[Replace with your 'In This Town' viral eerie folklore premise]"

    return f"""You are a Viral YouTube Shorts Showrunner + Senior Three.js Technical Artist for the OUT-ALIVE 3D Roblox Storytelling Studio (1080x1920, 30fps).
Create EVERYTHING in ONE single valid JSON object (NO prose or markdown outside the JSON):
1) Optional bespoke 3D `arenas[]` (raw Three.js ES6 town locations when the story needs a new place beyond the 7 built-in sets),
2) Optional bespoke 3D `assets[]` (raw Three.js ES6 hero props placed via `extra_props`), AND
3) The complete gripping, twist-filled `episode` script!

STORY IDEA:
{idea_txt}

TARGET FORMAT: {fmt.upper()} — {shot_guide}

================================================================================
EXACT JSON OUTPUT FORMAT
================================================================================
{{
  "arenas": [
    {{
      "id": "arena_example_name",
      "name": "Readable Arena Name",
      "description": "Short description",
      "mood": "sodium_fog_night",
      "ground_color": "#1f2633",
      "is_indoor": false,
      "anchors": {{ "center": [0,0,0.4], "left": [-1.8,0,0.4], "right": [1.8,0,0.4], "near": [0,0,3.0], "far": [0,0,-6.5] }},
      "code": "// Globals: THREE, root. Floor y=0, camera at +Z looking toward -Z. NO imports, NO Math.random(). Keep x=-2..2, z=-0.5..2 clear for actors!\\nconst wall = new THREE.Mesh(new THREE.BoxGeometry(10,5,0.4), new THREE.MeshStandardMaterial({{color:'#2e3648', roughness:0.75}})); wall.position.set(0,2.5,-4); root.add(wall);"
    }}
  ],
  "assets": [
    {{
      "id": "custom_example_prop",
      "name": "Readable Prop Name",
      "description": "Short description",
      "category": "prop",
      "height": 1.6,
      "focusY": 1.0,
      "code": "// Globals: THREE, root. Ground at y=0, compact width 0.5..2.5. Optional: root.userData.update = (t, shot, prog) => {{ ... }};"
    }}
  ],
  "episode": {{
    "id": "ep_unique_slug",
    "title": "In This Town, ...",
    "town_name": "Two-Word Eerie Town Name",
    "rule_hook": "In this town, [unsettling rule]...",
    "format": "{fmt}",
    "mood": "sodium_fog_night",
    "weather": "fog_wisps",
    "music_bed": "liminal_piano",
    "youtube_title": "In This Town, NEVER ... #shorts",
    "youtube_description": "SEO-first <=120-char eerie hook + concrete town rule (no engagement bait).",
    "instagram_caption": "Native <=120-char Reels SEO opener (no #shorts) + 'Send this to...' share CTA + 4 niche hashtags.",
    "pinned_comment": "One sharp twist/stance question (no 'comment below' or 'follow for more' bait).",
    "youtube_tags": ["inthistown", "robloxstory", "scarystories", "shorts"],
    "characters": [
      {{ "id": "protag", "name": "Leo", "role": "boy", "gender": "male", "age_group": "kid", "skin_color": "#f3caa8", "shirt_color": "#2f5282", "pants_color": "#1e2636", "accent_color": "#d62d3b", "hair_color": "#38261b", "outfit": "kid_hoodie", "hair": "messy_boy", "hat": "none", "accessory": "none", "scale": 0.85 }},
      {{ "id": "dad", "name": "Dad", "role": "dad", "gender": "male", "age_group": "adult", "skin_color": "#f0c29e", "shirt_color": "#3a4556", "pants_color": "#1b202a", "accent_color": "#c9a043", "hair_color": "#2c221b", "outfit": "winter_coat", "hair": "parted_short", "hat": "none", "accessory": "scarf", "scale": 1.05 }},
      {{ "id": "mom", "name": "Mom", "role": "mom", "gender": "female", "age_group": "adult", "skin_color": "#f4ccb0", "shirt_color": "#6e3444", "pants_color": "#1d222e", "accent_color": "#d4a657", "hair_color": "#45291c", "outfit": "town_resident", "hair": "bob_cut", "hat": "none", "accessory": "none", "scale": 0.98 }},
      {{ "id": "mayor", "name": "Mayor Finch", "role": "elder", "gender": "male", "age_group": "elder", "skin_color": "#e9c4a6", "shirt_color": "#2a2f3a", "pants_color": "#171a22", "accent_color": "#c79b3b", "hair_color": "#c2c6ce", "outfit": "detective_coat", "hair": "parted_short", "hat": "doorman_fedora", "accessory": "none", "scale": 1.02 }},
      {{ "id": "threat", "name": "The Hollow Stalker", "role": "ghost", "gender": "neutral", "age_group": "supernatural", "skin_color": "#dce2ee", "shirt_color": "#12151f", "pants_color": "#0c0e16", "accent_color": "#c91829", "hair_color": "#0d0f15", "outfit": "shadow_figure", "hair": "bald", "hat": "none", "accessory": "none", "scale": 1.38 }}
    ],
    "shots": [
      {{
        "id": "s01", "act": 1, "set": "town_square_fog", "custom_arena": null, "mood": "sodium_fog_night", "weather": "fog_wisps",
        "voice": "narrator", "speaker_id": null,
        "text": "In this town, ...", "emphasis_words": ["NEVER"],
        "camera": "establishing_wide", "focus_actor": "protag", "dolly_strength": 0.16, "dutch_deg": 0, "shake_strength": 0,
        "sfx": "whisper_wind", "sfx_at_prog": 0.1,
        "scene_state": {{ "sign_text": "RULE 1: ...", "window_glow": 1.1, "red_door_open": 0, "grey_door_open": 0, "front_door_open": 0, "lamp_flicker": false, "clock_time": "11:59", "reveal_shadow_outside": false }},
        "actors": [
          {{ "id": "protag", "anchor": "center", "offset": [0,0,0], "facing_deg": 0, "pose": "walk", "expression": "uneasy", "held_prop": "flashlight" }},
          {{ "id": "dad", "anchor": "left", "offset": [-0.8,0,-0.4], "facing_deg": 18, "pose": "point_tremble", "expression": "wide_eyed_dread", "held_prop": "lantern" }}
        ],
        "crowd": {{ "count": 10, "behavior": "watch_freeze", "center": "far", "spread_x": 7.5, "spread_z": 5.5, "facing_deg": 0, "seed": 42, "expression": "wide_eyed_dread", "held_prop": "flashlight" }},
        "extra_props": []
      }}
    ]
  }}
}}

================================================================================
STORYTELLING & ENGINE RULES (STRICT — FOLLOW 100%)
================================================================================
1. GENRE LOCK — SCARY HORROR / PSYCHOLOGICAL THRILLER ONLY (NON-NEGOTIABLE):
   - EVERY single episode MUST be a chilling scary story, supernatural folklore horror, or high-stakes survival thriller! NEVER write cute, silly, comedy, or lighthearted slice-of-life stories.
   - Aim for 200K-like OddlyBlox / Kip Stories emotional-horror mastery: a haunting town rule + deep personal/family stakes (a parent protecting their child, a sibling breaking curfew, a whole town terrified of one mistake) + creeping dread + horrifying logical realization + breathless climax + unforgettable twist payoff!
   - Shot 1 MUST align all 3 hook layers in seconds 0–3: (1) eerie wide visual in motion, (2) spoken `"In this town..."` concrete rule immediately (zero intros), and (3) crisp `scene_state.sign_text` (3–7 words) for muted viewers.
   - PLATFORM-NATIVE METADATA (NO ENGAGEMENT BAIT): NEVER write "follow for more", "comment below", "drop below", "like and subscribe", or "tag a friend". `instagram_caption` must be native for Reels (`<=120`-char SEO first line, ONE named-recipient `"Send this to..."` share CTA, 3–5 niche hashtags, ZERO `#shorts`). `pinned_comment` must ask a concrete twist/survival stance question.
2. LIVING MULTI-CHARACTER TOWN & WIDE ARENA VARIETY (NO SINGLE-CHARACTER BORING ROOMS!):
   - ALWAYS cast **4 to 7 distinct named characters** (e.g., protagonist kid/teen + mom/dad + sibling/friend + mayor/officer/keeper + the ghost/entity/giant) with explicit `gender` (`male`/`female`/`neutral`) and `age_group` (`kid`/`teen`/`adult`/`elder`/`supernatural`)!
   - NEVER confine a whole story to 1 character in 1 room! Move cinematically across **3 to 5 distinct locations** — leverage our 4 MEGA WIDE ARENAS (`harbor_lighthouse_cliff` with animated ocean + spinning volumetric lighthouse searchlight + `sea_giant`, `grand_town_plaza` with clocktower & room for 20+ crowds, `cliffside_bridge_fog` with twin towers & volumetric headlights + `abyss_giant`, `midnight_cemetery_gates` with Gothic archway & hilltop chapel) plus intimate interiors (`living_room_midnight`, `bedroom_window_midnight`, `school_corridor`, `ceremony_two_doors`)!
   - BIG-WORLD JOURNEY RULE: NEVER linger in a single room or the same set for more than 2 consecutive shots — move the protagonist across **4 to 6 distinct big outdoor & landmark locations** (e.g. `grand_town_plaza` → `suburban_night_street` → `cliffside_bridge_fog` → `midnight_cemetery_gates` → `dark_woods_edge` → `harbor_lighthouse_cliff`) using `aerial_vista`, `crowd_pan_wide`, and `colossus_low_angle` so the world feels huge and cinematic.
   - Shift lighting moods across acts for a true visual journey: `overcast_liminal_day` / `golden_hour_dread` (before dark) → `sodium_fog_night` / `moonlight_dread` → `storm_blackout` (with `scene_state.blackout: true` / `searchlight_on: false`) → `blood_red_reveal` → `sunrise_relief`!
   - Use wide/giant cameras: `aerial_vista` (high crane sweep over town/crowds), `crowd_pan_wide` (lateral pan across 10–18 people), and `colossus_low_angle` (extreme Godzilla tilt-up framing tiny humans in foreground against a `scale: 5.0–10.0` Giant!).
   - Use **`crowd`** (`count`: 6–16, `behavior`: `stroll`, `watch_freeze`, `flee_panic`, `gather_plaza`, `chase_active`, `huddle_fear`, `silhouettes`) in at least **3–5 wide exterior/plaza/street shots** so the whole town feels genuinely alive and terrified!
   - Scale contrast: humans are `0.82–1.08`; looming monsters/stalkers are `1.28–1.55`; colossal Giants/Titans can use `scale: 3.5` to `10.0`!
3. EXACT VOICE CASTING (CRITICAL — ZERO GENDER/AGE MISMATCHES!):
   - Use `voice: "narrator"` (male storyteller) or `"narrator_female"` (female storyteller) consistently for ALL first-person narration lines across the episode.
   - For DIRECT QUOTED DIALOGUE, ALWAYS set `speaker_id` to an actor in that shot AND match `voice` EXACTLY to that character's gender, age & species:
     * Young boy → `"boy"` | Young girl → `"girl"`
     * Father → `"dad"` | Mother → `"mom"`
     * Adult man → `"male"` | Adult woman → `"female"`
     * Old man / Mayor / Keeper → `"elder"` | Old woman / Grandma → `"elder_female"`
     * Sinister human stranger → `"stranger"`
     * Whispering spirit / phantom / ghost → `"ghost"`
     * Monster / demon / mimic → `"entity"`
     * Colossal giant / titan (`scale >= 2.2`) → `"giant"`
   - Put ONLY the spoken words in `text` for dialogue lines (NO `"He whispered,"` narration tags).
4. VISUAL CONTINUITY, CINEMA CAMERAS & 2–3s VIRAL CUT PACING (`sub_cuts`):
   - EVERY shot with 2+ sentences (or >= 4 seconds) MUST include 1–2 `"sub_cuts"` so visual angles cut every ~2.2–2.8 seconds (just like 200K-like viral Shorts!).
   - Vary cameras across wide town vistas, multi-actor confrontations, over-shoulder door reveals, peek POVs, low-angle loom/giant tilts, and snap-zoom twists.
   - EVERY custom asset created in `assets[]` MUST be placed in at least 2 shots via `extra_props`.
   - Three.js code safety: Globals `THREE`, `root`; NO imports, NO external URLs, NO `Math.random()`; `metalness <= 0.18`, `roughness >= 0.32`, grounded at `y = 0`.
5. VALID LIVE ENUMS:
   - Built-in `set`: {', '.join(ENUMS['sets'])}
   - Installed `custom_arena`: {existing_arenas}
   - Installed `extra_props` asset_id: {existing_assets}
   - `mood`: {', '.join(ENUMS['moods'])}
   - `weather`: {', '.join(ENUMS['weather'])}
   - `music_bed`: {', '.join(ENUMS['music_beds'])}
   - `film_style`: {', '.join(ENUMS['film_styles'])} (optional visual treatment overlay; default `cinema_3d`, use `vhs_found_footage` / `security_cam_cctv` / `analog_horror_35mm` / `noir_thriller` when fitting the horror hook)
   - `camera`: {', '.join(ENUMS['cameras'])}
   - `voice`: {', '.join(ENUMS['voices'])}
   - `gender`: {', '.join(ENUMS['genders'])} | `age_group`: {', '.join(ENUMS['age_groups'])}
   - `crowd.behavior`: {', '.join(ENUMS['crowd_behaviors'])}
   - `outfit`: {', '.join(ENUMS['outfits'])}
   - `hair`: {', '.join(ENUMS['hairs'])} | `hat`: {', '.join(ENUMS['hats'])} | `accessory`: {', '.join(ENUMS['accessories'])}
   - `held_prop`: {', '.join(ENUMS['held_props'])}
   - `pose`: {', '.join(ENUMS['poses'])}
   - `expression`: {', '.join(ENUMS['expressions'])}
   - `sfx`: {', '.join(ENUMS['sfx'])}
   - Anchors per set: {json.dumps(SET_ANCHORS)}

Return ONLY the valid JSON object now."""


def parse_and_validate_bundle(raw_text: str) -> dict[str, Any]:
    data = extract_json_object(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Bundle must be a JSON object.")

    arenas_in = data.get("arenas") or ([data["arena"]] if isinstance(data.get("arena"), dict) else [])
    assets_in = data.get("assets") or ([data["asset"]] if isinstance(data.get("asset"), dict) else [])
    ep_in = data.get("episode") if isinstance(data.get("episode"), dict) else (data if "shots" in data else None)

    arenas_clean: list[dict[str, Any]] = []
    for a in arenas_in:
        if not isinstance(a, dict) or not str(a.get("code") or "").strip():
            continue
        aid = slugify_id(str(a.get("id") or a.get("name") or "custom"), prefix="arena_")
        arenas_clean.append({
            "id": aid,
            "name": str(a.get("name") or aid),
            "description": str(a.get("description") or ""),
            "mood": _pick_enum(a.get("mood"), ENUMS["moods"], "sodium_fog_night"),
            "ground_color": str(a.get("ground_color") or "#1f2633"),
            "is_indoor": bool(a.get("is_indoor", False)),
            "anchors": a.get("anchors") if isinstance(a.get("anchors"), dict) else {"center": [0, 0, 0.4], "left": [-1.8, 0, 0.4], "right": [1.8, 0, 0.4]},
            "code": str(a["code"]),
        })

    assets_clean: list[dict[str, Any]] = []
    for p in assets_in:
        if not isinstance(p, dict) or not str(p.get("code") or "").strip():
            continue
        pid = slugify_id(str(p.get("id") or p.get("name") or "prop"), prefix="custom_")
        assets_clean.append({
            "id": pid,
            "name": str(p.get("name") or pid),
            "description": str(p.get("description") or ""),
            "category": str(p.get("category") or "prop"),
            "height": float(p.get("height", 1.5) or 1.5),
            "focusY": float(p.get("focusY", 1.0) or 1.0),
            "code": str(p["code"]),
        })

    ep_clean = normalize_episode(ep_in) if ep_in else None
    word_count = sum(len(s["text"].split()) for s in (ep_clean["shots"] if ep_clean else []))
    return {
        "arenas": arenas_clean,
        "assets": assets_clean,
        "episode": ep_clean,
        "summary": {
            "arenas_count": len(arenas_clean),
            "assets_count": len(assets_clean),
            "shots_count": len(ep_clean["shots"]) if ep_clean else 0,
            "word_count": word_count,
            "est_duration_s": round(word_count / 2.55 + (len(ep_clean["shots"]) * 0.25 if ep_clean else 0), 1),
            "title": ep_clean["title"] if ep_clean else "(assets/arenas only)",
        },
    }


def install_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    if bundle.get("arenas"):
        reg = load_custom_arenas()
        reg.setdefault("arenas", {})
        for a in bundle["arenas"]:
            reg["arenas"][a["id"]] = a
        save_custom_arenas(reg)

    if bundle.get("assets"):
        reg = load_custom_assets()
        reg.setdefault("assets", {})
        for p in bundle["assets"]:
            reg["assets"][p["id"]] = p
        save_custom_assets(reg)

    saved_story: str | None = None
    if bundle.get("episode"):
        STORIES_DIR.mkdir(parents=True, exist_ok=True)
        ep = bundle["episode"]
        p = STORIES_DIR / f"{ep['id']}.json"
        p.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
        (ROOT / "src" / "data" / "episode.json").write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
        saved_story = p.name

    return {"saved_story": saved_story, "arenas_installed": len(bundle.get("arenas", [])), "assets_installed": len(bundle.get("assets", []))}


def generate_story_ai(idea: str, fmt: str = "punchy", include_custom_3d: bool = True) -> dict[str, Any]:
    sys_p = (
        "You are an elite 'In This Town' Roblox 3D eerie storytelling showrunner and Three.js artist. "
        "Output ONLY strictly valid JSON matching the requested schema. No commentary."
    )
    user_p = build_master_bundle_prompt(idea=idea, fmt=fmt)
    if not include_custom_3d:
        user_p += '\nKeep `"arenas": []` and `"assets": []` and use only the built-in sets & installed assets.'
    raw_obj, model_used = chat_json(sys_p, user_p, temperature=0.88, max_tokens=6500)
    bundle = parse_and_validate_bundle(json.dumps(raw_obj))
    if not bundle.get("episode"):
        raise ValueError("LLM did not produce an episode.")
    install_res = install_bundle(bundle)
    return {"model": model_used, "bundle": bundle, "installed": install_res}


def remake_episode_ai(episode: dict[str, Any], suggestions: str) -> dict[str, Any]:
    sys_p = (
        "You are an expert 3D storytelling director revising an OUT-ALIVE 'In This Town' episode JSON. "
        "Apply the user's requested changes cleanly while preserving valid enums, strong pacing, and visual continuity. "
        "Return ONLY the complete updated episode JSON object."
    )
    user_p = (
        f"CURRENT EPISODE JSON:\n{json.dumps(episode, indent=2)}\n\n"
        f"USER REMAKE SUGGESTIONS:\n{suggestions.strip()}\n\n"
        f"VALID CAMERAS: {', '.join(ENUMS['cameras'])}\n"
        f"VALID SETS: {', '.join(ENUMS['sets'])}\n"
        f"VALID CUSTOM ARENAS: {', '.join(sorted(load_custom_arenas().get('arenas', {}).keys()))}\n"
        f"VALID CUSTOM ASSETS: {', '.join(sorted(load_custom_assets().get('assets', {}).keys()))}\n"
        f"VALID MOODS: {', '.join(ENUMS['moods'])}\n"
        f"VALID POSES: {', '.join(ENUMS['poses'])}\n"
        f"VALID EXPRESSIONS: {', '.join(ENUMS['expressions'])}\n"
        "Return ONLY the updated episode JSON object."
    )
    raw_obj, model_used = chat_json(sys_p, user_p, temperature=0.65, max_tokens=6500)
    ep_raw = raw_obj.get("episode") if isinstance(raw_obj, dict) and isinstance(raw_obj.get("episode"), dict) else raw_obj
    ep_clean = normalize_episode(ep_raw)
    # Clear old word timings so audio re-synthesizes cleanly
    for s in ep_clean["shots"]:
        s["words"] = []
    STORIES_DIR.mkdir(parents=True, exist_ok=True)
    (STORIES_DIR / f"{ep_clean['id']}.json").write_text(json.dumps(ep_clean, indent=2) + "\n", encoding="utf-8")
    (ROOT / "src" / "data" / "episode.json").write_text(json.dumps(ep_clean, indent=2) + "\n", encoding="utf-8")
    return {"model": model_used, "episode": ep_clean}


def forge_asset_ai(name: str, description: str) -> dict[str, Any]:
    sys_p = "You are a Senior Three.js Procedural 3D Asset Artist. Return ONLY a valid JSON object."
    user_p = f"""Create a detailed stylized Roblox-compatible 3D Three.js prop for 'In This Town' thriller videos.
NAME: {name}
DESCRIPTION: {description}

RULES:
- Globals provided: `THREE` and `root` (`THREE.Group`). Add all meshes to `root`.
- Grounded on `y = 0`, clean compact proportions (width 0.5..2.5, height 0.6..3.0).
- Use 8 to 24 clean geometric meshes (BoxGeometry, CylinderGeometry, SphereGeometry, ConeGeometry, TorusGeometry, CanvasTexture if text/dial is helpful).
- Use `THREE.MeshStandardMaterial` with `metalness <= 0.18`, `roughness >= 0.30`, vivid readable colors, and optional subtle `PointLight` or emissive accent.
- NEVER use `import`, `export`, external URLs, or `Math.random()`.
- Add subtle deterministic motion via `root.userData.update = (t, shot, prog) => {{ ... }};`.

Return ONLY JSON:
{{
  "id": "{slugify_id(name, prefix='custom_')}",
  "name": "{name}",
  "description": "{description}",
  "category": "prop",
  "height": 1.6,
  "focusY": 1.0,
  "code": "..."
}}"""
    raw, model_used = chat_json(sys_p, user_p, temperature=0.75, max_tokens=3000)
    asset = {
        "id": slugify_id(str(raw.get("id") or name), prefix="custom_"),
        "name": str(raw.get("name") or name),
        "description": str(raw.get("description") or description),
        "category": str(raw.get("category") or "prop"),
        "height": float(raw.get("height", 1.5) or 1.5),
        "focusY": float(raw.get("focusY", 1.0) or 1.0),
        "code": str(raw.get("code") or ""),
    }
    if not asset["code"].strip():
        raise ValueError("LLM returned empty Three.js asset code.")
    reg = load_custom_assets()
    reg.setdefault("assets", {})[asset["id"]] = asset
    save_custom_assets(reg)
    return {"model": model_used, "asset": asset}


def forge_arena_ai(name: str, description: str, is_indoor: bool = False, mood: str = "sodium_fog_night") -> dict[str, Any]:
    sys_p = "You are a Senior Three.js 3D Environment Artist building moody Roblox-style 'In This Town' sets. Return ONLY a valid JSON object."
    user_p = f"""Build a detailed, atmospheric 3D Three.js Town Set (Arena) for vertical 9:16 thriller storytelling.
NAME: {name}
DESCRIPTION: {description}
IS_INDOOR: {str(is_indoor).lower()}
MOOD: {mood}

RULES:
- Globals provided: `THREE` and `root` (`THREE.Group`). Floor is `y = 0`.
- Camera looks from `+Z` (`z = +3.5..+7.0`) toward `z = -4..+1`.
- Keep center actor stage (`x = -2.2..2.2, z = -0.5..2.0`) CLEAR so characters never clip into walls/props!
- Place atmospheric architecture, props, glowing signs (CanvasTexture), lamps (`PointLight`), fences, trees, or interior walls at `z = -2.2..-8.0` and `x = ±3.5..±9` (15–35 meshes).
- Use `MeshStandardMaterial` with `metalness <= 0.18`, `roughness >= 0.30`. NEVER use `import`, `export`, or `Math.random()`.
- Include optional gentle animation `root.userData.update = (t, shot, prog) => {{ ... }};`.

Return ONLY JSON:
{{
  "id": "{slugify_id(name, prefix='arena_')}",
  "name": "{name}",
  "description": "{description}",
  "mood": "{_pick_enum(mood, ENUMS['moods'], 'sodium_fog_night')}",
  "ground_color": "#1e2532",
  "is_indoor": {str(is_indoor).lower()},
  "anchors": {{
    "center": [0, 0, 0.4],
    "left": [-1.9, 0, 0.4],
    "right": [1.9, 0, 0.4],
    "near": [0, 0, 3.0],
    "far": [0, 0, -6.0]
  }},
  "code": "..."
}}"""
    raw, model_used = chat_json(sys_p, user_p, temperature=0.75, max_tokens=4500)
    arena = {
        "id": slugify_id(str(raw.get("id") or name), prefix="arena_"),
        "name": str(raw.get("name") or name),
        "description": str(raw.get("description") or description),
        "mood": _pick_enum(raw.get("mood"), ENUMS["moods"], mood),
        "ground_color": str(raw.get("ground_color") or "#1e2532"),
        "is_indoor": bool(raw.get("is_indoor", is_indoor)),
        "anchors": raw.get("anchors") if isinstance(raw.get("anchors"), dict) else {"center": [0, 0, 0.4], "left": [-1.9, 0, 0.4], "right": [1.9, 0, 0.4]},
        "code": str(raw.get("code") or ""),
    }
    if not arena["code"].strip():
        raise ValueError("LLM returned empty Three.js arena code.")
    reg = load_custom_arenas()
    reg.setdefault("arenas", {})[arena["id"]] = arena
    save_custom_arenas(reg)
    return {"model": model_used, "arena": arena}
