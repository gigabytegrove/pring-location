"""Map pictures: streets, aerial photos, and photos with street names. Fetched and cached here, so no map provider ever sees a family phone."""
import asyncio
import hashlib
import io
import json
import logging
import math
import re
import secrets
import time
from pathlib import Path

import httpx
from PIL import Image, ImageChops, ImageFilter

from . import settings

log = logging.getLogger("pring")
LAYERS = ("street", "photo", "hybrid")
USGS = "usgs"  # public domain aerial photos of the United States
PHOTO_CREDIT = "Photos: USGS, USDA"
USGS_WIDE = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"
USGS_CLOSE = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage"
BLOCK_Z, BLOCK_PX = 16, 1024  # one sharp photo of this square, about 500 m wide, is cut into all the closer squares
HALF = 20037508.342789244
AGENT_WAIT = 25
gate = asyncio.Semaphore(8)
block_gate = asyncio.Semaphore(3)
blocks: dict[tuple, asyncio.Lock] = {}
resting: dict[tuple, float] = {}  # photos that just failed, and when to try them again


class NoPicture(Exception):
    pass
KINDS = ("PNG", "JPEG", "WEBP")  # what map providers send. Readers for anything else stay out of reach of whatever answers


def check_url(url: str) -> str:
    """An address for map squares. Raises ValueError with a reason."""
    url = url.strip()
    if not re.fullmatch(r"https?://[^\s\"'<>]{4,400}", url) or not all(k in url for k in ("{z}", "{x}", "{y}")):
        raise ValueError("A map address starts with https:// and contains {z}, {x} and {y}")
    return url


def sources(row: dict | None) -> dict:
    """What an admin chose under Settings, Maps, or else what .env says."""
    own = json.loads(row["value"]) if row else {}
    return {"street": own.get("street") or settings.TILE_URL, "street_credit": own.get("street_credit") or settings.TILE_ATTRIBUTION,
            "photo": own.get("photo") or settings.PHOTO_URL, "photo_credit": own.get("photo_credit") or (PHOTO_CREDIT if (own.get("photo") or settings.PHOTO_URL) == USGS else "")}


def root() -> Path:
    return settings.DATA_DIR / "tiles"


def folder(kind: str, url: str) -> Path:
    """Another provider gets another folder, so old and new pictures never mix."""
    return root() if kind == "street" and url == settings.TILE_URL else root() / f"{kind}-{hashlib.sha256(url.encode()).hexdigest()[:10]}"


def fresh(f: Path) -> bool:
    return f.is_file() and time.time() - f.stat().st_mtime < settings.TILE_CACHE_DAYS * 86400


def keep(f: Path, body: bytes) -> bytes:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix("." + secrets.token_hex(4))
    tmp.write_bytes(body)
    tmp.replace(f)
    return body


async def fetch(http: httpx.AsyncClient, url: str, params: dict | None = None, wait: float = 15) -> bytes:
    try:
        r = await http.get(url, params=params, timeout=wait)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise NoPicture(type(e).__name__) from e  # never the address: it can hold a key
    if not r.headers.get("content-type", "").startswith("image/"):
        raise NoPicture("not a picture")
    return r.content


async def cached(http, f: Path, url: str, z: int, x: int, y: int) -> bytes:
    if not fresh(f):
        try:
            async with gate:
                return await asyncio.to_thread(keep, f, await fetch(http, url.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))))
        except (NoPicture, OSError) as e:
            log.warning("Map square %s/%s/%s failed: %s", z, x, y, e)
            if not f.is_file():
                raise NoPicture("The map provider did not answer") from e
    return await asyncio.to_thread(f.read_bytes)


async def street(http, src: dict, z: int, x: int, y: int) -> bytes:
    return await cached(http, folder("street", src["street"]) / str(z) / str(x) / f"{y}.png", src["street"], z, x, y)


async def photo(http, src: dict, z: int, x: int, y: int) -> tuple[bytes, bool]:
    """The square, and whether it is as sharp as it gets."""
    if src["photo"] != USGS:
        return await cached(http, folder("photo", src["photo"]) / str(z) / str(x) / f"{y}.jpg", src["photo"], z, x, y), True
    base = folder("photo", USGS)
    if z <= BLOCK_Z:
        return await cached(http, base / str(z) / str(x) / f"{y}.jpg", USGS_WIDE, z, x, y), True
    f = base / str(z) / str(x) / f"{y}.jpg"
    if fresh(f):
        return await asyncio.to_thread(f.read_bytes), True
    up = z - BLOCK_Z
    try:
        body = await block(http, base, x >> up, y >> up)
        return await asyncio.to_thread(lambda: keep(f, cut(body, up, x, y))), True
    except (NoPicture, OSError):  # the close-up service is slow or down: enlarge the wider picture for now
        wide = await cached(http, base / str(BLOCK_Z) / str(x >> up) / f"{y >> up}.jpg", USGS_WIDE, BLOCK_Z, x >> up, y >> up)
        return await asyncio.to_thread(cut, wide, up, x, y), False


