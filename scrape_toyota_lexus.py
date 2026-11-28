#!/usr/bin/env python3
"""Scrape official transparent studio PNGs for all supported Toyota & Lexus platforms.

Saves into:
    /Volumes/Data/sunnypilot/car-hero-images/<platform_slug>/hero.png
"""
from __future__ import annotations

import concurrent.futures
import json
import subprocess
from pathlib import Path

ROOT = Path("/Volumes/Data/sunnypilot/car-hero-images")
MANIFEST = ROOT / "manifest.json"
UA_STR = "Mozilla/5.0"

TOYOTA_MODEL_SLUGS = {
    "toyota_avalon": ["avalon"],
    "toyota_avalon_2019": ["avalon"],
    "toyota_avalon_tss2": ["avalon"],
    "toyota_camry": ["camry"],
    "toyota_camry_tss2": ["camry"],
    "toyota_chr": ["chr", "c-hr"],
    "toyota_chr_tss2": ["chr", "c-hr"],
    "toyota_corolla": ["corolla"],
    "toyota_corolla_tss2": ["corolla", "ux"],
    "toyota_highlander": ["highlander"],
    "toyota_highlander_tss2": ["highlander"],
    "toyota_mirai": ["mirai"],
    "toyota_prius": ["prius"],
    "toyota_prius_tss2": ["prius"],
    "toyota_prius_v": ["prius"],
    "toyota_rav4": ["rav4"],
    "toyota_rav4h": ["rav4hybrid", "rav4"],
    "toyota_rav4_prime": ["rav4prime", "rav4pluginhybrid", "rav4"],
    "toyota_rav4_tss2": ["rav4"],
    "toyota_rav4_tss2_2022": ["rav4"],
    "toyota_rav4_tss2_2023": ["rav4"],
    "toyota_sienna": ["sienna"],
    "toyota_sienna_4th_gen": ["sienna"],
    "toyota_yaris": ["yaris"],
}

LEXUS_MODEL_SLUGS = {
    "lexus_es": ["es"],
    "lexus_es_tss2": ["es"],
    "lexus_is": ["is"],
    "lexus_is_tss2": ["is"],
    "lexus_lc_tss2": ["lc"],
    "lexus_ls": ["ls"],
    "lexus_nx": ["nx"],
    "lexus_nx_tss2": ["nx"],
    "lexus_rc": ["rc"],
    "lexus_rc_tss2": ["rc"],
    "lexus_rx": ["rx"],
    "lexus_rx_tss2": ["rx"],
}


def download_if_valid(url: str, dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    res = subprocess.run(
        ["curl", "-fsSL", "--max-time", "15", "-A", UA_STR, url, "-o", str(tmp)],
        capture_output=True,
    )
    if res.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        return False
    data = tmp.read_bytes()
    if len(data) < 5000 or not data.startswith(b"\x89PNG"):
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def try_toyota(entry: dict) -> dict | None:
    slug = entry["slug"]
    target_year = entry.get("latest_year") or 2025
    models = TOYOTA_MODEL_SLUGS.get(slug, [])
    years = [target_year] + [y for y in (2026, 2025, 2024, 2023, 2022) if y != target_year]
    for model in models:
        for y in years:
            url = f"https://tmna.aemassets.toyota.com/is/image/toyota/toyota/jellies/relative/{y}/{model}/base.png?fmt=png-alpha&wid=1280"
            if download_if_valid(url, ROOT / slug / "hero.png"):
                return {"slug": slug, "make": "Toyota", "year": y, "model": model, "url": url}
    return None


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    toyotas = [p for p in manifest["platforms"] if p["make"] == "Toyota" or p["slug"] == "toyota_corolla_tss2"]

    report = {"downloaded": [], "missing": []}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(try_toyota, p): p for p in toyotas}
        for fut in concurrent.futures.as_completed(futs):
            p = futs[fut]
            res = fut.result()
            if res:
                report["downloaded"].append(res)
                print(f"[OK]   {res['slug']:30s} -> {res['year']}/{res['model']}")
            else:
                report["missing"].append({"slug": p["slug"], "make": p["make"], "model": p["model"], "year": p["latest_year"]})
                print(f"[MISS] {p['slug']:30s} ({p['latest_year']} {p['model']})")

    (ROOT / "toyota_scrape_report.json").write_text(json.dumps(report, indent=2))
    print(f"\nToyota Done! Downloaded: {len(report['downloaded'])}/{len(toyotas)}, Missing: {len(report['missing'])}")


if __name__ == "__main__":
    main()
