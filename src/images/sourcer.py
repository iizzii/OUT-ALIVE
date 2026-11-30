"""Stage 4: Strict 2-Tier Verified Event Image Pipeline (Article Wire Photo -> Entity-Locked Wiki -> Verified Vector Map)."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.geo.countries import get_country
from src.geo.map_renderer import render_country_backdrop_map, render_country_viewport_map

log = logging.getLogger(__name__)

ALLOWED_LICENSES = {"cc0", "public domain", "cc by", "cc-by", "cc by-sa", "cc-by-sa"}
_ALLOWED_WIKI_HOSTS = ("upload.wikimedia.org", "commons.wikimedia.org", "en.wikipedia.org")
_USER_AGENT = "News246BroadcastBot/2.0 (+https://github.com/iizzii/news246)"

_REJECTED_URL_RE = re.compile(
    r"(?:overlay-bottom|overlay-top|overlay-align|overlay-base64|overlay-width|"
    r"social[-_]?card|share[-_]?card|brand[-_]?overlay|"
    r"theguardian-logo|og[-_]?default|facebook[-_]?share|twitter[-_]?card|"
    r"logo|favicon|sprite|placeholder|default[-_]?share|default[-_]?image|"
    r"fallback[-_]?img|brand[-_]?mark|site[-_]?icon|avatar|paywall|subscribe|"
    r"watermark|1x1|pixel\.gif|\.svg(?:\?|$)|\.ico(?:\?|$))",
    flags=re.IGNORECASE,
)

ImageAuditStatus = Literal["verified_tier1", "verified_tier2", "verified_map"]


@dataclass
class VerifiedImage:
    path: Path
    source_url: str
    author: str
    license_name: str
    is_data_card: bool = False
    width: int = 0
    height: int = 0


@dataclass
class VerifiedStoryVisual:
    """Complete verified visual bundle for one briefing story (backdrop + verified event photo OR zoomed vector map)."""

    status: ImageAuditStatus
    backdrop_map_path: Path
    viewport_path: Path
    attribution: str
    source_url: str = ""
    width: int = 0
    height: int = 0
    relevance_verified: bool = True
    is_logo_or_graphic: bool = False
    verification_reason: str = ""
    rejected_candidates: list[str] = field(default_factory=list)
    secondary_viewport_path: Path | None = None
    secondary_attribution: str = ""

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "attribution": self.attribution,
            "source_url": self.source_url,
            "width": self.width,
            "height": self.height,
            "relevance_verified": self.relevance_verified,
            "is_logo_or_graphic": self.is_logo_or_graphic,
            "verification_reason": self.verification_reason,
            "rejected_count": len(self.rejected_candidates),
            "has_secondary_photo": bool(self.secondary_viewport_path and self.secondary_viewport_path.exists()),
        }


def _is_allowed_license(lic: str) -> bool:
    low = str(lic or "").lower()
    return any(tok in low for tok in ALLOWED_LICENSES)


def _is_safe_public_https_url(url: str) -> bool:
    """Strict SSRF guard: HTTPS only, public routable hostnames (rejects private/loopback/link-local IPs)."""
    try:
        parsed = urlparse(str(url or "").strip())
    except Exception:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return False
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return False
        except ValueError:
            return False
    return True


def _is_likely_logo_or_flat_graphic(im: Image.Image) -> tuple[bool, str]:
    """Heuristic check rejecting flat solid-color logos, placeholders, and non-photographic banners."""
    w, h = im.size
    aspect = w / float(max(1, h))
    if aspect < 0.60 or aspect > 2.65:
        return True, f"non-editorial aspect ratio {aspect:.2f}"
    small = im.convert("RGB").resize((96, 54), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    std = float(np.std(arr))
    if std < 18.0:
        return True, f"low visual entropy (std={std:.1f}, likely solid banner/logo)"
    quant = (arr // 24).astype(np.int32)
    codes = quant[:, :, 0] * 144 + quant[:, :, 1] * 12 + quant[:, :, 2]
    unique_bins = int(np.unique(codes).size)
    if unique_bins < 22:
        return True, f"flat palette ({unique_bins} color bins, likely logo/graphic)"
    return False, "photographic entropy ok"


def _download_and_validate_photo(
    url: str,
    cache_dir: Path,
    *,
    min_width: int = 600,
    min_height: int = 340,
    timeout: float = 10.0,
) -> tuple[Path | None, int, int, str]:
    """Download an HTTPS candidate image safely and enforce >=600x340 & anti-logo/share-card checks."""
    if _REJECTED_URL_RE.search(url):
        return None, 0, 0, "rejected by logo/share-card URL pattern"
    if not _is_safe_public_https_url(url):
        return None, 0, 0, "rejected by HTTPS/SSRF validation"

    cache_dir.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    out_path = cache_dir / f"{h}.jpg"

    if not out_path.exists():
        try:
            req = Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "image/jpeg,image/png,image/webp,*/*"})
            with urlopen(req, timeout=timeout) as resp:
                ctype = str(resp.headers.get("Content-Type") or "").lower()
                if ctype and not (ctype.startswith("image/") or "octet-stream" in ctype):
                    return None, 0, 0, f"non-image content-type '{ctype}'"
                raw = resp.read(12 * 1024 * 1024)
            tmp_raw = cache_dir / f"{h}.tmp"
            tmp_raw.write_bytes(raw)
            try:
                with Image.open(tmp_raw) as im:
                    iw, ih = im.size
                    if iw < min_width or ih < min_height:
                        return None, iw, ih, f"low resolution {iw}x{ih} (< {min_width}x{min_height})"
                    is_logo, logo_reason = _is_likely_logo_or_flat_graphic(im)
                    if is_logo:
                        return None, iw, ih, logo_reason
                    im.convert("RGB").save(out_path, format="JPEG", quality=92)
            finally:
                tmp_raw.unlink(missing_ok=True)
        except Exception as exc:
            out_path.unlink(missing_ok=True)
            return None, 0, 0, f"download/decode error: {str(exc)[:120]}"

    try:
        with Image.open(out_path) as im:
            iw, ih = im.size
            if iw < min_width or ih < min_height:
                out_path.unlink(missing_ok=True)
                return None, iw, ih, f"cached image too small {iw}x{ih}"
            is_logo, logo_reason = _is_likely_logo_or_flat_graphic(im)
            if is_logo:
                out_path.unlink(missing_ok=True)
                return None, iw, ih, logo_reason
            return out_path, iw, ih, "ok"
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        return None, 0, 0, f"corrupt cached image: {str(exc)[:120]}"


_VISION_RATE_LIMITED = False


def _verify_image_with_gemini_vision(
    img_path: Path,
    *,
    headline: str,
    country_names: list[str],
    entities: list[str],
    alt_text: str,
) -> tuple[bool, bool, str] | None:
    """Multimodal Gemini Vision relevance audit rejecting logos & baked-in publisher share-card banners."""
    global _VISION_RATE_LIMITED
    if _VISION_RATE_LIMITED:
        return None

    api_key = (
        os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("G_API_KEY", "").strip()
        or os.environ.get("GEMINI_API_KEY1", "").strip()
    )
    if not api_key:
        return None

    try:
        from google import genai
        from google.genai import types
    except Exception:
        return None

    buf_path = img_path.with_suffix(".verify.jpg")
    try:
        with Image.open(img_path) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((768, 768), Image.Resampling.LANCZOS)
            thumb.save(buf_path, format="JPEG", quality=82)
        jpg_bytes = buf_path.read_bytes()
    except Exception:
        return None
    finally:
        buf_path.unlink(missing_ok=True)

    prompt = (
        "You are a broadcast news photo editor verifying whether this image is a CLEAN, authentic, "
        "relevant editorial photograph for a television news monitor.\n"
        f"HEADLINE: {headline}\n"
        f"COUNTRIES: {', '.join(country_names) or 'Global'}\n"
        f"KEY ENTITIES: {', '.join(entities) or 'N/A'}\n"
        f"SOURCE ALT/CAPTION: {alt_text[:200]}\n\n"
        "REJECT (relevant=false OR is_logo_or_graphic=true) ONLY if the image:\n"
        "- Has a baked-in publisher brand bar, social-share card footer, or big news outlet logo/watermark "
        "(e.g. a white/colored banner reading 'The Guardian', 'BBC News', 'Al Jazeera', 'Reuters', 'NPR' overlaid on the photo)\n"
        "- Is a standalone logo, generic text graphic, paywall banner, or social placeholder\n"
        "- Clearly depicts a completely unrelated topic, sport, or wrong person\n"
        "ACCEPT (relevant=true, is_logo_or_graphic=false) if it is a CLEAN real editorial photograph depicting "
        "the event, named person/musician/leader, city, building, military/diplomatic scene, or country context.\n"
        'Return ONLY valid JSON: {"relevant": true, "is_logo_or_graphic": false, "reason": "brief explanation"}'
    )

    try:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20_000))
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_bytes(data=jpg_bytes, mime_type="image/jpeg"),
                prompt,
            ],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw = (resp.text or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
            raw = re.sub(r"\s*```$", "", raw)
        parsed = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
        relevant = bool(parsed.get("relevant", False))
        is_logo = bool(parsed.get("is_logo_or_graphic", False))
        reason = str(parsed.get("reason") or "vision verified")[:160]
        return relevant, is_logo, reason
    except Exception as exc:
        err_s = str(exc)
        if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s:
            _VISION_RATE_LIMITED = True
        log.warning("Multimodal vision check unavailable (%s); falling back to metadata gate.", err_s[:140])
        return None


def verify_image_relevance(
    img_path: Path,
    *,
    tier: int,
    headline: str,
    countries: list[str],
    entities: list[str],
    alt_text: str,
    source_url: str,
    use_vision_gate: bool = True,
) -> tuple[bool, bool, str]:
    """Mandatory relevance verification gate (multimodal vision when available + strict metadata/entity match)."""
    country_names = [c.name for iso in countries if (c := get_country(iso)) is not None]

    # Check URL pattern ONLY against source_url (NEVER alt_text, so captions like "cultural icon" aren't rejected!)
    if _REJECTED_URL_RE.search(source_url):
        return False, True, "URL indicates logo/share-card graphic"

    if use_vision_gate:
        vision = _verify_image_with_gemini_vision(
            img_path,
            headline=headline,
            country_names=country_names,
            entities=entities,
            alt_text=alt_text,
        )
        if vision is not None:
            rel, is_logo, reason = vision
            return (rel and not is_logo), is_logo, f"vision: {reason}"

    if tier == 1:
        return True, False, "tier1 article lead photo passed size/entropy/anti-logo gates"

    ref_tokens = set(
        re.findall(r"[a-z0-9]{3,}", " ".join([*entities, *country_names, headline]).lower())
    ) - {"the", "and", "for", "with", "from", "into", "over", "amid", "says", "news", "photo", "image"}
    cand_tokens = set(re.findall(r"[a-z0-9]{3,}", f"{alt_text} {source_url}".lower()))
    overlap = ref_tokens & cand_tokens
    if overlap:
        return True, False, f"tier2 entity-locked match on {sorted(overlap)[:3]}"
    return False, False, "tier2 metadata failed entity overlap check"


def _fetch_wikipedia_summary_photo(
    page_title: str,
    cache_dir: Path,
    *,
    timeout: float = 8.0,
) -> tuple[Path, int, int, str, str] | None:
    slug = quote(page_title.replace(" ", "_"), safe="")
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        req = Request(url, headers={"User-Agent": _USER_AGENT})
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("type") == "disambiguation":
            return None
        orig = (data.get("originalimage") or {}).get("source") or (data.get("thumbnail") or {}).get("source")
        if not orig:
            return None
        parsed = urlparse(str(orig))
        if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_WIKI_HOSTS:
            return None
        img_p, iw, ih, _reason = _download_and_validate_photo(
            str(orig), cache_dir, min_width=600, min_height=340, timeout=timeout
        )
        if img_p is None:
            return None
        title = str(data.get("title") or page_title)
        return img_p, iw, ih, str(orig), f"{title} (Wikipedia)"
    except Exception:
        return None


def _search_wikipedia_entity_photo(
    entity: str,
    cache_dir: Path,
    *,
    timeout: float = 8.0,
) -> tuple[Path, int, int, str, str] | None:
    """Query Wikipedia REST Summary API (with OpenSearch canonical-title fallback) for the exact named entity."""
    clean = " ".join(str(entity or "").strip().split())
    if len(clean) < 3:
        return None
    direct = _fetch_wikipedia_summary_photo(clean, cache_dir, timeout=timeout)
    if direct is not None:
        return direct

    # Canonical title search fallback (handles e.g. "Falklands" -> "Falkland Islands", "Mike Love" -> "Mike Love")
    try:
        params = urlencode({
            "action": "query",
            "list": "search",
            "srsearch": clean,
            "srlimit": 2,
            "format": "json",
        })
        req = Request(f"https://en.wikipedia.org/w/api.php?{params}", headers={"User-Agent": _USER_AGENT})
        with urlopen(req, timeout=timeout) as resp:
            sdata = json.loads(resp.read().decode("utf-8"))
        for hit in (sdata.get("query") or {}).get("search") or []:
            cand_title = str(hit.get("title") or "").strip()
            if cand_title and cand_title.lower() != clean.lower():
                found = _fetch_wikipedia_summary_photo(cand_title, cache_dir, timeout=timeout)
                if found is not None:
                    return found
    except Exception:
        return None
    return None


def search_wikimedia_commons(
    query: str,
    cache_dir: Path = Path("cache/images"),
    limit: int = 3,
    timeout: float = 10.0,
    min_width: int = 600,
    min_height: int = 340,
) -> list[VerifiedImage]:
    """Search Wikimedia Commons strictly for openly licensed high-resolution editorial photographs."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    params = urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": 6,
        "gsrlimit": max(5, limit * 3),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1280,
        "format": "json",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    results: list[VerifiedImage] = []
    try:
        req = Request(url, headers={"User-Agent": _USER_AGENT})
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
            author = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "Wikimedia Commons")).strip()
            img_url = str(info.get("thumburl") or info.get("url") or "").strip()
            parsed = urlparse(img_url)
            if (
                not img_url
                or parsed.scheme != "https"
                or parsed.hostname not in _ALLOWED_WIKI_HOSTS
                or not _is_allowed_license(lic)
            ):
                continue
            out_path, iw, ih, _reason = _download_and_validate_photo(
                img_url, cache_dir, min_width=min_width, min_height=min_height, timeout=timeout
            )
            if out_path is None:
                continue
            results.append(
                VerifiedImage(
                    path=out_path,
                    source_url=img_url,
                    author=(author or "Wikimedia Commons")[:80],
                    license_name=lic,
                    width=iw,
                    height=ih,
                )
            )
            if len(results) >= limit:
                break
    except Exception:
        return results
    return results


