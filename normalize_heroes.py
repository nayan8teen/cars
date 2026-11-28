#!/usr/bin/env python3
"""Normalize all <platform_slug>/hero.png images to uniform tight framing so every car fills the hero stage equally.

Trims excess transparent padding around the vehicle body (using alpha > 24 for left/right/top
so faint wide floor-shadow wisps don't shrink the car, while keeping alpha > 6 on the bottom
so the soft tire contact shadow stays intact), then pads uniformly and scales to a consistent
1200px width.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path("/Volumes/Data/sunnypilot/car-hero-images")


def normalize_one(path: Path, target_w: int = 1200) -> tuple[tuple[int, int], tuple[int, int]]:
    img = Image.open(path).convert("RGBA")
    orig_size = img.size
    arr = np.asarray(img)
    alpha = arr[..., 3]
    h, w = alpha.shape

    # Use alpha > 180 for solid car body bounds (left, right, top) so wide semi-transparent
    # floor shadows (e.g. Kia EV6/Sportage/Niro) don't shrink the car.
    body_ys, body_xs = np.where(alpha > 180)
    if len(body_xs) == 0 or len(body_ys) == 0:
        body_ys, body_xs = np.where(alpha > 24)
    if len(body_xs) == 0 or len(body_ys) == 0:
        return orig_size, orig_size

    # Use alpha > 8 for bottom bound so subtle grounded tire shadow stays intact.
    shadow_ys, _ = np.where(alpha > 8)
    x0 = int(body_xs.min())
    x1 = int(body_xs.max()) + 1
    y0 = int(body_ys.min())
    y1 = min(h, max(int(body_ys.max()) + 1, int(shadow_ys.max()) + 1) if len(shadow_ys) else int(body_ys.max()) + 1)

    # Cap bottom shadow extension to at most 8% of body height so huge floor shadows don't dwarf the car.
    body_h = max(1, int(body_ys.max()) - y0)
    y1 = min(y1, int(body_ys.max()) + 1 + int(body_h * 0.08))

    # Add small uniform breathing margin (1.5% horizontal, 2% vertical).
    pad_x = max(4, int((x1 - x0) * 0.015))
    pad_y = max(4, int((y1 - y0) * 0.02))
    cx0 = max(0, x0 - pad_x)
    cx1 = min(w, x1 + pad_x)
    cy0 = max(0, y0 - pad_y)
    cy1 = min(h, y1 + pad_y)

    cropped = img.crop((cx0, cy0, cx1, cy1))
    # Resize to consistent width (upscale 600px carimage.dev previews cleanly with LANCZOS or keep <= 1200px).
    new_w = min(target_w, max(cropped.width, 960))
    if cropped.width != new_w:
        new_h = max(1, int(round(cropped.height * (new_w / cropped.width))))
        cropped = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    cropped.save(path, format="PNG", optimize=True)
    return orig_size, cropped.size


def main() -> None:
    heroes = sorted(ROOT.glob("*/hero.png"))
    print(f"Normalizing {len(heroes)} hero.png files...")
    for i, p in enumerate(heroes, 1):
        old, new = normalize_one(p)
        if i <= 10 or i % 50 == 0 or i == len(heroes):
            print(f"  [{i}/{len(heroes)}] {p.parent.name:34s}: {old[0]}x{old[1]} -> {new[0]}x{new[1]}")
    print("Done!")


if __name__ == "__main__":
    main()
