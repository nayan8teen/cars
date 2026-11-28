#!/usr/bin/env python3
"""Batch-generate day + night transparent studio car renders for platforms in manifest.json.

Two-stage consistency workflow (using `gemini-nano-banana-2.1` by default):
  1. Generate crisp daylight OEM studio shot on solid #FFFFFF background (DRLs ON).
  2. Edit THAT EXACT daylight image into a nighttime studio version (keeping pixel-for-pixel
     vehicle model year, trim, body geometry, wheels, and camera angle; switching to nighttime
     studio lighting with bright LED headlights & DRLs ON).
  3. Post-process both into defringed transparent PNGs (`<slug>/day.png` & `<slug>/night.png`).

Resumable: platforms that already have both `day.png` and `night.png` are skipped unless `--force`.

Usage:
    export GEMINI_API_KEY="..."
    uv run --with google-genai --with pillow --with numpy --with scipy --with rembg --with onnxruntime \
        generate_cars.py --only kia_carnival_4th_gen hyundai_ioniq_5 --force
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import sys
import time
from pathlib import Path

from google import genai
from google.genai import types
from PIL import Image

from postprocess import extract_foreground

ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = ROOT / "manifest.json"
DEFAULT_MODEL = "gemini-nano-banana-2.1"


def day_prompt(entry: dict) -> str:
    year = entry.get("latest_year")
    make = entry.get("make", "")
    model = entry.get("clean_model") or entry.get("model", "")
    year_str = f"{year} " if year else ""
    vehicle = f"{year_str}{make} {model}".strip()
    return (
        f"Generate a single ultra-realistic, razor-sharp OEM automotive studio photograph of a "
        f"{vehicle} in neutral metallic silver/titanium exterior paint. "
        "Angle & framing: Exact front-left three-quarter view — the front grille and headlights point "
        "toward the LEFT side of the image, the driver's side faces the camera at a 35-degree angle, "
        "and the rear is on the RIGHT. Camera at low automotive studio height (~10 degrees elevation). "
        "Full vehicle cleanly centered with generous padding around all four edges (no cropping). "
        "Lighting & lights: Crisp, clean bright daylight automotive studio lighting with realistic "
        "body-line reflections and clear glass; bright white LED daytime running lights (DRLs) turned ON. "
        "Background: Completely solid pure white (#FFFFFF) seamless studio cyclorama background with only "
        "a very soft, subtle contact shadow directly beneath the tires. No text, no watermarks, no floor lines, no props."
    )


def night_prompt(entry: dict) -> str:
    year = entry.get("latest_year")
    make = entry.get("make", "")
    model = entry.get("clean_model") or entry.get("model", "")
    year_str = f"{year} " if year else ""
    vehicle = f"{year_str}{make} {model}".strip()
    return (
        f"Edit this exact {vehicle} studio photograph to add nighttime studio lighting and headlights. "
        "CRITICAL: Do NOT redesign or alter the car in any way — keep the EXACT same vehicle model year, "
        "front grille, headlight housing shape, wheels, trim, camera angle, scale, and position. "
        "Lighting changes ONLY: transform the scene into sleek dark-studio nighttime lighting with moody "
        "overhead rim highlights along the body contours, darker tinted cabin glass, and turn ON the "
        "main LED headlights, signature LED DRLs, and side marker lights brightly with crisp realistic optical glow. "
        "Replace the white studio background with a completely solid flat #0A0B0E dark studio background with "
        "zero floor lines, zero floor reflections, zero text, zero watermarks, zero props."
    )


def extract_image_bytes(response) -> bytes | None:
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                return inline.data
    return None


def call_with_retry(fn, max_retries: int = 5):
    delay = 4.0
    for attempt in range(1, max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            msg = str(exc)
            if attempt == max_retries:
                raise
            is_rate_limit = "429" in msg or "RESOURCE_EXHAUSTED" in msg or "503" in msg
            sleep_s = delay * (2 ** (attempt - 1)) if is_rate_limit else 3.0
            print(f"  [retry {attempt}/{max_retries}] {msg[:140]} -> sleeping {sleep_s:.1f}s", flush=True)
            time.sleep(sleep_s)


def process_platform(client: genai.Client, model: str, entry: dict, force: bool = False) -> tuple[str, str]:
    slug = entry["slug"]
    out_dir = ROOT / slug
    day_path = out_dir / "day.png"
    night_path = out_dir / "night.png"

    if not force and day_path.exists() and night_path.exists():
        return slug, "skipped"

    out_dir.mkdir(parents=True, exist_ok=True)
    raw_day_img: Image.Image

    if force or not day_path.exists():
        resp_day = call_with_retry(
            lambda: client.models.generate_content(
                model=model,
                contents=day_prompt(entry),
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="16:9"),
                ),
            )
        )
        day_bytes = extract_image_bytes(resp_day)
        if not day_bytes:
            raise RuntimeError(f"No day image returned for {slug}")
        raw_day_img = Image.open(io.BytesIO(day_bytes)).convert("RGB")
        extract_foreground(raw_day_img, "day").save(day_path, format="PNG", optimize=True)
    else:
        # Composite existing transparent day.png onto white so the night edit has a clean studio reference.
        existing = Image.open(day_path).convert("RGBA")
        white_bg = Image.new("RGBA", existing.size, (255, 255, 255, 255))
        raw_day_img = Image.alpha_composite(white_bg, existing).convert("RGB")

    if force or not night_path.exists():
        resp_night = call_with_retry(
            lambda: client.models.generate_content(
                model=model,
                contents=[night_prompt(entry), raw_day_img],
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="16:9"),
                ),
            )
        )
        night_bytes = extract_image_bytes(resp_night)
        if not night_bytes:
            raise RuntimeError(f"No night image returned for {slug}")
        raw_night_img = Image.open(io.BytesIO(night_bytes)).convert("RGB")
        extract_foreground(raw_night_img, "night").save(night_path, format="PNG", optimize=True)

    return slug, "generated"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=os.environ.get("GEMINI_IMAGE_MODEL", DEFAULT_MODEL))
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--only", nargs="*", help="Only generate specific platform slugs")
    parser.add_argument("--limit", type=int, default=0, help="Stop after N generated platforms")
    parser.add_argument("--force", action="store_true", help="Regenerate existing images")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: Set GEMINI_API_KEY in your environment first.", file=sys.stderr)
        sys.exit(2)

    manifest = json.loads(MANIFEST_PATH.read_text())
    platforms = manifest["platforms"]
    if args.only:
        wanted = set(args.only)
        platforms = [p for p in platforms if p["slug"] in wanted or p["platform"] in wanted]
    if args.limit > 0:
        platforms = platforms[: args.limit]

    client = genai.Client(api_key=api_key)
    done = 0
    failed: list[tuple[str, str]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futs = {pool.submit(process_platform, client, args.model, p, args.force): p for p in platforms}
        for fut in concurrent.futures.as_completed(futs):
            p = futs[fut]
            done += 1
            try:
                slug, status = fut.result()
                print(f"[{done}/{len(platforms)}] {slug}: {status}", flush=True)
            except Exception as exc:
                failed.append((p["slug"], str(exc)))
                print(f"[{done}/{len(platforms)}] {p['slug']}: FAILED ({exc})", file=sys.stderr, flush=True)

    print(f"\nFinished {done} platforms. Failures: {len(failed)}")
    if failed:
        (ROOT / "failed.json").write_text(json.dumps(failed, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()
