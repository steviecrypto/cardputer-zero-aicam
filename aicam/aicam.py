#!/home/pi/vision-ai/bin/python
"""AI Cam: live camera on the CardputerZero LCD; ENTER/SPACE asks Mirage what it sees, offline.
Z toggles 2x zoom. Run from the APPLaunch menu. Self-check: aicam.py --test [out.png]"""
import os, sys, threading, time
sys.path.append("/usr/lib/python3/dist-packages")  # picamera2/numpy/evdev live in system Python; cactus in the venv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 320, 170
CAM_W, CAM_H = 820, 616            # ISP-scaled from the full-view 1640x1232 sensor mode (640x480 mode is a crop)
ZOOMS = (1, 2)                     # Mirage works at ~512 px, so 2x makes a distant object twice as many pixels
STEADY_S = 0.5                     # wait after the key press so the shake from pressing it has died down
MIN_SCORE = 0.30                   # hide guesses below this
ASK = {"sections": ["objects", "text"], "fields": ["bbox", "score"]}  # ~35% faster than the full record
COLS = [(0, 255, 255), (255, 255, 0), (255, 0, 255), (0, 255, 0), (255, 140, 0), (120, 160, 255)]
KEY_ESC, KEY_Q, KEY_ENTER, KEY_SPACE, KEY_Z = 1, 16, 28, 57, 44
try:
    F1 = ImageFont.load_default(11)
except TypeError:
    F1 = ImageFont.load_default()


def view(frame, zoom):
    """Centre crop of the frame at the LCD's 320:170 shape, zoomed. Mirage gets exactly what the screen shows."""
    h, w = frame.shape[:2]
    cw = int(w / zoom); ch = int(cw * H / W)
    x, y = (w - cw) // 2, (h - ch) // 2
    return np.ascontiguousarray(frame[y:y + ch, x:x + cw])


def to_lcd(crop):
    return Image.fromarray(crop).resize((W, H), Image.BILINEAR)


def box_on_lcd(bbox):
    """Mirage bbox (0..1000 of the image it was given) -> LCD pixels."""
    x0, y0, x1, y1 = bbox
    return (x0 * W / 1000, y0 * H / 1000, x1 * W / 1000, y1 * H / 1000)


def bar(d, text, col=(255, 255, 255)):
    d.rectangle((0, H - 15, W, H), fill=(0, 0, 0))
    d.text((3, H - 14), text, fill=col, font=F1)


def draw_result(img, result, secs):
    d = ImageDraw.Draw(img)
    found = sorted(result.get("objects", []), key=lambda o: -o.get("score", 0))
    objs = [o for o in found if o.get("score", 0) >= MIN_SCORE]
    for i, o in enumerate(objs):
        c = COLS[i % len(COLS)]
        x0, y0, x1, y1 = box_on_lcd(o["bbox"])
        d.rectangle((x0, y0, x1, y1), outline=c, width=2)
        label = f"{o['name']} {round(o['score'] * 100)}%"
        tw = d.textlength(label, font=F1)
        ly = y0 if y0 < 14 else y0 - 13
        d.rectangle((x0, ly, x0 + tw + 4, ly + 13), fill=c)
        d.text((x0 + 2, ly), label, fill=(0, 0, 0), font=F1)
    words = [t.get("text", "") for t in result.get("text", []) if t.get("text")]
    if objs:
        names = ", ".join(dict.fromkeys(o["name"] for o in objs))
    elif found:
        names = f"not sure (maybe {found[0]['name']} {round(found[0].get('score', 0) * 100)}%)"
    else:
        names = "nothing recognised"
    bar(d, (f'"{" ".join(words)}"  ' if words else "") + f"{names}  ({secs:.0f}s)", (255, 255, 0))