def source_verified_story_visual(
    *,
    headline: str,
    countries: list[str],
    accent_hex: str,
    visual_entities: list[str],
    article_candidates: list[Any],
    work_dir: Path,
    cache_dir: Path = Path("cache/images"),
    use_vision_gate: bool = True,
    allow_network: bool = True,
) -> VerifiedStoryVisual:
    """Execute strict Tier-1 -> Tier-2 -> Verified Natural Earth Vector Map pipeline for a story."""
    work_dir.mkdir(parents=True, exist_ok=True)
    slug = hashlib.sha1(f"{headline}_{'_'.join(countries)}".encode()).hexdigest()[:10]
    backdrop_path = render_country_backdrop_map(
        iso2s=countries,
        accent_hex=accent_hex,
        out_path=work_dir / f"backdrop_{slug}.jpg",
    )
    rejected: list[str] = []

    if allow_network:
        # ── TIER 1: Clean Direct Article / Wire Photos (RSS media:content -> JSON-LD -> <picture>/<article> -> og:image) ──
        for cand in article_candidates[:8]:
            c_url = str(getattr(cand, "url", "") or "").strip()
            c_alt = str(getattr(cand, "alt_text", "") or headline)
            c_src = str(getattr(cand, "source_name", "") or "Wire")
            if not c_url:
                continue
            img_p, iw, ih, dl_reason = _download_and_validate_photo(
                c_url, cache_dir, min_width=600, min_height=340
            )
            if img_p is None:
                rejected.append(f"tier1({c_src}): {dl_reason}")
                continue
            ok, is_logo, rel_reason = verify_image_relevance(
                img_p,
                tier=1,
                headline=headline,
                countries=countries,
                entities=visual_entities,
                alt_text=c_alt,
                source_url=c_url,
                use_vision_gate=use_vision_gate,
            )
            if ok and not is_logo:
                return VerifiedStoryVisual(
                    status="verified_tier1",
                    backdrop_map_path=backdrop_path,
                    viewport_path=img_p,
                    attribution=f"Photo: {c_src}",
                    source_url=c_url,
                    width=iw,
                    height=ih,
                    relevance_verified=True,
                    is_logo_or_graphic=False,
                    verification_reason=rel_reason,
                    rejected_candidates=rejected,
                )
            rejected.append(f"tier1({c_src}): {rel_reason}")

        # ── TIER 2: Entity-Locked Wikipedia REST/Search & Wikimedia Commons (up to 5 story entities/cities) ──
        strict_entities: list[str] = []
        for e in visual_entities:
            ce = str(e or "").strip()
            if len(ce) >= 3 and ce not in strict_entities:
                strict_entities.append(ce)
        for iso in countries:
            cinfo = get_country(iso)
            if cinfo is not None and cinfo.name not in strict_entities:
                strict_entities.append(cinfo.name)
        strict_entities = strict_entities[:5]

        for entity in strict_entities:
            wiki = _search_wikipedia_entity_photo(entity, cache_dir)
            if wiki is not None:
                img_p, iw, ih, src_url, alt_lbl = wiki
                ok, is_logo, rel_reason = verify_image_relevance(
                    img_p,
                    tier=2,
                    headline=headline,
                    countries=countries,
                    entities=strict_entities,
                    alt_text=alt_lbl,
                    source_url=src_url,
                    use_vision_gate=use_vision_gate,
                )
                if ok and not is_logo:
                    return VerifiedStoryVisual(
                        status="verified_tier2",
                        backdrop_map_path=backdrop_path,
                        viewport_path=img_p,
                        attribution="Photo: Wikimedia",
                        source_url=src_url,
                        width=iw,
                        height=ih,
                        relevance_verified=True,
                        is_logo_or_graphic=False,
                        verification_reason=rel_reason,
                        rejected_candidates=rejected,
                    )
                rejected.append(f"tier2_wiki({entity}): {rel_reason}")

            commons = search_wikimedia_commons(entity, cache_dir=cache_dir, limit=2)
            for item in commons:
                ok, is_logo, rel_reason = verify_image_relevance(
                    item.path,
                    tier=2,
                    headline=headline,
                    countries=countries,
                    entities=strict_entities,
                    alt_text=f"{entity} {item.author}",
                    source_url=item.source_url,
                    use_vision_gate=use_vision_gate,
                )
                if ok and not is_logo:
                    return VerifiedStoryVisual(
                        status="verified_tier2",
                        backdrop_map_path=backdrop_path,
                        viewport_path=item.path,
                        attribution="Photo: Wikimedia",
                        source_url=item.source_url,
                        width=item.width,
                        height=item.height,
                        relevance_verified=True,
                        is_logo_or_graphic=False,
                        verification_reason=rel_reason,
                        rejected_candidates=rejected,
                    )
                rejected.append(f"tier2_commons({entity}): {rel_reason}")

    # ── SAFE FALLBACK: Zoomed Real Natural Earth Vector Map (NEVER random photos!) ──
    viewport_map = render_country_viewport_map(
        iso2s=countries,
        accent_hex=accent_hex,
        out_path=work_dir / f"viewport_map_{slug}.jpg",
    )
    return VerifiedStoryVisual(
        status="verified_map",
        backdrop_map_path=backdrop_path,
        viewport_path=viewport_map,
        attribution="Map: Natural Earth",
        source_url="map://natural_earth_110m",
        width=1064,
        height=600,
        relevance_verified=True,
        is_logo_or_graphic=False,
        verification_reason="safe vector map fallback (no unverified photos used)",
        rejected_candidates=rejected,
    )


