#!/usr/bin/env bash
# Mirage benchmark for CardputerZero.
# Usage: bash mirage-bench.sh            (takes a photo with the camera)
#        bash mirage-bench.sh photo.jpg  (uses an existing image)
set -u
VENV="$HOME/vision-ai"
IMG="${1:-$HOME/mirage-test.jpg}"

echo "== System =="
echo "kernel: $(uname -m), userland: $(getconf LONG_BIT)-bit"
free -m
python3 --version || { echo "python3 is missing: sudo apt install -y python3"; exit 1; }

# The pip wheels are 64-bit only; a 64-bit kernel can still run a 32-bit userland.
if [ "$(getconf LONG_BIT)" != 64 ]; then
  echo "32-bit OS: there is no cactus-compute wheel for it."
  echo "Flash 64-bit Raspberry Pi OS, or use the native linux-armv7 runner instead."
  exit 1
fi

echo "== Install =="
[ -d "$VENV" ] || python3 -m venv "$VENV" || { echo "venv failed: sudo apt install -y python3-venv"; exit 1; }
"$VENV/bin/pip" install -q -U cactus-compute || exit 1

echo "== Camera =="
if [ -z "${1:-}" ]; then
  CAM=$(command -v rpicam-still || command -v libcamera-still) \
    || { echo "No rpicam-still or libcamera-still found. Pass an image path instead."; exit 1; }
  "$CAM" -n -t 1000 --width 640 --height 480 -o "$IMG" || exit 1
fi
echo "image: $IMG"

echo "== Mirage =="
# The first run downloads the engine and weights, so the second describe is the real timing.
"$VENV/bin/python" - "$IMG" <<'PY'
import resource, sys, time
import cactus

img = sys.argv[1]
def peak_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024  # Linux reports KB

t = time.perf_counter()
mirage = cactus.Mirage()
print(f"load: {time.perf_counter() - t:.1f}s, peak RAM {peak_mb()} MB", flush=True)

first = None
for name, opts in [("full (first)", {}),
                   ("full (warm)", {}),
                   ("objects+text only", {"sections": ["objects", "text"]})]:
    t = time.perf_counter()
    result = mirage.describe(img, **opts)
    print(f"{name}: {time.perf_counter() - t:.1f}s, peak RAM {peak_mb()} MB", flush=True)
    first = first or result

print("\n== Result (first 1500 chars) ==")
print(str(first)[:1500])
PY
rc=$?

echo "== Verdict =="
case $rc in
  0)   echo "It runs. Next: sudo nmcli radio wifi off, then rerun to prove it works offline." ;;
  137) echo "Killed, most likely out of memory (check: dmesg | tail). Try more swap or the native runner." ;;
  132) echo "Illegal instruction: the engine uses CPU features the Cortex-A53 lacks." ;;
  *)   echo "Failed with exit code $rc. The error is printed above." ;;
esac
exit $rc
