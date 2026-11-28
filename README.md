# car-hero-images

Platform-keyed transparent studio car renders (day + night) for `sunnylink-mobile`.

## Directory Structure

```text
<platform_slug>/
  day.png     # Light theme render (bright studio lighting, LED DRLs ON)
  night.png   # Dark / OLED theme render (dark studio lighting, LED headlights + DRLs ON)
manifest.json # All 256 platforms extracted from sunnypilot car_list.json (latest supported year)
```

## App URL Format

`CarImageRepository` fetches both variants as a bundle for the selected/detected vehicle's normalized platform slug (`<platform>.lowercase().replace(Regex("[^a-z0-9]+"), "_").trim('_')`):

- Light theme: `<CAR_IMAGE_BASE_URL>/<platform_slug>/day.png`
- Dark / OLED theme: `<CAR_IMAGE_BASE_URL>/<platform_slug>/night.png`

Example for `KIA_CARNIVAL_4TH_GEN`:
- `<CAR_IMAGE_BASE_URL>/kia_carnival_4th_gen/day.png`
- `<CAR_IMAGE_BASE_URL>/kia_carnival_4th_gen/night.png`