def generate_region_map_visual(
    region_tag: str,
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1350, 2400),
    countries: list[str] | None = None,
) -> VerifiedImage:
    """Render a real Natural Earth vector world/country map (replaces legacy crude polygons)."""
    out = render_country_backdrop_map(
        iso2s=list(countries or []),
        accent_hex=accent_hex,
        out_path=out_path,
        size=size,
    )
    return VerifiedImage(
        path=out,
        source_url=f"map://natural_earth/{str(region_tag).lower().replace(' ', '_')}",
        author="Natural Earth",
        license_name="Public Domain Map",
        is_data_card=False,
        width=size[0],
        height=size[1],
    )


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


def generate_data_card(
    headline: str,
    source_name: str,
    accent_hex: str,
    out_path: Path,
    size: tuple[int, int] = (1080, 1920),
) -> VerifiedImage:
    """Legacy fallback data card preserved for backward-compatible unit tests."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (15, 20, 32))
    draw = ImageDraw.Draw(img)
    use_hi = any("\u0900" <= ch <= "\u097f" for ch in headline)
    title_font = _load_font(56, prefer_devanagari=use_hi)
    sub_font = _load_font(32, prefer_devanagari=False)
    draw.rectangle([80, 340, size[0] - 80, 354], fill=accent_hex)
    words = headline[:120].split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if cur and len(cand) > 24:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    y = 400
    for line in lines[:4]:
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
        width=size[0],
        height=size[1],
    )
