#!/usr/bin/env python3
"""
ID / Passport Photo Formatter — FastAPI backend
Endpoints:
  GET  /          — serve UI
  POST /detect    — auto-detect face landmarks (MediaPipe)
  GET  /browse    — open native folder picker (macOS)
  POST /crop      — crop & optionally save to disk
"""

import sys, os

# ── Auto-restart with Homebrew Python if mediapipe is missing ─────────────────
_HOMEBREW_PY = '/opt/homebrew/bin/python3.11'
try:
    import mediapipe as _mp_test  # noqa: F401
except ImportError:
    if sys.executable != _HOMEBREW_PY and os.path.exists(_HOMEBREW_PY):
        print(f"Restarting with {_HOMEBREW_PY} (mediapipe not found in current Python)…")
        os.execv(_HOMEBREW_PY, [_HOMEBREW_PY] + sys.argv)
    # else: already on homebrew Python but mediapipe still missing — will fail gracefully below

import io, threading, webbrowser, subprocess
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from PIL import Image
import uvicorn

# ── MediaPipe (optional) ──────────────────────────────────────────────────────
MP_MODEL = '/tmp/face_landmarker.task'
try:
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks import python as _mpp
    from mediapipe.tasks.python import vision as _mpv
    _MEDIAPIPE = True
except ImportError:
    _MEDIAPIPE = False

OUT_MIN_W, OUT_MIN_H = 400, 600
MAX_BYTES = 2 * 1024 * 1024

app = FastAPI()


# ── Serve UI ──────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def index():
    with open("passport_photo.html", encoding="utf-8") as f:
        return f.read()


# ── Face detection ────────────────────────────────────────────────────────────
@app.post("/detect")
async def detect(file: UploadFile = File(...)):
    if not _MEDIAPIPE:
        return JSONResponse({"error": "mediapipe not installed"}, 503)

    # Download model if needed
    if not os.path.exists(MP_MODEL):
        import urllib.request
        urllib.request.urlretrieve(
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
            "face_landmarker/float16/latest/face_landmarker.task", MP_MODEL)

    data = await file.read()
    try:
        pil = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:
        return JSONResponse({"error": f"Cannot open image: {e}"}, 400)

    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(pil))
    opts = _mpv.FaceLandmarkerOptions(
        base_options=_mpp.BaseOptions(model_asset_path=MP_MODEL),
        num_faces=1, output_face_blendshapes=False,
        output_facial_transformation_matrixes=False)
    with _mpv.FaceLandmarker.create_from_options(opts) as det:
        res = det.detect(mp_img)

    if not res.face_landmarks:
        return JSONResponse({"error": "No face detected in this photo."}, 400)

    lm = res.face_landmarks[0]
    chin_y = lm[152].y                        # chin tip (accurate)
    eye_y  = (lm[468].y + lm[473].y) / 2    # iris centres (accurate)

    # MediaPipe face mesh only covers the face — its topmost landmark sits on the
    # forehead, NOT the top of the hair.  Use a facial-proportion estimate instead:
    # in a typical head the distance from eye level to the top of the hair is
    # roughly 0.85 × the eye-to-chin distance.
    eye_to_chin = chin_y - eye_y
    hair_y = max(0.0, eye_y - 0.85 * eye_to_chin)

    # Face centre X = midpoint between the two iris centres
    face_center_x = (lm[468].x + lm[473].x) / 2

    return {"hair_y": hair_y, "eye_y": eye_y, "chin_y": chin_y,
            "face_center_x": face_center_x}


# ── Native folder picker (macOS) ──────────────────────────────────────────────
@app.get("/browse")
def browse():
    try:
        res = subprocess.run(
            ["osascript", "-e",
             'tell app "Finder" to POSIX path of (choose folder)'],
            capture_output=True, text=True, timeout=120)
        if res.returncode != 0 or not res.stdout.strip():
            return JSONResponse({"error": "No folder selected."}, 400)
        return {"path": res.stdout.strip()}
    except Exception as e:
        return JSONResponse({"error": str(e)}, 500)


# ── Crop & save ───────────────────────────────────────────────────────────────
@app.post("/crop")
async def crop(
    file:      UploadFile = File(...),
    src_x:     float = Form(...),
    src_y:     float = Form(...),
    src_w:     float = Form(...),
    src_h:     float = Form(...),
    fmt:       str   = Form("jpeg"),
    save_dir:  str   = Form(""),          # if set → save to disk
    save_name: str   = Form("passport_photo"),
    min_w:     int   = Form(OUT_MIN_W),
    min_h:     int   = Form(OUT_MIN_H),
    max_mb:    float = Form(2.0),
):
    max_bytes = int(max_mb * 1024 * 1024)
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png"):
        return JSONResponse({"error": "Only JPEG and PNG files are supported."}, 400)

    data = await file.read()
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:
        return JSONResponse({"error": f"Cannot open image: {e}"}, 400)

    # Build canvas (white background) matching source rect
    cw, ch = max(1, round(src_w)), max(1, round(src_h))
    canvas = Image.new("RGB", (cw, ch), (255, 255, 255))
    ox0 = max(0, round(src_x));  oy0 = max(0, round(src_y))
    ox1 = min(img.width, round(src_x + src_w))
    oy1 = min(img.height, round(src_y + src_h))
    if ox0 < ox1 and oy0 < oy1:
        canvas.paste(img.crop((ox0, oy0, ox1, oy1)),
                     (max(0, round(-src_x)), max(0, round(-src_y))))

    # Upscale to meet minimum dimensions
    if canvas.width < min_w or canvas.height < min_h:
        up = max(min_w / canvas.width, min_h / canvas.height)
        canvas = canvas.resize(
            (round(canvas.width * up), round(canvas.height * up)), Image.LANCZOS)

    is_png = fmt.lower() == "png"
    buf = io.BytesIO()
    if is_png:
        canvas.save(buf, "PNG", optimize=True)
        if buf.tell() > max_bytes:
            return JSONResponse(
                {"error": f"PNG is {buf.tell()//1024} KB — exceeds {max_mb:.0f} MB limit. Try JPEG."}, 400)
        out_ext = "png"
    else:
        for q in (95, 85, 75, 65, 55):
            buf = io.BytesIO()
            canvas.save(buf, "JPEG", quality=q)
            if buf.tell() <= max_bytes:
                break
        if buf.tell() > max_bytes:
            return JSONResponse(
                {"error": f"Cannot compress below {max_mb:.0f} MB. Try a smaller crop."}, 400)
        out_ext = "jpg"

    size_kb = buf.tell() / 1024
    dims    = f"{canvas.width}x{canvas.height}"
    fname   = f"{save_name}.{out_ext}"

    # ── Server-side save ──
    if save_dir:
        save_path = os.path.join(save_dir, fname)
        buf.seek(0)
        with open(save_path, "wb") as f:
            f.write(buf.read())
        return JSONResponse({
            "saved":      save_path,
            "dimensions": dims,
            "size_kb":    f"{size_kb:.0f}",
        })

    # ── Browser download ──
    buf.seek(0)
    media = "image/png" if is_png else "image/jpeg"
    return StreamingResponse(buf, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{fname}"',
        "X-Dimensions": dims,
        "X-Size-KB":    f"{size_kb:.0f}",
    })


def _open_browser():
    import time; time.sleep(0.9)
    webbrowser.open("http://localhost:8765")

if __name__ == "__main__":
    threading.Thread(target=_open_browser, daemon=True).start()
    print("Starting — browser will open at http://localhost:8765")
    print("Press Ctrl+C to quit.\n")
    uvicorn.run(app, host="localhost", port=8765, log_level="warning")
