"""Download curated CC0 3D asset packs (Kenney, KayKit) and 4 Poly Haven 2k HDRIs.

Pure Python stdlib — runs locally with 0 AI tokens. Idempotent: skips any pack
directory that already contains .glb/.gltf/.hdr files.

Usage:
    python scripts/fetch_assets.py
"""
import io
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "assets" / "packs"
UA = "weird-world-asset-fetcher/1.0 (+https://github.com/weird-world)"

KENNEY_PACKS = {
    "kenney_suburban": "https://kenney.nl/assets/city-kit-suburban",
    "kenney_industrial": "https://kenney.nl/assets/city-kit-industrial",
    "kenney_commercial": "https://kenney.nl/assets/city-kit-commercial",
    "kenney_roads": "https://kenney.nl/assets/city-kit-roads",
    "kenney_building": "https://kenney.nl/assets/building-kit",
    "kenney_cars": "https://kenney.nl/assets/car-kit",
    "kenney_trains": "https://kenney.nl/assets/train-kit",
    "kenney_nature": "https://kenney.nl/assets/nature-kit",
    "kenney_furniture": "https://kenney.nl/assets/furniture-kit",
    "kenney_food": "https://kenney.nl/assets/food-kit",
    "kenney_pirate": "https://kenney.nl/assets/pirate-kit",
    "kenney_space": "https://kenney.nl/assets/space-kit",
    "kenney_characters": "https://kenney.nl/assets/mini-characters-1",
}

KAYKIT_PACKS = {
    "kaykit_city": "https://github.com/KayKit-Game-Assets/KayKit-City-Builder-Bits-1.0",
    "kaykit_prototype": "https://github.com/KayKit-Game-Assets/KayKit-Prototype-Bits-1.0",
    "kaykit_furniture": "https://github.com/KayKit-Game-Assets/KayKit-Furniture-Bits-1.0",
    "kaykit_adventurers": "https://github.com/KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0",
}

KEEP_EXTS = {".glb", ".gltf", ".bin", ".png", ".jpg", ".jpeg"}


def http_get(url, timeout=60, headers=None):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_download(url, dest_path, timeout=180, headers=None):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 256)


def pack_has_assets(pack_dir):
    if not pack_dir.exists():
        return False
    for p in pack_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".glb", ".gltf", ".hdr"}:
            return True
    return False


def dir_stats(pack_dir):
    if not pack_dir.exists():
        return 0, 0.0
    models = 0
    total_bytes = 0
    for p in pack_dir.rglob("*"):
        if p.is_file():
            total_bytes += p.stat().st_size
            if p.suffix.lower() in {".glb", ".gltf", ".hdr"}:
                models += 1
    return models, total_bytes / (1024 * 1024)


def is_license_file(name):
    base = Path(name).name.lower()
    return base.startswith("license") or base.startswith("licence")


def safe_extract_member(zf, info, target_path):
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(info, "r") as src, open(target_path, "wb") as dst:
        shutil.copyfileobj(src, dst)


def fetch_kenney(pack_id, page_url):
    pack_dir = PACKS_DIR / pack_id
    if pack_has_assets(pack_dir):
        return "SKIP", "already present"
    html = http_get(page_url, timeout=45).decode("utf-8", "ignore")
    m = re.search(r'https://kenney\.nl/media/pages/assets/[^\s"\'<>]+\.zip', html)
    if m:
        zip_url = m.group(0)
    else:
        dm = re.search(r"data-download-id=['\"]([a-fA-F0-9]+)['\"]", html)
        if not dm:
            return "FAIL", f"no zip or download-id found on {page_url}"
        dl_meta = json.loads(
            http_get(
                f"https://kenney.nl/download-link/{dm.group(1)}",
                timeout=30,
                headers={"Referer": page_url, "Accept": "application/json"},
            ).decode("utf-8")
        )
        zip_url = dl_meta.get("url")
        if not zip_url:
            return "FAIL", f"empty download-link response for {page_url}"
    tmp_zip = PACKS_DIR / f".tmp_{pack_id}.zip"
    pack_dir.mkdir(parents=True, exist_ok=True)
    try:
        http_download(zip_url, tmp_zip, headers={"Referer": page_url})
        kept = 0
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                norm = info.filename.replace("\\", "/")
                parts = norm.split("/")
                if any(p == "__MACOSX" or p.startswith(".") for p in parts):
                    continue
                low = norm.lower()
                ext = Path(norm).suffix.lower()
                if is_license_file(norm):
                    safe_extract_member(zf, info, pack_dir / Path(norm).name)
                    continue
                # Extract Models/GLB format/ or Models/GLTF format/ (including Textures/)
                rel = None
                for marker in ("models/glb format/", "models/gltf format/"):
                    idx = low.find(marker)
                    if idx != -1:
                        rel = norm[idx + len(marker):]
                        break
                if rel and ext in KEEP_EXTS:
                    safe_extract_member(zf, info, pack_dir / rel)
                    kept += 1
        if kept == 0:
            shutil.rmtree(pack_dir, ignore_errors=True)
            return "FAIL", f"no GLB files found in {zip_url}"
        return "OK", f"{kept} files"
    finally:
        if tmp_zip.exists():
            tmp_zip.unlink()


