#!/usr/bin/env python3
"""Measure framegen/framegen.vpy on a panning picture: time per game frame and error.

  python3 tests/bench-framegen.py PICTURE.png [PAN_X PAN_Y]
  METHOD=rife MODEL=23 python3 tests/bench-framegen.py PICTURE.png   (RIFE, model number)

A still picture is panned PAN_X/PAN_Y pixels per game frame (30 fps game in
a 60 Hz signal, every frame twice), run through the real script for each
mode, and every in-between frame is compared with the true crop at that
moment. A mode keeps up live when its time per game frame stays under
33 ms (30 fps games). Needs numpy, Pillow, VapourSynth and MVTools.
"""
import os
import sys
import time

import numpy as np
from PIL import Image
import vapoursynth as vs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "framegen", "framegen.vpy")
core = vs.core

picture = sys.argv[1]
VX = int(sys.argv[2]) if len(sys.argv) > 2 else 40
VY = int(sys.argv[3]) if len(sys.argv) > 3 else 8
GAME_FRAMES = 30

img = Image.open(picture).convert("L")
big = np.asarray(img.resize((1920 + VX * (GAME_FRAMES + 2) + 64, 1080 + VY * (GAME_FRAMES + 2) + 64), Image.BICUBIC))


def crop(t):
    x, y = int(round(t * VX)) + 32, int(round(t * VY)) + 32
    return big[y:y + 1080, x:x + 1920]


def capture(cadence):
    """The 60 Hz signal: each game frame `cadence` times."""
    times = [i // cadence for i in range(GAME_FRAMES * cadence)]
    blank = core.std.BlankClip(width=1920, height=1080, format=vs.YUV420P8, length=len(times),
                               fpsnum=60000, fpsden=1001, color=[0, 128, 128])

    def fill(n, f):
        out = f.copy()
        np.asarray(out[0])[:] = crop(times[n])
        return out
    return core.std.ModifyFrame(blank, blank, fill)


METHOD = os.environ.get("METHOD", "mvtools")
MODEL = int(os.environ.get("MODEL", "23"))


def run(cadence, factor):
    if hasattr(vs, "clear_outputs"):
        vs.clear_outputs()
    scope = {"video_in": capture(cadence), "user_data": "cadence=%d;factor=%d;method=%s;model=%d" % (cadence, factor, METHOD, MODEL)}
    with open(SCRIPT, encoding="utf-8") as handle:
        exec(compile(handle.read(), SCRIPT, "exec"), scope)
    out = vs.get_output(0)
    out = out[0] if isinstance(out, tuple) else out
    per_game, errors = [], []
    for g in range(2, GAME_FRAMES - 3):
        start = time.perf_counter()
        # mpv asks for several frames at once (concurrent-frames), so do the same.
        futures = [out.get_frame_async(g * factor + k) for k in range(factor)]
        frames = [f.result() for f in futures]
        per_game.append(time.perf_counter() - start)
        for k, frame in enumerate(frames):
            if k:
                truth = crop(g + k / factor).astype(np.int16)
                errors.append(np.abs(np.asarray(frame[0]).astype(np.int16) - truth).mean())
    ms = 1000 * np.median(per_game)
    budget = 1000 / (60 / cadence)
    print("%s: game %d fps -> %3d fps: %5.1f ms per game frame (budget %.0f ms, %s), error %.2f"
          % (METHOD if METHOD == "mvtools" else "rife model %d" % MODEL, 60 // cadence, 60 * factor // cadence, ms, budget, "keeps up" if ms < budget else "too slow",
             float(np.mean(errors))), flush=True)


for cadence, factor in ((2, 2), (2, 4), (1, 2)):
    run(cadence, factor)
