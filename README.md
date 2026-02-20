# Passport / ID Photo Formatter

A local web tool for cropping and validating passport or ID photos against official size and composition requirements. Runs entirely on your machine — no photo is ever uploaded to the internet.

![Tool example](tool_example.png)

---

## What it does

Given a portrait photo, the tool lets you:

- Place reference lines on the face (hair top, eye level, chin, face center)
- Automatically reframe the photo so it meets the composition rules
- Validate that head height and eye level fall within the required percentage ranges
- Export the result as a correctly sized JPEG or PNG, either downloaded to the browser or saved directly to a folder on disk

---

## Requirements

### Photo output requirements (defaults, all editable in the UI)

| Rule | Default |
|---|---|
| Head height (hair → chin) | 50 – 60 % of photo height |
| Eye level from bottom | 50 – 60 % of photo height |
| Minimum dimensions | 400 × 600 px |
| Maximum file size | 2 MB |
| Accepted input formats | JPEG, PNG |

### Software requirements

- **Python 3.11** (Homebrew recommended on macOS: `/opt/homebrew/bin/python3.11`)
- **pip packages:** `fastapi`, `uvicorn`, `pillow`, `mediapipe`, `numpy`

Install dependencies:

```bash
pip3 install fastapi uvicorn pillow mediapipe numpy
```

---

## How to run

```bash
python3 passport_photo.py
```

The script opens a browser tab at `http://localhost:8765` automatically.
Press `Ctrl+C` in the terminal to quit.

> **Note (macOS):** If `mediapipe` is not found in the current Python, the script automatically restarts itself using the Homebrew Python at `/opt/homebrew/bin/python3.11`.

---

## How to use

### 1 — Open a photo

Click **Open Photo** in the toolbar or drag and drop a JPEG/PNG onto the canvas.
The image is fitted to the 2:3 canvas frame and four reference lines appear at default positions.

### 2 — Place the reference lines

Drag each line to the correct position on the face:

| Line | Direction | Where to place it |
|---|---|---|
| **Hair** (amber/green) | horizontal | Very top of the hair, including any flyaways |
| **Eyes** (green/red) | horizontal | Centre of the eyes / iris level |
| **Chin** (green/red) | horizontal | Bottom of the chin |
| **Center** (blue) | vertical | Middle of the face horizontally |

**Tips:**
- Scroll or use the **+ / −** buttons to zoom in for precise placement
- Drag the image itself (not a line) to pan
- Type a zoom percentage directly in the toolbar input
- Click **↺** to reset zoom and pan

### 3 — Click "📐 Position Image"

The tool solves the zoom and pan mathematically so that:
- Head height (hair → chin) hits the midpoint of the required range
- Eye level (from the bottom) hits the midpoint of the required range
- The face center X line is centred in the frame

The frame border and lines turn **green** when all rules are met.

### 4 — (Optional) Use Auto-detect

Click **✨ Auto-detect** to have MediaPipe AI estimate the face landmark positions automatically. This sets all four lines and positions the image in one click.

> **Important:** The hair line is estimated using a facial proportion formula — it may not land exactly at the top of the hair, especially for children or unusual hairstyles. Always check it visually and drag it to the correct position, then click **📐 Position Image** again to refit.

After auto-detect, the hair line appears **amber** ("estimated") until you manually drag it to confirm. Saving is blocked until the hair line is confirmed.

### 5 — Save

- **Folder:** Click **Browse…** to choose a destination folder (macOS native picker). Leave empty to download via the browser instead.
- **Filename:** Edit the filename (no extension needed).
- **Format:** Choose JPEG (smaller, recommended) or PNG.
- Click **Save Photo**.

The tool reports the final dimensions and file size on success.

---

## Validation explained

The sidebar shows live values as you move lines or zoom:

| Indicator | Meaning |
|---|---|
| Green value + green border | Rule is met |
| Amber value + amber border | Head height is in range but hair line not yet confirmed |
| Red value | Rule is not met — adjust lines or zoom |
| **✓ All requirements met** (green badge) | Ready to save |
| **⚠ Hair line not confirmed** (amber badge) | Drag hair line to confirm before saving |

---

## Architecture

| File | Role |
|---|---|
| `passport_photo.py` | FastAPI backend — serves the UI and handles detect/crop/browse API calls |
| `passport_photo.html` | Full frontend — HTML5 Canvas, drag interactions, zoom/pan, validation logic |

### Backend endpoints

| Endpoint | Description |
|---|---|
| `GET /` | Serves the HTML frontend |
| `POST /detect` | Runs MediaPipe FaceLandmarker on the uploaded image; returns normalised coordinates for hair, eyes, chin, and face center |
| `GET /browse` | Opens the macOS native folder picker (via `osascript`) and returns the chosen path |
| `POST /crop` | Receives the source crop rectangle, composites on a white background, upscales to minimum dimensions, compresses to fit the size limit, and returns the file |

### How "Position Image" works

Given the four line positions (in original image pixel coordinates), the tool solves for the zoom level and pan offsets that simultaneously satisfy both composition rules:

```
zoom  = (targetHeadFraction × frameHeight) / (chinY − hairY) / baseScale
panY  = frameHeight × (1 − targetEyeFraction) − eyeY × baseScale × zoom
panX  = frameWidth  / 2                        − faceCX × baseScale × zoom
```

The crop rectangle sent to the server is derived from the resulting pan and zoom:

```
src_x = −panX / totalScale
src_y = −panY / totalScale
src_w = frameWidth  / totalScale
src_h = frameHeight / totalScale
```

---

## Notes

- All processing is local. No image data leaves your machine.
- The MediaPipe face model (`face_landmarker.task`) is downloaded once to `/tmp` on first use (~30 MB).
- If a crop extends beyond the original image boundary, the out-of-bounds area is filled with white.
- JPEG quality is reduced automatically (in steps: 95 → 85 → 75 → 65 → 55) until the file fits within the size limit.