def fetch_kaykit(pack_id, repo_url):
    pack_dir = PACKS_DIR / pack_id
    if pack_has_assets(pack_dir):
        return "SKIP", "already present"
    tmp_zip = PACKS_DIR / f".tmp_{pack_id}.zip"
    pack_dir.mkdir(parents=True, exist_ok=True)
    last_err = None
    downloaded = False
    for branch in ("main", "master"):
        zip_url = f"{repo_url.rstrip('/')}/archive/refs/heads/{branch}.zip"
        try:
            http_download(zip_url, tmp_zip)
            downloaded = True
            break
        except urllib.error.HTTPError as e:
            last_err = f"{branch}: HTTP {e.code}"
        except Exception as e:
            last_err = f"{branch}: {e}"
    if not downloaded:
        shutil.rmtree(pack_dir, ignore_errors=True)
        return "FAIL", f"download failed ({last_err})"
    try:
        kept = 0
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                norm = info.filename.replace("\\", "/")
                parts = norm.split("/")
                if any(p in ("__MACOSX", ".git") or p.startswith(".") for p in parts):
                    continue
                # Strip GitHub top-level repo-branch/ prefix
                rel_parts = parts[1:] if len(parts) > 1 else parts
                if not rel_parts:
                    continue
                rel = "/".join(rel_parts)
                ext = Path(rel).suffix.lower()
                if is_license_file(rel):
                    safe_extract_member(zf, info, pack_dir / Path(rel).name)
                    continue
                if ext in KEEP_EXTS:
                    # Skip preview screenshots/renders outside model/texture dirs if they're huge marketing images
                    low = rel.lower()
                    if ext in (".png", ".jpg", ".jpeg") and not any(
                        tok in low for tok in ("texture", "gltf", "glb", "assets/", "bits/", "character")
                    ):
                        continue
                    safe_extract_member(zf, info, pack_dir / rel)
                    kept += 1
        if kept == 0:
            shutil.rmtree(pack_dir, ignore_errors=True)
            return "FAIL", "no glTF/GLB files found in archive"
        return "OK", f"{kept} files"
    finally:
        if tmp_zip.exists():
            tmp_zip.unlink()


