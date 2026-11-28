#!/usr/bin/env python3
"""Scrape official transparent studio hero PNGs for Hyundai & Genesis platforms from hyundaiusa.com and genesis.com.

Saves into:
    /Volumes/Data/sunnypilot/car-hero-images/<platform_slug>/hero.png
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

HYUNDAI_PAGES = [
    "elantra", "elantra-hybrid", "elantra-n",
    "ioniq-5", "ioniq-5-n", "ioniq-6", "ioniq-9",
    "kona", "kona-electric",
    "palisade", "santa-cruz",
    "santa-fe", "santa-fe-hybrid",
    "sonata", "sonata-hybrid",
    "tucson", "tucson-hybrid", "tucson-plug-in-hybrid",
    "venue", "nexo",
]

GENESIS_PAGES = [
    "g70", "g80", "electrified-g80", "g90",
    "gv60", "gv70", "electrified-gv70", "gv80",
]

HYUNDAI_PLATFORM_MAP = {
    "hyundai_elantra": ["elantra"],
    "hyundai_elantra_2021": ["elantra"],
    "hyundai_elantra_2022_non_scc": ["elantra"],
    "hyundai_elantra_gt_i30": ["elantra"],
    "hyundai_elantra_hev_2021": ["elantra-hybrid", "elantra"],
    "hyundai_ioniq_5": ["ioniq-5"],
    "hyundai_ioniq_5_pe": ["ioniq-5"],
    "hyundai_ioniq_6": ["ioniq-6"],
    "hyundai_ioniq_9": ["ioniq-9"],
    "hyundai_kona": ["kona"],
    "hyundai_kona_2022": ["kona"],
    "hyundai_kona_2nd_gen": ["kona"],
    "hyundai_kona_ev": ["kona-electric", "kona"],
    "hyundai_kona_ev_2022": ["kona-electric", "kona"],
    "hyundai_kona_ev_2nd_gen": ["kona-electric", "kona"],
    "hyundai_kona_ev_non_scc": ["kona-electric", "kona"],
    "hyundai_kona_hev": ["kona"],
    "hyundai_kona_non_scc": ["kona"],
    "hyundai_nexo_1st_gen": ["nexo"],
    "hyundai_palisade": ["palisade"],
    "hyundai_santa_cruz_1st_gen": ["santa-cruz"],
    "hyundai_santa_fe": ["santa-fe"],
    "hyundai_santa_fe_2022": ["santa-fe"],
    "hyundai_santa_fe_hev_2022": ["santa-fe-hybrid", "santa-fe"],
    "hyundai_santa_fe_hev_5th_gen": ["santa-fe-hybrid", "santa-fe"],
    "hyundai_santa_fe_phev_2022": ["santa-fe-hybrid", "santa-fe"],
    "hyundai_sonata": ["sonata"],
    "hyundai_sonata_2024": ["sonata"],
    "hyundai_sonata_hybrid": ["sonata-hybrid", "sonata"],
    "hyundai_sonata_lf": ["sonata"],
    "hyundai_tucson": ["tucson"],
    "hyundai_tucson_4th_gen": ["tucson"],
    "hyundai_venue_2021_non_scc": ["venue"],
}

GENESIS_PLATFORM_MAP = {
    "genesis_g70": ["g70"],
    "genesis_g70_2020": ["g70"],
    "genesis_g80": ["g80"],
    "genesis_g80_2nd_gen_fl": ["g80"],
    "hyundai_genesis": ["g80"],
    "genesis_g90": ["g90"],
    "genesis_gv60_ev_1st_gen": ["gv60"],
    "genesis_gv70_1st_gen": ["gv70"],
    "genesis_gv70_electrified_1st_gen": ["electrified-gv70", "gv70"],
    "genesis_gv70_electrified_2nd_gen": ["electrified-gv70", "gv70"],
    "genesis_gv80": ["gv80"],
    "genesis_gv80_2025": ["gv80"],
}

TRIM_RANK_KEYWORDS = [
    ("calligraphy", 100),
    ("prestige", 95),
    ("pst", 95),
    ("limited", 90),
    ("performance", 85),
    ("ultimate", 85),
    ("n-line", 80),
    ("xrt", 75),
    ("advanced", 70),
    ("adv", 70),
    ("sel-convenience", 60),
    ("sel", 50),
    ("se", 30),
]


def trim_score(asset_url: str) -> int:
    low = asset_url.lower()
    score = 0
    for kw, pts in TRIM_RANK_KEYWORDS:
        if kw in low:
            score = max(score, pts)
    # Prefer newer model years slightly if same trim
    ym = re.search(r"/20([2-3][0-9])-", low)
    if ym:
        score += int(ym.group(1)) // 10
    # Prefer metallic silver/gray/white slightly over bright colors
    for neutral in ("silver", "gray", "grey", "titanium", "gravity", "savile", "uyuni", "alta"):
        if neutral in low:
            score += 3
            break
    return score


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=18) as r:
        return r.read().decode("utf-8", errors="ignore")


def download_png(url: str, dest: Path) -> bool:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        if len(data) < 5000 or not data.startswith(b"\x89PNG"):
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def scrape_hyundai_catalog() -> dict[str, str]:
    catalog: dict[str, str] = {}

    def _one(slug: str) -> tuple[str, str | None]:
        try:
            html = htmllib.unescape(fetch_text(f"https://www.hyundaiusa.com/us/en/vehicles/{slug}"))
        except Exception:
            return slug, None
        hits = sorted(set(re.findall(
            r"https://s7d1\.scene7\.com/is/image/hyundai/[a-zA-Z0-9_\-]+centered-browse-hero",
            html,
        )))
        if not hits:
            hits = sorted(set(re.findall(
                r"https://s7d1\.scene7\.com/is/image/hyundai/[a-zA-Z0-9_\-]+(?:browse-hero|trims-hero|vehicle-card)[a-zA-Z0-9_\-]*",
                html,
            )))
        if not hits:
            return slug, None
        best = max(hits, key=trim_score)
        return slug, best + "?fmt=png-alpha&wid=1280"

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for slug, url in pool.map(_one, HYUNDAI_PAGES):
            if url:
                catalog[slug] = url
                print(f"Hyundai {slug:22s} -> {url.split('/')[-1][:75]}")
            else:
                print(f"Hyundai {slug:22s} -> NONE")
    return catalog


def scrape_genesis_catalog() -> dict[str, str]:
    catalog: dict[str, str] = {}

    def _one(slug: str) -> tuple[str, str | None]:
        try:
            html = htmllib.unescape(fetch_text(f"https://www.genesis.com/us/en/{slug}"))
        except Exception:
            return slug, None
        # Prefer transparent studio front-driver-angle renders
        hits = sorted(set(re.findall(
            r"https://s7d1\.scene7\.com/is/image/hyundai/[a-zA-Z0-9_\-]+frontdrvrangle-studio[a-zA-Z0-9_\-]*",
            html,
        )))
        if not hits:
            hits = sorted(set(re.findall(
                r"https://s7d1\.scene7\.com/is/image/hyundai/[a-zA-Z0-9_\-]+front-driver-angle[a-zA-Z0-9_\-]*",
                html,
            )))
        if not hits:
            # Filter out coupe when scraping standard gv80
            hits = sorted(set(re.findall(
                r"https://s7d1\.scene7\.com/is/image/hyundai/202[4-7]-" + re.escape(slug.replace("electrified-", "")) + r"[a-zA-Z0-9_\-]+studio[a-zA-Z0-9_\-]*",
                html,
            )))
        if slug == "gv80":
            non_coupe = [h for h in hits if "coupe" not in h.lower()]
            if non_coupe:
                hits = non_coupe
        if not hits:
            return slug, None
        best = max(hits, key=trim_score)
        return slug, best + "?fmt=png-alpha&wid=1280"

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for slug, url in pool.map(_one, GENESIS_PAGES):
            if url:
                catalog[slug] = url
                print(f"Genesis {slug:22s} -> {url.split('/')[-1][:75]}")
            else:
                print(f"Genesis {slug:22s} -> NONE")
    return catalog


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    h_cat = scrape_hyundai_catalog()
    g_cat = scrape_genesis_catalog()

    report = {"downloaded": [], "missing": []}
    for entry in manifest["platforms"]:
        make = entry["make"]
        slug = entry["slug"]
        if make == "Hyundai":
            cands = HYUNDAI_PLATFORM_MAP.get(slug, [])
            cat = h_cat
        elif make == "Genesis":
            cands = GENESIS_PLATFORM_MAP.get(slug, [])
            cat = g_cat
        else:
            continue

        url = next((cat[c] for c in cands if c in cat), None)
        if not url:
            report["missing"].append({"slug": slug, "make": make, "model": entry["model"], "year": entry["latest_year"]})
            continue
        ok = download_png(url, ROOT / slug / "hero.png")
        if ok:
            report["downloaded"].append({"slug": slug, "make": make, "url": url})
        else:
            report["missing"].append({"slug": slug, "make": make, "model": entry["model"], "year": entry["latest_year"], "failed_url": url})

    # Ensure all scraped Kia folders also have hero.png (= 360/36.png) for uniform lookup.
    for kia_36 in ROOT.glob("kia_*/360/36.png"):
        hero = kia_36.parent.parent / "hero.png"
        if not hero.exists():
            hero.write_bytes(kia_36.read_bytes())

    (ROOT / "hyundai_genesis_scrape_report.json").write_text(json.dumps(report, indent=2))
    print(f"\nHyundai+Genesis Done! Downloaded: {len(report['downloaded'])}/57, Missing: {len(report['missing'])}")


if __name__ == "__main__":
    main()
