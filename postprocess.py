#!/usr/bin/env python3
"""Post-process studio car renders into crisp, defringed transparent PNGs with subtle floor shadow.

- Day renders (pure #FFFFFF studio backdrop): border flood-fill + smooth alpha matting + defringing.
- Night renders (dark studio backdrop): neural segmentation (`rembg` with `isnet-general-use`) so
  dark tires, tinted windows, and dark bumper trim stay 100% solid with zero holes, plus a subtle
  grounded studio contact shadow and dark-background edge defringing.
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_erosion, gaussian_filter

_REMBG_SESSION = None


def _get_rembg_session():
    global _REMBG_SESSION
    if _REMBG_SESSION is None:
        from rembg import new_session
        _REMBG_SESSION = new_session("isnet-general-use")
    return _REMBG_SESSION


def flood_fill_background(rgb: np.ndarray, bg_color: np.ndarray, tolerance: float) -> np.ndarray:
    """Flood-fill from all 4 image edges to find connected studio background pixels."""
    h, w, _ = rgb.shape
    dist = np.linalg.norm(rgb.astype(np.float32) - bg_color[None, None, :], axis=2)
    candidate = dist <= tolerance

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    for x in range(w):
        for y in (0, h - 1):
            if candidate[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if candidate[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and candidate[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    return visited


def _add_subtle_floor_shadow(rgba: np.ndarray) -> np.ndarray:
    """Composite a subtle elliptical contact shadow underneath the vehicle on transparent pixels."""
    h, w, _ = rgba.shape
    alpha_f = rgba[..., 3].astype(np.float32) / 255.0
    ys, xs = np.where(alpha_f > 0.25)
    if len(xs) == 0 or len(ys) == 0:
        return rgba

    x_min, x_max = float(xs.min()), float(xs.max())
    y_max = float(ys.max())
    cx = (x_min + x_max) * 0.5
    rx = max(10.0, (x_max - x_min) * 0.46)
    cy = min(h - 4.0, y_max - (y_max - float(ys.min())) * 0.03)
    ry = max(6.0, (y_max - float(ys.min())) * 0.055)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    shadow_a = np.clip(np.exp(-r2 * 1.9) * 0.42, 0.0, 0.42)
    shadow_a = np.where(r2 > 2.4, 0.0, shadow_a)

    # Composite car OVER shadow (Porter-Duff over).
    out_a = alpha_f + shadow_a * (1.0 - alpha_f)
    safe_a = np.maximum(out_a, 1e-5)
    car_rgb = rgba[..., :3].astype(np.float32)
    out_rgb = (car_rgb * alpha_f[..., None]) / safe_a[..., None]

    out = np.zeros_like(rgba)
    out[..., :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)
    return out


def _crop_and_resize(rgba: np.ndarray, max_w: int = 1200, pad: int = 16) -> Image.Image:
    h, w, _ = rgba.shape
    ys, xs = np.where(rgba[..., 3] > 8)
    if len(xs) == 0 or len(ys) == 0:
        return Image.fromarray(rgba, mode="RGBA")

    x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad)
    y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad)
    cropped = Image.fromarray(rgba[y0:y1, x0:x1], mode="RGBA")

    if cropped.width > max_w:
        new_h = max(1, int(round(cropped.height * (max_w / cropped.width))))
        cropped = cropped.resize((max_w, new_h), Image.Resampling.LANCZOS)
    return cropped


def extract_day_foreground(img: Image.Image) -> Image.Image:
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    h, w, _ = rgb.shape

    corners = np.concatenate([
        rgb[:16, :16].reshape(-1, 3),
        rgb[:16, -16:].reshape(-1, 3),
        rgb[-16:, :16].reshape(-1, 3),
        rgb[-16:, -16:].reshape(-1, 3),
    ], axis=0)
    bg_color = np.median(corners, axis=0)

    tolerance = 28.0
    bg_mask = flood_fill_background(rgb, bg_color, tolerance)
    fg_mask = ~bg_mask

    eroded = binary_erosion(fg_mask, iterations=1)
    boundary = fg_mask & ~eroded
    dist = np.linalg.norm(rgb - bg_color[None, None, :], axis=2)

    alpha = np.where(eroded, 1.0, 0.0).astype(np.float32)
    edge_ramp = np.clip((dist - tolerance * 0.65) / (tolerance * 1.15), 0.0, 1.0)
    alpha = np.where(boundary, edge_ramp, alpha)
    alpha = gaussian_filter(alpha, sigma=0.65)
    alpha = np.where(eroded, np.maximum(alpha, 0.98), alpha)
    alpha = np.where(bg_mask & ~binary_dilation(fg_mask, iterations=1), 0.0, alpha)

    semi = (alpha > 0.02) & (alpha < 0.98)
    defringed = rgb.copy()
    if np.any(semi):
        a = alpha[semi, None]
        defringed[semi] = np.clip((rgb[semi] - (1.0 - a) * bg_color[None, :]) / np.maximum(a, 0.15), 0.0, 255.0)

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(defringed, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return _crop_and_resize(rgba)


def extract_night_foreground(img: Image.Image) -> Image.Image:
    from rembg import remove

    rgb_img = img.convert("RGB")
    cutout = remove(rgb_img, session=_get_rembg_session(), post_process_mask=True)
    rgba = np.asarray(cutout.convert("RGBA"), dtype=np.uint8).copy()

    # Soften 1px outer alpha slightly and add a subtle grounded floor contact shadow.
    alpha = rgba[..., 3].astype(np.float32) / 255.0
    solid = alpha > 0.95
    alpha = gaussian_filter(alpha, sigma=0.45)
    alpha = np.where(solid, np.maximum(alpha, 0.98), alpha)
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)

    rgba = _add_subtle_floor_shadow(rgba)
    return _crop_and_resize(rgba)


def extract_foreground(img: Image.Image, mode: str) -> Image.Image:
    if mode == "day":
        return extract_day_foreground(img)
    return extract_night_foreground(img)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("day", "night"), required=True)
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(args.input)
    out = extract_foreground(img, args.mode)
    out.save(args.output, format="PNG", optimize=True)
    print(f"Saved {args.output} ({out.width}x{out.height})")


if __name__ == "__main__":
    main()