def fetch_polyhaven_hdris():
    hdri_dir = PACKS_DIR / "hdri"
    hdri_dir.mkdir(parents=True, exist_ok=True)
    sources_path = hdri_dir / "sources.json"
    sources = json.loads(sources_path.read_text()) if sources_path.exists() else {}

    mood_specs = [
        ("bizarre_daylight.hdr", ["clear", "sunny", "outdoor", "day"], ["night", "indoor", "studio", "sunset", "sunrise", "overcast"]),
        ("eerie_noir.hdr", ["night", "urban", "outdoor"], ["indoor", "studio", "day", "midday", "sunny"]),
        ("rain_storm.hdr", ["overcast", "cloudy", "outdoor"], ["night", "indoor", "studio", "sunny", "clear"]),
        ("warm_vintage.hdr", ["sunset", "golden", "sunrise", "outdoor"], ["night", "indoor", "studio", "overcast"]),
    ]

    needed = [spec for spec in mood_specs if not (hdri_dir / spec[0]).exists()]
    if not needed:
        return "SKIP", "4 HDRIs already present"

    catalog = json.loads(http_get("https://api.polyhaven.com/assets?t=hdris", timeout=60).decode("utf-8"))
    used_slugs = {v.get("slug") for v in sources.values() if isinstance(v, dict)}
    results = []

    for filename, want_tags, avoid_tags in mood_specs:
        dest = hdri_dir / filename
        if dest.exists():
            results.append(f"{filename}=skip")
            continue
        # Score candidates deterministically by matching categories/tags + download_count
        scored = []
        for slug, meta in catalog.items():
            if slug in used_slugs:
                continue
            cats = {c.lower() for c in meta.get("categories", [])}
            tags = {t.lower() for t in meta.get("tags", [])}
            all_t = cats | tags
            if any(a in all_t for a in avoid_tags):
                continue
            hits = sum(1 for w in want_tags if w in all_t)
            if hits == 0:
                continue
            dl = int(meta.get("download_count", 0))
            scored.append((hits, dl, slug))
        scored.sort(reverse=True)
        picked = None
        for _, _, slug in scored[:10]:
            try:
                files_meta = json.loads(http_get(f"https://api.polyhaven.com/files/{slug}", timeout=45).decode("utf-8"))
                hdr_2k = files_meta.get("hdri", {}).get("2k", {}).get("hdr", {})
                url = hdr_2k.get("url")
                if url:
                    http_download(url, dest, timeout=120)
                    picked = (slug, url)
                    used_slugs.add(slug)
                    break
            except Exception:
                continue
        if picked:
            sources[filename] = {"slug": picked[0], "url": picked[1], "license": "CC0"}
            results.append(f"{filename}={picked[0]}")
        else:
            results.append(f"{filename}=FAIL")

    sources_path.write_text(json.dumps(sources, indent=2) + "\n")
    failed = [r for r in results if r.endswith("=FAIL")]
    return ("FAIL" if failed else "OK"), ", ".join(results)


def fetch_polyhaven_models():
    """Download curated 1k CC0 PBR 3D models from Poly Haven API into assets/packs/polyhaven_models/."""
    out_dir = PACKS_DIR / "polyhaven_models"
    out_dir.mkdir(parents=True, exist_ok=True)
    sources_path = out_dir / "sources.json"
    sources = json.loads(sources_path.read_text()) if sources_path.exists() else {}

    slugs = [
        "old_military_crate",
        "Barrel_01",
        "Lantern_01",
        "wooden_lantern_01",
        "coast_land_rocks_02",
        "boulder_01",
    ]
    needed = [s for s in slugs if not (out_dir / s).exists() or not any((out_dir / s).rglob("*.gltf"))]
    if not needed:
        return "SKIP", f"{len(slugs)} models already present"

    done, failed = [], []
    for slug in slugs:
        mdir = out_dir / slug
        if mdir.exists() and any(mdir.rglob("*.gltf")):
            done.append(f"{slug}=skip")
            continue
        try:
            meta = json.loads(http_get(f"https://api.polyhaven.com/files/{slug}", timeout=45).decode("utf-8"))
            g = meta.get("gltf", {}).get("1k", {}).get("gltf", {})
            main_url = g.get("url")
            if not main_url:
                failed.append(slug)
                continue
            mdir.mkdir(parents=True, exist_ok=True)
            main_name = Path(main_url.split("?")[0]).name
            http_download(main_url, mdir / main_name, timeout=120)
            for rel_p, info in (g.get("include") or {}).items():
                inc_url = info.get("url")
                if inc_url:
                    dest = mdir / rel_p
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    http_download(inc_url, dest, timeout=120)
            sources[slug] = {"url": main_url, "license": "CC0", "resolution": "1k"}
            done.append(slug)
        except Exception as e:
            failed.append(f"{slug}({e})")
    sources_path.write_text(json.dumps(sources, indent=2) + "\n")
    return ("FAIL" if failed else "OK"), ", ".join(done + [f"FAIL:{x}" for x in failed])


