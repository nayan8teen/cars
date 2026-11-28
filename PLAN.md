# Car Hero Image Generation Plan (Handoff Guide)

This directory (`/Volumes/Data/sunnypilot/car-hero-images`) is intended to be published as a standalone GitHub repository serving transparent day & night studio car hero renders for `sunnylink-mobile`.

## 1. Source of Truth & Manifest

- **Upstream car list**: `/Users/nayan/PycharmProjects/sunnypilot/openpilot/sunnypilot/selfdrive/car/car_list.json` (409 entries).
- **Pre-generated manifest**: [`manifest.json`](./manifest.json) — already deduplicated into **256 unique platforms**, each resolved to:
  - `platform`: exact openpilot platform constant (e.g. `KIA_CARNIVAL_4TH_GEN`)
  - `slug`: normalized lowercase directory name matching `carPlatformSlug()` in `sunnylink-mobile` (`raw.trim().lowercase().replace(Regex("[^a-z0-9]+"), "_").trim('_')`, e.g. `kia_carnival_4th_gen`)
  - `make`, `model`, `clean_model` (bracketed text stripped), `brand`
  - `years` and `latest_year` (e.g. `2026` for `KIA_CARNIVAL_4TH_GEN`)

Always use **`latest_year`** as the visual model-year reference when generating each platform's car.

## 2. Target Repository Layout & App Integration

The mobile app (`sunnylink-mobile`, `CarImageRepository.kt` + `AppConfig.CAR_IMAGE_BASE_URL`) is already wired to fetch both images as a bundle for the active vehicle's `slug`:

```text
/Volumes/Data/sunnypilot/car-hero-images/
├── manifest.json
├── README.md
├── PLAN.md
├── postprocess.py
├── generate_cars.py
└── <platform_slug>/
    ├── day.png      # Light theme render (daylight studio lighting, LED DRLs ON)
    └── night.png    # Dark / OLED theme render (nighttime studio lighting, headlights + DRLs ON)
```

- **App URLs**:
  - Light theme: `<CAR_IMAGE_BASE_URL>/<platform_slug>/day.png`
  - Dark / OLED theme: `<CAR_IMAGE_BASE_URL>/<platform_slug>/night.png`
- Once this directory is pushed to GitHub, update `AppConfig.CAR_IMAGE_BASE_URL` in `composeApp/src/commonMain/kotlin/ai/sunnypilot/sunnylink/core/AppConfig.kt` from the placeholder (`https://raw.githubusercontent.com/<ORG>/car-hero-images/main`) to the real raw GitHub URL.

## 3. Visual & Quality Requirements

Every platform must meet these strict visual standards:

1. **Consistent camera angle & direction**:
   - Exact **front-left three-quarter view** matching `composeApp/src/commonMain/composeResources/drawable/car_draped_default.png`.
   - Front grille and headlights point toward the **LEFT** side of the frame; driver's side faces the camera at ~35°; rear is on the **RIGHT**.
   - Low automotive studio camera (~10° elevation), full vehicle centered with generous margin (no cropping).
2. **Photorealism & accuracy**:
   - Extremely realistic, razor-sharp OEM studio photography quality for the exact `latest_year` facelift/trim of each platform.
   - Neutral metallic silver / titanium paint works cleanly across both light and dark UI themes.
   - No blurred or jagged edges, no text, no watermarks, no floor lines, no props.
3. **Two-stage Day → Night consistency (IMPORTANT)**:
   - **Do NOT generate day and night independently.** Independent generation causes mismatched model years/facelifts, wheels, or camera angles (observed during prototyping on `kia_carnival_4th_gen`).
   - **Step 1 (Day)**: Generate the daylight studio shot on a pure solid `#FFFFFF` seamless background with **LED DRLs ON** and a subtle contact shadow beneath the tires.
   - **Step 2 (Night)**: Use an **image-to-image edit** of the exact Step 1 daylight image to add dark-studio nighttime lighting, moody overhead rim highlights, darkened glass, and **brightly illuminated LED headlights + DRLs + side markers** — keeping pixel-for-pixel vehicle geometry, wheels, trim, and framing identical.
4. **Transparent PNG + subtle grounded shadow**:
   - Both `day.png` and `night.png` must be transparent RGBA PNGs (`max_width = 1200px`, tight balanced padding, clean anti-aliased defringed edges, and a soft subtle studio floor contact shadow directly under the tires).
   - **Day cutout**: Border flood-fill on `#FFFFFF` with smooth alpha feathering and color decontamination (`extract_day_foreground` in `postprocess.py`) produces crisp, artifact-free cutouts (verified on `kia_carnival_4th_gen/day.png`).
   - **Night cutout**: Do **not** use simple dark-color flood-fill (it clips dark tinted windows and lower bumper trim). Use neural segmentation (`rembg` with `isnet-general-use`, already wired in `extract_night_foreground` in `postprocess.py`) or reuse/intersect the aligned Day silhouette mask so dark trim and glass stay 100% solid.

## 4. Existing Scripts & How to Run

- **[`postprocess.py`](./postprocess.py)**: Standalone transparent-PNG extractor & normalizer (supports `--mode day` and `--mode night` with `rembg`).
- **[`generate_cars.py`](./generate_cars.py)**: Resumable batch generator that skips any `<slug>` that already has both `day.png` and `night.png`.
  - Currently wired to `google-genai` (`gemini-nano-banana-2.1`).
  - To swap in a **local image generation + image-to-image editing model** (e.g. FLUX Kontext / Qwen-Image-Edit / local ComfyUI / diffusers endpoint), replace only the two `client.models.generate_content(...)` calls inside `process_platform()` while keeping `day_prompt()`, `night_prompt()`, `extract_foreground()`, and the resumable manifest loop intact.

### Recommended Rollout
1. Run on **2 test platforms first** (`--only kia_carnival_4th_gen hyundai_ioniq_5 --force`) and visually inspect both `day.png` and `night.png` (check facelift accuracy, pixel alignment between day & night, edge sharpness, and transparency on both light and dark backgrounds).
2. Once quality is confirmed, run the full 256-platform batch (resumable; failures are logged to `failed.json` for targeted retries).
3. Publish `/Volumes/Data/sunnypilot/car-hero-images` to GitHub and plug the raw base URL into `AppConfig.CAR_IMAGE_BASE_URL`.