def rgb565(img):
    a = np.asarray(img, dtype=np.uint16)
    return (((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)).astype("<u2").tobytes()


class Brain(threading.Thread):
    """Loads Mirage once, then describes one frame at a time off the UI thread."""
    def __init__(self):
        super().__init__(daemon=True)
        self.ready, self.error, self.job, self.result, self.secs = False, None, None, None, 0.0
        self.wake = threading.Event()

    def run(self):
        try:
            import cactus
            self.mirage = cactus.Mirage()
            self.ready = True
        except Exception as e:  # shown on screen instead of a silent crash
            self.error = f"Mirage failed: {e}"
            return
        while True:
            self.wake.wait(); self.wake.clear()
            t = time.monotonic()
            try:
                self.result = self.mirage.describe(self.job, **ASK)
            except Exception as e:
                self.result = {"error": str(e)}
            self.secs, self.job = time.monotonic() - t, None

    def ask(self, frame):
        self.result, self.job = None, frame
        self.wake.set()


def main():
    import evdev
    from picamera2 import Picamera2
    from libcamera import Transform
    keys = [d for d in map(evdev.InputDevice, evdev.list_devices()) if d.name == "tca8418c"]
    fb = open(os.environ.get("APPLAUNCH_LINUX_FBDEV_DEVICE", "/dev/fb0"), "r+b", buffering=0)
    show = lambda im: (fb.seek(0), fb.write(rgb565(im)))
    img = Image.new("RGB", (W, H))
    try:
        cam = Picamera2()
        # picamera2's "BGR888" is R,G,B byte order in the array, which is what Mirage wants.
        # raw 1640x1232 picks the binned full-view sensor mode; the camera is mounted upside down, so rotate 180.
        cam.configure(cam.create_video_configuration(main={"size": (CAM_W, CAM_H), "format": "BGR888"},
                                                     raw={"size": (1640, 1232)},
                                                     transform=Transform(hflip=True, vflip=True), buffer_count=2))
        cam.start()
    except Exception as e:
        d = ImageDraw.Draw(img); d.text((6, 60), f"Camera busy or missing:\n{e}"[:120], fill=(255, 80, 80), font=F1)
        show(img); time.sleep(4); return
    brain = Brain(); brain.start()
    mode, frozen, t0, zoom, shoot_at = "live", None, 0.0, ZOOMS[0], None
    try:
        while True:
            pressed = []
            for k in keys:
                try:
                    pressed += [e.code for e in k.read() if e.type == 1 and e.value == 1]
                except BlockingIOError:
                    pass
            if KEY_ESC in pressed or KEY_Q in pressed:
                break
            if mode == "live":
                if KEY_Z in pressed:
                    zoom = ZOOMS[(ZOOMS.index(zoom) + 1) % len(ZOOMS)]
                if (KEY_ENTER in pressed or KEY_SPACE in pressed) and brain.ready and shoot_at is None:
                    shoot_at = time.monotonic() + STEADY_S
                crop = view(cam.capture_array(), zoom)
                img = to_lcd(crop); d = ImageDraw.Draw(img)
                if brain.error:
                    bar(d, brain.error[:52], (255, 80, 80))
                elif not brain.ready:
                    bar(d, f"Loading Mirage...  Z zoom {zoom}x  ESC quit", (255, 165, 0))
                elif shoot_at is not None:
                    bar(d, "Hold still...", (255, 165, 0))
                    if time.monotonic() >= shoot_at:  # this frame was taken after the wait: use it
                        frozen, mode, t0, shoot_at = img.copy(), "thinking", time.monotonic(), None
                        brain.ask(crop)
                else:
                    bar(d, f"ENTER: what is this?  Z: zoom {zoom}x  ESC: quit")
                show(img)
            elif mode == "thinking":
                img = frozen.copy(); d = ImageDraw.Draw(img)
                bar(d, f"Looking{'.' * (int(time.monotonic() * 2) % 4):<3}  {time.monotonic() - t0:.0f}s", (255, 165, 0))
                show(img)
                if brain.result is not None:
                    img = frozen.copy()
                    if "error" in brain.result:
                        bar(ImageDraw.Draw(img), brain.result["error"][:52], (255, 80, 80))
                    else:
                        draw_result(img, brain.result, brain.secs)
                    show(img); mode = "result"
                time.sleep(0.25)  # leave the CPU to Mirage
            elif mode == "result":
                if pressed:  # any key: back to live view (ENTER goes live, press again to ask)
                    mode = "live"
                time.sleep(0.05)
    finally:
        cam.stop()
        fb.seek(0); fb.write(bytes(W * H * 2))


def self_test(png):
    frame = np.zeros((CAM_H, CAM_W, 3), np.uint8); frame[CAM_H // 2, CAM_W // 2] = 255
    for z in ZOOMS:
        c = view(frame, z)
        assert abs(c.shape[1] / c.shape[0] - W / H) < 0.01, c.shape            # LCD shape, so boxes map 1:1
        assert c.shape[1] == CAM_W // z, c.shape
        (py, px), = np.argwhere(c[..., 0])                                     # centre stays centre
        assert abs(py - c.shape[0] / 2) <= 1 and abs(px - c.shape[1] / 2) <= 1, (py, px, c.shape)
    assert view(frame, 2).shape[1] >= 400  # 2x still gives Mirage most of its ~512 px input
    assert box_on_lcd([0, 0, 1000, 1000]) == (0, 0, W, H)
    img = Image.new("RGB", (W, H), (40, 40, 40))
    draw_result(img, {"objects": [{"name": "mug", "bbox": [300, 300, 600, 800], "score": 0.81},
                                  {"name": "blob", "bbox": [0, 0, 1000, 500], "score": 0.2}],  # under MIN_SCORE: hidden
                      "text": [{"text": "STOP"}]}, 5.2)
    assert img.getpixel((5, 5)) == (40, 40, 40), "low-score box was drawn"
    low = Image.new("RGB", (W, H), (40, 40, 40))
    draw_result(low, {"objects": [{"name": "blob", "bbox": [0, 0, 1000, 1000], "score": 0.2}]}, 3)
    assert low.getpixel((1, 1)) == (40, 40, 40), "low-score box was drawn"
    assert len(rgb565(img)) == W * H * 2
    img.save(png); print("self-test OK ->", png)


if __name__ == "__main__":
    self_test(sys.argv[2] if len(sys.argv) > 2 else "aicam_test.png") if "--test" in sys.argv else main()