async def block(http, base: Path, bx: int, by: int) -> bytes:
    f = base / "close" / str(bx) / f"{by}.jpg"
    async with blocks.setdefault((bx, by), asyncio.Lock()):  # sixteen squares ask at once; one download answers them all
        try:
            if fresh(f):
                return await asyncio.to_thread(f.read_bytes)
            if resting.get((bx, by), 0) > time.monotonic():
                raise NoPicture("resting")
            side = 2 * HALF / 2 ** BLOCK_Z
            west, north = bx * side - HALF, HALF - by * side
            async with block_gate:
                want = {"bbox": f"{west},{north - side},{west + side},{north}", "bboxSR": 3857, "imageSR": 3857,
                        "size": f"{BLOCK_PX},{BLOCK_PX}", "format": "jpg", "f": "image"}
                try:
                    body = await fetch(http, USGS_CLOSE, want, AGENT_WAIT)
                except NoPicture:  # the service drops one now and then
                    await asyncio.sleep(1)
                    body = await fetch(http, USGS_CLOSE, want, AGENT_WAIT)
            resting.pop((bx, by), None)
            return await asyncio.to_thread(keep, f, body)
        except NoPicture as e:
            if resting.get((bx, by), 0) <= time.monotonic():
                resting[(bx, by)] = time.monotonic() + 45
                log.warning("Aerial photo %s/%s failed: %s", bx, by, e)
            raise
        finally:
            blocks.pop((bx, by), None)


def cut(body: bytes, up: int, x: int, y: int) -> bytes:
    """One square out of a wider picture, `up` levels closer."""
    im = Image.open(io.BytesIO(body), formats=KINDS).convert("RGB")
    n = im.width / 2 ** up
    left, top = (x % 2 ** up) * n, (y % 2 ** up) * n
    return jpeg(im.resize((256, 256), Image.LANCZOS, box=(left, top, left + n, top + n)))


def jpeg(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def names(street_square: bytes) -> Image.Image:
    """Names and roads lifted from the street map: names turn white with a dark edge, roads become a thin veil in their own color."""
    im = Image.open(io.BytesIO(street_square), formats=KINDS).convert("RGB")
    r, g, b = im.split()
    ink = im.convert("L").point(lambda v: max(0, min(255, int((150 - v) * 2.6))))
    edge = ink.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1)).point(lambda v: int(v * .75))
    white = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 70 if v >= 253 else 0)
    warm = ImageChops.darker(r.point(lambda v: 110 if v >= 225 else 0), ImageChops.subtract(r, b).point(lambda v: 110 if v >= 45 else 0))
    road = ImageChops.lighter(white, warm)
    out = im.convert("RGBA")
    out.putalpha(road)
    text = Image.merge("RGBA", (ink, ink, ink, ImageChops.lighter(ink, edge)))
    out.alpha_composite(text)
    return out


def blend(photo_square: bytes, street_square: bytes) -> bytes:
    im = Image.open(io.BytesIO(photo_square), formats=KINDS).convert("RGBA").resize((256, 256))
    im.alpha_composite(names(street_square).resize((256, 256)))
    return jpeg(im.convert("RGB"))


async def square(http, src: dict, layer: str, z: int, x: int, y: int) -> tuple[bytes, str, bool]:
    """Body, type, and whether it may be kept for long."""
    if layer == "street":
        return await street(http, src, z, x, y), "image/png", True
    if layer == "photo":
        body, good = await photo(http, src, z, x, y)
        return body, "image/jpeg", good
    f = folder("hybrid", src["photo"] + src["street"]) / str(z) / str(x) / f"{y}.jpg"
    if fresh(f):
        return await asyncio.to_thread(f.read_bytes), "image/jpeg", True
    (body, good), over = await asyncio.gather(photo(http, src, z, x, y), street(http, src, z, x, y), return_exceptions=False)
    mixed = await asyncio.to_thread(blend, body, over)
    if good:
        await asyncio.to_thread(keep, f, mixed)
    return mixed, "image/jpeg", good
