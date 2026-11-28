# Frame generation for a live capture: in-between frames from motion vectors,
# either MVTools on the CPU or RIFE (a neural network) on the GPU.
#
# mpv hands the capture in as `video_in`. The player passes its settings in
# `user_data` (mpv's vapoursynth user-data option), for example
# "cadence=2;factor=2;strips=8;margin=48":
#
#   cadence  capture frames per game frame (2 = a 30 fps game in a 60 Hz signal)
#   factor   output frames per game frame (2 = 30 -> 60, 4 = 30 -> 120)
#   method   mvtools (CPU) or rife (GPU, Vulkan)
#   model    the RIFE model number (see the plugin's list; 65 = v4.22 lite)
#   scale    percent of the picture size RIFE works at (50 by default)
#
# Latency: an in-between frame needs the next game frame. MVTools.FlowInter
# also asks for the vectors of the frame after that, so it runs on triplets
# [m, m+1, m+1] and never waits for m+2. Output n is released once capture
# frame n*cadence/factor + cadence has arrived, which gives every frame one
# game frame of compute time and keeps the output evenly paced.
#
# The frame is computed in horizontal strips in parallel, each with a margin
# so motion across strip borders is found, then the margins are cut away.
# Very fast pans can still show seams between strips; fewer, taller strips
# fix that but cost more time than a 60 Hz frame allows on most CPUs
# (measured with tests/bench-framegen.py).
import os

import vapoursynth as vs

core = vs.core

opts = {"cadence": 2, "factor": 2, "strips": 8, "margin": 48, "rate": "60000/1001", "method": "mvtools", "model": 65, "scale": 50}
for item in str(globals().get("user_data", "")).split(";"):
    key, _, value = item.partition("=")
    key, value = key.strip(), value.strip()
    if key == "rate" and value.replace("/", "", 1).isdigit():
        opts[key] = value
    elif key == "method" and value in ("mvtools", "rife"):
        opts[key] = value
    elif key in opts and value.isdigit():
        opts[key] = int(value)

if opts["method"] == "rife" and not hasattr(core, "rife"):
    for path in ("/usr/lib/vapoursynth/librife.so",
                 os.path.expanduser("~/.local/lib/vapoursynth/rife/librife.so")):
        if os.path.exists(path):
            core.std.LoadPlugin(path)
            break

if opts["method"] == "mvtools" and not hasattr(core, "mv"):
    for path in ("/usr/lib/vapoursynth/libmvtools.so",
                 os.path.expanduser("~/.local/lib/vapoursynth/libmvtools.so"),
                 os.path.expanduser("~/.local/lib/vapoursynth/mvtools.so")):
        if os.path.exists(path):
            core.std.LoadPlugin(path)
            break

CADENCE = opts["cadence"] if opts["cadence"] in (1, 2) else 2
FACTOR = opts["factor"] if opts["factor"] in (2, 4) else 2
if FACTOR % CADENCE:
    FACTOR = 2
STRIPS = max(1, min(16, opts["strips"]))
MARGIN = max(0, min(256, opts["margin"])) // 2 * 2

src = video_in  # noqa: F821 (provided by mpv)
# The capture rate comes from the player: mpv's own estimate for a live
# source drifts, and output timestamps built on it run ahead of the signal.
fps_num, _, fps_den = opts["rate"].partition("/")
fps_num, fps_den = int(fps_num), int(fps_den or 1)

# The real game frames: drop the repeats of a 30 fps game in a 60 Hz signal.
game = core.std.SelectEvery(src, cycle=CADENCE, offsets=0) if CADENCE > 1 else src
if opts["method"] == "rife":
    # RIFE: a neural network estimates the motion on the GPU (Vulkan, any
    # vendor). It needs only the two game frames around each new frame, so
    # the same gate below gives it one game frame of time.
    # At 1080p the plugin takes about 30 ms per new frame on a Radeon RX 6800,
    # too slow for live play; at half size it takes about 9 ms. So the new
    # frames are made at `scale` percent and scaled back up, while every real
    # game frame stays untouched at full resolution.
    w = max(64, game.width * opts["scale"] // 100 // 8 * 8)
    h = max(64, game.height * opts["scale"] // 100 // 8 * 8)
    rgb = core.resize.Bicubic(game, w, h, format=vs.RGBS, matrix_in_s="709")
    rgb = core.rife.RIFE(rgb, model=opts["model"], factor_num=FACTOR, factor_den=1, sc=True, gpu_thread=4)
    made = core.resize.Bicubic(rgb, game.width, game.height, format=vs.YUV420P8, matrix_s="709")
    mids = [core.std.SelectEvery(made, cycle=FACTOR, offsets=k) for k in range(1, FACTOR)]
    out = core.std.Interleave([game] + mids)
else:
    nxt = game[1:] + game[-1]
    tri = core.std.Interleave([game, nxt, nxt])

    def between(clip):
        """FACTOR - 1 in-between frames for every triplet start, from one set of vectors."""
        sup = core.mv.Super(clip, pel=1, hpad=16, vpad=16)
        bv = core.mv.Analyse(sup, isb=True, blksize=16, overlap=8, search=3, truemotion=True)
        fv = core.mv.Analyse(sup, isb=False, blksize=16, overlap=8, search=3, truemotion=True)
        # thscd: do not morph across cuts (camera changes, menus)
        return [core.mv.FlowInter(clip, sup, bv, fv, time=100.0 * k / FACTOR, ml=100, thscd1=400, thscd2=130)
                for k in range(1, FACTOR)]

    H = tri.height
    step = (H // STRIPS) // 2 * 2
    strips = [[] for _ in range(FACTOR - 1)]
    for i in range(STRIPS):
        y0 = i * step
        y1 = H if i == STRIPS - 1 else (i + 1) * step
        top, bot = max(0, y0 - MARGIN), min(H, y1 + MARGIN)
        for k, frames in enumerate(between(core.std.Crop(tri, top=top, bottom=H - bot))):
            strips[k].append(core.std.Crop(frames, top=y0 - top, bottom=bot - y1))
    mids = [core.std.SelectEvery(core.std.StackVertical(parts) if len(parts) > 1 else parts[0], cycle=3, offsets=0)
            for parts in strips]
    out = core.std.Interleave([game] + mids)

# Pacing gate: output n waits for capture frame n*CADENCE/FACTOR + CADENCE.
ahead = src[CADENCE:]
repeat = FACTOR // CADENCE
if repeat > 1:
    ahead = core.std.Interleave([ahead] * repeat)
if ahead.num_frames < out.num_frames:
    ahead = ahead + ahead[-1] * (out.num_frames - ahead.num_frames)
out = core.std.ModifyFrame(out, clips=[out, ahead[:out.num_frames]], selector=lambda n, f: f[0])
out = core.std.AssumeFPS(out, fpsnum=fps_num * FACTOR, fpsden=fps_den * CADENCE)
out.set_output()