def fetch_ambientcg_textures():
    """Download 4 lightweight 1K JPG CC0 PBR surface textures from AmbientCG into assets/packs/textures/."""
    tex_dir = PACKS_DIR / "textures"
    tex_dir.mkdir(parents=True, exist_ok=True)
    sources_path = tex_dir / "sources.json"
    sources = json.loads(sources_path.read_text()) if sources_path.exists() else {}

    specs = [
        ("wood", "Wood"),
        ("rock", "Rock"),
        ("dirt", "Ground"),
        ("metal", "Metal"),
    ]
    if all((tex_dir / k).exists() and any((tex_dir / k).glob("*Color*.jpg")) for k, _ in specs):
        return "SKIP", "4 PBR texture sets already present"

    done, failed = [], []
    for key, query in specs:
        kdir = tex_dir / key
        if kdir.exists() and any(kdir.glob("*Color*.jpg")):
            done.append(f"{key}=skip")
            continue
        try:
            url = f"https://ambientcg.com/api/v2/full_json?q={query}&type=Material&limit=5&include=downloadData"
            data = json.loads(http_get(url, timeout=45).decode("utf-8"))
            picked_zip = None
            picked_id = None
            for asset in data.get("foundAssets", []):
                dls = (asset.get("downloadFolders") or {}).get("default", {}).get("downloadFiletypeCategories", {}).get("zip", {}).get("downloads", [])
                for dl in dls:
                    if dl.get("attribute") == "1K-JPG" and dl.get("downloadLink"):
                        picked_zip = dl["downloadLink"]
                        picked_id = asset["assetId"]
                        break
                if picked_zip:
                    break
            if not picked_zip:
                failed.append(key)
                continue
            tmp_zip = PACKS_DIR / f".tmp_tex_{key}.zip"
            kdir.mkdir(parents=True, exist_ok=True)
            try:
                http_download(picked_zip, tmp_zip, timeout=120)
                with zipfile.ZipFile(tmp_zip, "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        nm = Path(info.filename).name
                        low = nm.lower()
                        if low.endswith(".jpg") and any(t in low for t in ("color", "roughness", "normalgl")):
                            safe_extract_member(zf, info, kdir / nm)
                sources[key] = {"assetId": picked_id, "url": picked_zip, "license": "CC0"}
                done.append(f"{key}={picked_id}")
            finally:
                if tmp_zip.exists():
                    tmp_zip.unlink()
        except Exception as e:
            failed.append(f"{key}({e})")
    sources_path.write_text(json.dumps(sources, indent=2) + "\n")
    return ("FAIL" if failed else "OK"), ", ".join(done + [f"FAIL:{x}" for x in failed])


def main():
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []

    for pack_id, url in KENNEY_PACKS.items():
        try:
            st, msg = fetch_kenney(pack_id, url)
        except Exception as e:
            st, msg = "FAIL", str(e)
        cnt, mb = dir_stats(PACKS_DIR / pack_id)
        rows.append((pack_id, st, cnt, mb, msg))
        print(f"[{st:4s}] {pack_id:20s} ({cnt:4d} assets, {mb:5.1f} MB) - {msg}", flush=True)

    for pack_id, url in KAYKIT_PACKS.items():
        try:
            st, msg = fetch_kaykit(pack_id, url)
        except Exception as e:
            st, msg = "FAIL", str(e)
        cnt, mb = dir_stats(PACKS_DIR / pack_id)
        rows.append((pack_id, st, cnt, mb, msg))
        print(f"[{st:4s}] {pack_id:20s} ({cnt:4d} assets, {mb:5.1f} MB) - {msg}", flush=True)

    try:
        st, msg = fetch_polyhaven_hdris()
    except Exception as e:
        st, msg = "FAIL", str(e)
    cnt, mb = dir_stats(PACKS_DIR / "hdri")
    rows.append(("hdri", st, cnt, mb, msg))
    print(f"[{st:4s}] {'hdri':20s} ({cnt:4d} assets, {mb:5.1f} MB) - {msg}", flush=True)

    try:
        st, msg = fetch_polyhaven_models()
    except Exception as e:
        st, msg = "FAIL", str(e)
    cnt, mb = dir_stats(PACKS_DIR / "polyhaven_models")
    rows.append(("polyhaven_models", st, cnt, mb, msg))
    print(f"[{st:4s}] {'polyhaven_models':20s} ({cnt:4d} assets, {mb:5.1f} MB) - {msg}", flush=True)

    try:
        st, msg = fetch_ambientcg_textures()
    except Exception as e:
        st, msg = "FAIL", str(e)
    cnt, mb = dir_stats(PACKS_DIR / "textures")
    rows.append(("textures", st, cnt, mb, msg))
    print(f"[{st:4s}] {'textures':20s} ({cnt:4d} assets, {mb:5.1f} MB) - {msg}", flush=True)

    tot_assets = sum(r[2] for r in rows)
    tot_mb = sum(r[3] for r in rows)
    fails = [r for r in rows if r[1] == "FAIL"]
    print(f"\nSUMMARY: {len(rows) - len(fails)}/{len(rows)} packs ready | {tot_assets} assets | {tot_mb:.1f} MB total")
    if fails:
        print("FAILED PACKS:", [(r[0], r[4]) for r in fails])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
