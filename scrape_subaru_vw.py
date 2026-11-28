#!/usr/bin/env python3
"""Scrape official transparent studio hero PNGs for Subaru (subaru.com) and Volkswagen (vw.com + volkswagen.de).

Saves into:
    /Volumes/Data/sunnypilot/car-hero-images/<platform_slug>/hero.png
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import urllib.parse
from pathlib import Path

from PIL import Image

ROOT = Path("/Volumes/Data/sunnypilot/car-hero-images")
MANIFEST = ROOT / "manifest.json"


def curl_text(url: str) -> str:
    return subprocess.run(
        ["curl", "-sL", "--max-time", "18", "-A", "Mozilla/5.0", url],
        capture_output=True,
        text=True,
    ).stdout


def curl_bytes(url: str) -> bytes | None:
    res = subprocess.run(
        ["curl", "-fsSL", "--max-time", "20", "-A", "Mozilla/5.0", url],
        capture_output=True,
    )
    if res.returncode != 0 or len(res.stdout) < 4000:
        return None
    return res.stdout


def save_as_png(data: bytes, dest: Path) -> bool:
    try:
        img = Image.open(io.BytesIO(data)).convert("RGBA")
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format="PNG", optimize=True)
        return True
    except Exception:
        return False


def scrape_subaru(platforms: list[dict]) -> tuple[list[dict], list[dict]]:
    html = curl_text("https://www.subaru.com/vehicles.html")
    assets = sorted(set(re.findall(
        r"https://s7d1\.scene7\.com/is/image/scomv2/[A-Za-z0-9_]+default_nav[A-Za-z0-9_\-]*",
        html,
    )))
    by_code: dict[str, str] = {}
    for a in assets:
        code = a.rsplit("/", 1)[-1].split("_")[0].upper()
        by_code[code] = a + "?fmt=png-alpha&wid=1280"

    code_map = {
        "ascent": "ASC",
        "crosstrek": "CTK",
        "forester": "FOR",
        "impreza": "IMP",
        "legacy": "LEG",
        "outback": "OBK",
        "solterra": "SOL",
        "wrx": "WRX",
    }

    ok_list, miss_list = [], []
    for p in platforms:
        slug = p["slug"]
        model_low = (p.get("clean_model") or p["model"]).lower()
        code = next((c for k, c in code_map.items() if k in model_low), None)
        url = by_code.get(code) if code else None
        if not url and code == "LEG":
            url = "https://s7d1.scene7.com/is/image/scomv2/LEG_default_nav-6?fmt=png-alpha&wid=1280"
        data = curl_bytes(url) if url else None
        if data and save_as_png(data, ROOT / slug / "hero.png"):
            ok_list.append({"slug": slug, "make": "Subaru", "url": url})
            print(f"[OK]   {slug:34s} -> Subaru {code}")
        else:
            miss_list.append({"slug": slug, "make": "Subaru", "model": p["model"], "year": p["latest_year"]})
            print(f"[MISS] {slug:34s} ({p['model']})")
    return ok_list, miss_list


def scrape_vw(platforms: list[dict]) -> tuple[list[dict], list[dict]]:
    catalog: dict[str, str] = {}
    for page_url in ("https://www.vw.com/en/models.html", "https://www.volkswagen.de/de/modelle.html"):
        raw = curl_text(page_url)
        decoded = urllib.parse.unquote(raw).replace('\\"', '"')
        for m in re.finditer(
            r'"name":"([^"]+)","media":\{"modelImage":\{"type":"[^"]+","url":"(https://media\.vw\.mediaservice\.avp\.tech/media/fast/[^"]+)"',
            decoded,
        ):
            name = m.group(1).strip().lower()
            if name not in catalog:
                catalog[name] = m.group(2)
                print(f"VW discovered: {name:24s} -> {m.group(2)[:65]}...")

    # Match VW platforms against discovered catalog names
    ok_list, miss_list = [], []
    for p in platforms:
        slug = p["slug"]
        model_low = (p.get("clean_model") or p["model"]).lower()
        # Normalize keywords
        match_url = None
        for key in (
            model_low,
            model_low.replace(" cross sport", ""),
            model_low.replace(" gti", ""),
            model_low.replace(" r", ""),
            model_low.replace(" alltrack", ""),
            model_low.replace(" sportwagen", ""),
            model_low.split()[0],
        ):
            for cname, curl_u in catalog.items():
                if key == cname or (len(key) >= 4 and key in cname):
                    match_url = curl_u
                    break
            if match_url:
                break

        data = curl_bytes(match_url) if match_url else None
        if data and save_as_png(data, ROOT / slug / "hero.png"):
            ok_list.append({"slug": slug, "make": "Volkswagen", "url": match_url})
            print(f"[OK]   {slug:34s} -> VW ({model_low})")
        else:
            miss_list.append({"slug": slug, "make": "Volkswagen", "model": p["model"], "year": p["latest_year"]})
            print(f"[MISS] {slug:34s} ({p['model']})")
    return ok_list, miss_list


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    subarus = [p for p in manifest["platforms"] if p["make"] == "Subaru"]
    vws = [p for p in manifest["platforms"] if p["make"] == "Volkswagen"]

    sub_ok, sub_miss = scrape_subaru(subarus)
    print()
    vw_ok, vw_miss = scrape_vw(vws)

    report = {"downloaded": sub_ok + vw_ok, "missing": sub_miss + vw_miss}
    (ROOT / "subaru_vw_scrape_report.json").write_text(json.dumps(report, indent=2))
    print(f"\nSubaru+VW Done! Subaru: {len(sub_ok)}/{len(subarus)}, VW: {len(vw_ok)}/{len(vws)}")


if __name__ == "__main__":
    main()
