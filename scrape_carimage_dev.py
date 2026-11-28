#!/usr/bin/env python3
"""Politely fill all missing platforms in /Volumes/Data/sunnypilot/car-hero-images/ from carimage.dev.

Uses carimage.dev's public image-sitemaps to resolve exact verified `front-3-4-600.webp` URLs
with zero wasted 404 probes, then downloads sequentially with polite pacing and 429 backoff.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from PIL import Image

ROOT = Path("/Volumes/Data/sunnypilot/car-hero-images")
MANIFEST = ROOT / "manifest.json"


def curl_text(url: str) -> str:
    return subprocess.run(
        ["curl", "-sL", "--max-time", "25", "-A", "Mozilla/5.0", url],
        capture_output=True,
        text=True,
    ).stdout


def curl_download_polite(url: str, max_retries: int = 5) -> bytes | None:
    """Download a single URL, backing off politely on HTTP 429."""
    delay = 15.0
    for attempt in range(1, max_retries + 1):
        res = subprocess.run(
            [
                "curl", "-sL", "--max-time", "25", "-A", "Mozilla/5.0",
                "-w", "\n%{http_code}", url,
            ],
            capture_output=True,
        )
        raw = res.stdout
        if b"\n" not in raw:
            return None
        body, code_bytes = raw.rsplit(b"\n", 1)
        code = code_bytes.decode("ascii", errors="ignore").strip()
        if code == "200" and len(body) > 2000:
            return body
        if code == "429":
            if attempt == max_retries:
                print(f"  [429] gave up on {url}", flush=True)
                return None
            print(f"  [429] rate-limited (attempt {attempt}/{max_retries}) -> sleeping {delay:.0f}s...", flush=True)
            time.sleep(delay)
            delay = min(delay * 2.0, 120.0)
            continue
        return None
    return None


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def load_image_sitemap_index() -> dict[str, dict[str, dict[int, str]]]:
    """Parse carimage.dev image sitemaps -> {make: {model: {year: best_front_3_4_url}}}."""
    # Prefer neutral colors in order
    color_rank = {"silver": 0, "gray": 1, "grey": 1, "white": 2, "black": 3, "blue": 4}
    best: dict[str, dict[str, dict[int, tuple[int, str]]]] = defaultdict(lambda: defaultdict(dict))

    for sm_url in (
        "https://carimage.dev/image-sitemap.xml",
        "https://carimage.dev/image-sitemap/1.xml",
        "https://carimage.dev/image-sitemap/2.xml",
    ):
        xml = curl_text(sm_url)
        for full_url, mk, mdl, yr_s, color in re.findall(
            r"(https://carimage\.dev/images/previews/([a-z0-9\-]+)/([a-z0-9\-]+)/([0-9]{4})/([a-z0-9\-]+)/front-3-4-600\.webp)",
            xml,
        ):
            yr = int(yr_s)
            rank = color_rank.get(color, 10)
            cur = best[mk][mdl].get(yr)
            if cur is None or rank < cur[0]:
                best[mk][mdl][yr] = (rank, full_url)

    return {
        mk: {mdl: {yr: u for yr, (_, u) in yrs.items()} for mdl, yrs in mdls.items()}
        for mk, mdls in best.items()
    }


MODEL_ALIASES: dict[tuple[str, str], list[str]] = {
    ("hyundai", "azera"): ["azera", "grandeur"],
    ("hyundai", "azera-hybrid"): ["azera", "grandeur"],
    ("hyundai", "elantra-gt"): ["elantra-gt", "i30", "elantra"],
    ("hyundai", "ioniq-hybrid"): ["ioniq-hybrid", "ioniq"],
    ("hyundai", "ioniq-electric"): ["ioniq-electric", "ioniq"],
    ("hyundai", "ioniq-plug-in-hybrid"): ["ioniq-plug-in-hybrid", "ioniq-phev", "ioniq"],
    ("hyundai", "ioniq-5-pe"): ["ioniq-5"],
    ("hyundai", "kona-electric"): ["kona-electric", "kona-ev", "kona"],
    ("hyundai", "kona-hybrid"): ["kona-hybrid", "kona"],
    ("hyundai", "santa-fe-hybrid"): ["santa-fe-hybrid", "santa-fe"],
    ("hyundai", "santa-fe-plug-in-hybrid"): ["santa-fe-plug-in-hybrid", "santa-fe"],
    ("kia", "ceed-plug-in-hybrid"): ["ceed", "xceed"],
    ("kia", "k7"): ["k7", "cadenza"],
    ("kia", "k8-hybrid"): ["k8", "cadenza"],
    ("kia", "optima-hybrid"): ["optima-hybrid", "optima"],
    ("honda", "cr-v-hybrid"): ["cr-v-hybrid", "cr-v"],
    ("honda", "accord-hybrid"): ["accord-hybrid", "accord"],
    ("honda", "clarity-plug-in-hybrid"): ["clarity", "clarity-plug-in-hybrid"],
    ("honda", "e"): ["e", "honda-e"],
    ("honda", "fit"): ["fit", "jazz"],
    ("lexus", "ct-hybrid"): ["ct", "ct-200h"],
    ("lexus", "es"): ["es", "es-350", "es-300h"],
    ("lexus", "gs-f"): ["gs-f", "gs"],
    ("lexus", "is"): ["is", "is-350", "is-300"],
    ("lexus", "lc"): ["lc", "lc-500"],
    ("lexus", "ls"): ["ls", "ls-500"],
    ("lexus", "nx"): ["nx", "nx-350", "nx-300"],
    ("lexus", "rc"): ["rc", "rc-350", "rc-f"],
    ("lexus", "rx"): ["rx", "rx-350"],
    ("lexus", "ux-hybrid"): ["ux", "ux-250h"],
    ("chevrolet", "bolt-euv"): ["bolt-euv", "bolt-ev", "bolt"],
    ("chevrolet", "bolt-ev"): ["bolt-ev", "bolt"],
    ("chevrolet", "silverado-1500"): ["silverado-1500", "silverado"],
    ("cadillac", "escalade-esv"): ["escalade-esv", "escalade"],
    ("ford", "f-150-lightning"): ["f-150-lightning", "f-150"],
    ("ford", "mustang-mach-e"): ["mustang-mach-e", "mach-e"],
    ("ford", "kuga"): ["kuga", "escape"],
    ("chrysler", "pacifica-hybrid"): ["pacifica-hybrid", "pacifica"],
    ("ram", "hd"): ["2500", "3500", "1500"],
    ("nissan", "x-trail"): ["x-trail", "rogue"],
    ("volkswagen", "california"): ["california", "transporter", "multivan"],
}


def find_best_url(entry: dict, index: dict[str, dict[str, dict[int, str]]]) -> tuple[str, str] | None:
    mk = norm(entry["make"])
    if mk not in index:
        return None
    models_map = index[mk]
    clean = entry.get("clean_model") or entry["model"]
    base_slug = norm(clean)
    stripped = norm(re.sub(r"\b(non-scc|non-acc|pe|lfa2|hda|bosch|nidec|lt|ic|1st gen|2nd gen|3rd gen)\b", " ", clean, flags=re.I))
    no_pt = norm(re.sub(r"\b(plug-in hybrid|hybrid|electric|ev|phev|hev|non-scc|non-acc|pe|lt|ic)\b", " ", clean, flags=re.I))

    candidates: list[str] = []
    for c in [base_slug, stripped, no_pt]:
        if c and c not in candidates:
            candidates.append(c)
        for alias in MODEL_ALIASES.get((mk, c), []):
            if alias not in candidates:
                candidates.append(alias)
    first_tok = stripped.split("-")[0] if stripped else ""
    if first_tok and len(first_tok) >= 2 and first_tok not in candidates:
        candidates.append(first_tok)

    matched_model = None
    for c in candidates:
        if c in models_map:
            matched_model = c
            break
    if not matched_model:
        for c in candidates:
            if len(c) >= 3:
                for m_slug in sorted(models_map.keys(), key=len):
                    if c == m_slug or m_slug.startswith(c + "-") or c.startswith(m_slug + "-"):
                        matched_model = m_slug
                        break
            if matched_model:
                break
    if not matched_model:
        return None

    yrs_map = models_map[matched_model]
    avail_years = sorted(yrs_map.keys())
    target_year = entry.get("latest_year") or avail_years[-1]
    best_year = min(avail_years, key=lambda y: (abs(y - target_year), -y))
    return f"{mk}/{matched_model}/{best_year}", yrs_map[best_year]


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    missing_entries = [
        p for p in manifest["platforms"]
        if not ((ROOT / p["slug"] / "hero.png").exists() and (ROOT / p["slug"] / "hero.png").stat().st_size > 2000)
    ]
    print(f"Missing platforms to fill: {len(missing_entries)}", flush=True)

    index = load_image_sitemap_index()
    total_models = sum(len(v) for v in index.values())
    print(f"Loaded image-sitemaps: {len(index)} makes, {total_models} models with verified front-3-4 previews\n", flush=True)

    downloaded = []
    still_missing = []

    for i, entry in enumerate(missing_entries, 1):
        res = find_best_url(entry, index)
        if not res:
            still_missing.append({
                "slug": entry["slug"], "make": entry["make"],
                "model": entry["model"], "latest_year": entry["latest_year"],
                "reason": "no_image_sitemap_match",
            })
            print(f"[{i}/{len(missing_entries)}] [MISS] {entry['slug']:34s} (no match)", flush=True)
            continue

        label, url = res
        data = curl_download_polite(url)
        if data:
            try:
                img = Image.open(io.BytesIO(data)).convert("RGBA")
                dest = ROOT / entry["slug"] / "hero.png"
                dest.parent.mkdir(parents=True, exist_ok=True)
                img.save(dest, format="PNG", optimize=True)
                downloaded.append({"slug": entry["slug"], "make": entry["make"], "match": label, "url": url})
                print(f"[{i}/{len(missing_entries)}] [OK]   {entry['slug']:34s} -> {label}", flush=True)
            except Exception as e:
                still_missing.append({"slug": entry["slug"], "make": entry["make"], "model": entry["model"], "reason": str(e)})
                print(f"[{i}/{len(missing_entries)}] [ERR]  {entry['slug']:34s} ({e})", flush=True)
        else:
            still_missing.append({"slug": entry["slug"], "make": entry["make"], "model": entry["model"], "reason": f"download_failed:{label}"})
            print(f"[{i}/{len(missing_entries)}] [MISS] {entry['slug']:34s} -> {label} (download failed)", flush=True)

        # Polite pacing so we stay well below Vercel rate limits
        time.sleep(1.1)

    # Rebuild master coverage_report.json
    by_make = defaultdict(lambda: {"total": 0, "hero": 0, "full_360": 0, "missing": []})
    covered, missing_final = [], []
    for p in manifest["platforms"]:
        slug, make = p["slug"], p["make"]
        hero = ROOT / slug / "hero.png"
        frames_360 = sorted((ROOT / slug / "360").glob("*.png")) if (ROOT / slug / "360").exists() else []
        has_hero = hero.exists() and hero.stat().st_size > 2000
        has_360 = len(frames_360) >= 9
        by_make[make]["total"] += 1
        if has_hero:
            by_make[make]["hero"] += 1
            covered.append({"slug": slug, "make": make, "model": p["model"], "has_360": has_360})
        else:
            by_make[make]["missing"].append(slug)
            missing_final.append({"slug": slug, "make": make, "model": p["model"], "latest_year": p["latest_year"]})
        if has_360:
            by_make[make]["full_360"] += 1

    report = {
        "total_platforms": len(manifest["platforms"]),
        "covered_platforms": len(covered),
        "missing_platforms": len(missing_final),
        "by_make": {k: by_make[k] for k in sorted(by_make, key=lambda x: -by_make[x]["total"])},
        "covered": covered,
        "missing": missing_final,
    }
    (ROOT / "coverage_report.json").write_text(json.dumps(report, indent=2))
    (ROOT / "carimage_dev_scrape_report.json").write_text(json.dumps({
        "downloaded_count": len(downloaded),
        "still_missing_count": len(still_missing),
        "downloaded": downloaded,
        "still_missing": still_missing,
    }, indent=2))

    print(f"\n=== FINAL COVERAGE: {len(covered)}/{len(manifest['platforms'])} platforms ({len(missing_final)} missing) ===")
    for mk, s in report["by_make"].items():
        print(f"  {mk:16s}: {s['hero']:2d}/{s['total']:2d}")


if __name__ == "__main__":
    main()
