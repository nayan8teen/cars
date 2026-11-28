#!/usr/bin/env python3
"""Scrape official Kia US 360-degree exterior PNGs for all supported Kia platforms in manifest.json.

Saves into:
    /Volumes/Data/sunnypilot/car-hero-images/<platform_slug>/360/01.png .. 36.png

Usage:
    python3 /Volumes/Data/sunnypilot/car-hero-images/scrape_kia.py
"""
from __future__ import annotations

import concurrent.futures
import html as htmllib
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path("/Volumes/Data/sunnypilot/car-hero-images")
MANIFEST = ROOT / "manifest.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}

# Maps each Kia US model page slug to scrape its <mep-wrapper> highest-trim 360° metadata.
KIA_US_PAGES = [
    "carnival-mpv",
    "carnival-mpv-hybrid",
    "ev6",
    "ev9",
    "k4",
    "k5",
    "niro",
    "niro-ev",
    "seltos",
    "sorento",
    "sorento-hybrid",
    "sorento-plug-in-hybrid",
    "sportage",
    "sportage-hybrid",
    "sportage-plug-in-hybrid",
]

# Platform slug -> ordered candidate Kia US model page keys (or direct DAM fallback).
PLATFORM_TO_MODEL = {
    "kia_carnival_4th_gen": ["carnival-mpv-hybrid", "carnival-mpv"],
    "kia_ev6": ["ev6"],
    "kia_ev6_2025": ["ev6"],
    "kia_ev9": ["ev9"],
    "kia_k5_2021": ["k5"],
    "kia_k5_hev_2020": ["k5"],
    "kia_niro_ev": ["niro-ev"],
    "kia_niro_ev_2nd_gen": ["niro-ev"],
    "kia_niro_hev_2021": ["niro"],
    "kia_niro_hev_2nd_gen": ["niro"],
    "kia_niro_phev": ["niro-phev", "niro"],
    "kia_niro_phev_2022": ["niro-phev", "niro"],
    "kia_seltos": ["seltos"],
    "kia_sorento": ["sorento"],
    "kia_sorento_4th_gen": ["sorento"],
    "kia_sorento_hev_4th_gen": ["sorento-hybrid"],
    "kia_sorento_hev_4th_gen_lfa2": ["sorento-hybrid"],
    "kia_sportage_2026": ["sportage"],
    "kia_sportage_5th_gen": ["sportage"],
    "kia_sportage_hev_2026": ["sportage-hybrid"],
}

# Known direct DAM entries for models whose landing page lacks <mep-wrapper> (e.g. niro-phev).
DIRECT_DAM_FALLBACKS = {
    "niro-phev": {
        "dam_model": "niro-phev",
        "year": 2026,
        "trim": "sx-touring",
        "hex": "ffffff",
        "base_360": "https://www.kia.com/us/content/dam/kia/us/en/vehicles/niro-phev/2026/trims/sx-touring/exterior/ffffff/360",
    }
}


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", errors="ignore")


def head_ok(url: str) -> bool:
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def download_file(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 1000:
        return True
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        if len(data) < 1000:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def scrape_model_pages() -> dict[str, dict]:
    catalog: dict[str, dict] = dict(DIRECT_DAM_FALLBACKS)
    for page_slug in KIA_US_PAGES:
        url = f"https://www.kia.com/us/en/{page_slug}"
        try:
            html = fetch_text(url)
        except Exception as e:
            print(f"[warn] {page_slug}: {e}")
            continue
        m = re.search(r"<mep-wrapper[^>]+>", html)
        if not m:
            continue
        tag = htmllib.unescape(m.group(0))
        di = re.search(
            r":default-image=\"'(/us/content/dam/kia/us/en/vehicles/([a-z0-9\-]+)/([0-9]{4})/trims/([a-z0-9\-]+)/exterior/([0-9a-f]{6})/360)/[0-9]+\.png'\"",
            tag,
        )
        if not di:
            continue
        catalog[page_slug] = {
            "dam_model": di.group(2),
            "year": int(di.group(3)),
            "trim": di.group(4),
            "hex": di.group(5),
            "base_360": "https://www.kia.com" + di.group(1),
        }
        print(f"Discovered {page_slug:26s} -> {di.group(2)}/{di.group(3)}/{di.group(4)}/{di.group(5)}")
    return catalog


def resolve_best_360_base(entry: dict, catalog: dict[str, dict]) -> dict | None:
    slug = entry["slug"]
    target_year = entry.get("latest_year")
    candidates = PLATFORM_TO_MODEL.get(slug, [])

    for model_key in candidates:
        meta = catalog.get(model_key)
        if not meta:
            continue
        dam_model = meta["dam_model"]
        trim = meta["trim"]
        hex_code = meta["hex"]

        # Try exact latest supported year first, then walk forward/backward to find closest hosted year.
        years_to_try: list[int] = []
        if target_year:
            years_to_try.append(target_year)
            for delta in (1, -1, 2, -2):
                y = target_year + delta
                if 2018 <= y <= 2027 and y not in years_to_try:
                    years_to_try.append(y)
        if meta["year"] not in years_to_try:
            years_to_try.append(meta["year"])

        for y in years_to_try:
            base = f"https://www.kia.com/us/content/dam/kia/us/en/vehicles/{dam_model}/{y}/trims/{trim}/exterior/{hex_code}/360"
            if head_ok(f"{base}/36.png") and head_ok(f"{base}/01.png"):
                return {
                    "model_key": model_key,
                    "dam_model": dam_model,
                    "target_year": target_year,
                    "resolved_year": y,
                    "trim": trim,
                    "hex": hex_code,
                    "base_360": base,
                }
    return None


def download_360_set(slug: str, resolved: dict) -> int:
    out_dir = ROOT / slug / "360"
    out_dir.mkdir(parents=True, exist_ok=True)
    base = resolved["base_360"]

    def _one(idx: int) -> bool:
        fname = f"{idx:02d}.png"
        return download_file(f"{base}/{fname}", out_dir / fname)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(_one, range(1, 37)))
    return sum(1 for ok in results if ok)


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    kias = [p for p in manifest["platforms"] if p["make"].lower() == "kia"]
    print(f"Found {len(kias)} Kia platforms in manifest.json\n")

    catalog = scrape_model_pages()
    print()

    report = {"downloaded": [], "missing": []}
    for entry in kias:
        slug = entry["slug"]
        resolved = resolve_best_360_base(entry, catalog)
        if not resolved:
            print(f"[MISS] {slug:32s} ({entry['latest_year']} {entry['model']}) -> not on kia.com/us")
            report["missing"].append({
                "slug": slug,
                "platform": entry["platform"],
                "latest_year": entry["latest_year"],
                "model": entry["model"],
            })
            continue

        count = download_360_set(slug, resolved)
        resolved["slug"] = slug
        resolved["platform"] = entry["platform"]
        resolved["frames"] = count
        report["downloaded"].append(resolved)
        print(
            f"[OK]   {slug:32s} -> {resolved['dam_model']}/{resolved['resolved_year']}/"
            f"{resolved['trim']}/{resolved['hex']} ({count}/36 frames)"
        )

    (ROOT / "kia_scrape_report.json").write_text(json.dumps(report, indent=2))
    print(f"\nDone! Downloaded: {len(report['downloaded'])}/{len(kias)} Kia platforms. Missing: {len(report['missing'])}.")


if __name__ == "__main__":
    main()
