# CardputerZero AI Cam

Point the M5Stack CardputerZero's camera at something, press ENTER, and it tells you what it sees. Everything runs on the device with [Cactus Compute's Mirage](https://pypi.org/project/cactus-compute/) vision model (51M parameters, Apache 2.0). No internet is needed once the model has downloaded.

- Live camera view on the 320x170 LCD
- **ENTER / SPACE**: hold still for half a second, then Mirage labels what's in view with boxes and a score
- **Z**: 1x / 2x zoom (Mirage analyses exactly what the screen shows)
- **ESC / Q**: quit
- Guesses under 30% are hidden; if nothing passes it says "not sure (maybe …)"
- Text in view is read out (OCR) in the bottom bar

It takes about 5 to 30 seconds per picture on the CardputerZero (5 s with the desktop stopped, slower when memory is tight). It labels things generically ("black object", "red object") rather than by brand or exact name.

## Requirements

- CardputerZero (Raspberry Pi CM0, 512 MB) running **64-bit** Raspberry Pi OS / Debian. The cactus-compute wheels are 64-bit only.
- The IMX219 camera, with `python3-picamera2`, `python3-numpy`, `python3-pil` and `python3-evdev` from apt
- The APPLaunch launcher, for the menu entry

## Install

Run the benchmark once. It creates the `~/vision-ai` venv, installs cactus-compute, downloads the model, takes a photo and reports the speed and peak RAM:

```bash
bash mirage-bench.sh
```

Then install the app into the launcher:

```bash
sudo mkdir -p /usr/share/APPLaunch/apps/aicam
sudo install -m 755 aicam/aicam.py /usr/share/APPLaunch/apps/aicam/aicam.py
sudo install -m 644 aicam/aicam.desktop /usr/share/APPLaunch/applications/aicam.desktop
systemctl --user restart APPLaunch
```

"AI Cam" now appears in the launcher menu.

The app runs with the venv's Python and adds the system `dist-packages` for picamera2, numpy and evdev. Doing it the other way round (system Python plus the venv) breaks pydantic. If your user isn't `pi`, fix the paths in the first line of `aicam.py` and in `aicam.desktop`.

## Notes

- The camera on the test unit is mounted upside down, so the app rotates the image 180° (`Transform(hflip=True, vflip=True)`). If your picture comes out upside down, remove that transform.
- The app requests the full-view 1640x1232 sensor mode, scaled to 820x616. The 640x480 mode is a crop.
- Self-check without the camera: `~/vision-ai/bin/python aicam/aicam.py --test`
- Benchmark on the test unit: about 5 s per picture with the desktop (lightdm) stopped, about 120 MB peak RAM, no thermal throttling.

## Files

| File | What it is |
|---|---|
| `aicam/aicam.py` | The app |
| `aicam/aicam.desktop` | Launcher menu entry |
| `mirage-bench.sh` | Installs Mirage and benchmarks it on a photo |
