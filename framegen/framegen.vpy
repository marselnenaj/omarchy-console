# Frame generation for a live capture: in-between frames from motion vectors (MVTools).
#
# mpv hands the capture in as `video_in`. The player passes its settings in
# `user_data` (mpv's vapoursynth user-data option), for example
# "cadence=2;factor=2;strips=8;margin=48":
#
#   cadence  capture frames per game frame (2 = a 30 fps game in a 60 Hz signal)
#   factor   output frames per game frame (2 = 30 -> 60, 4 = 30 -> 120)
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

if not hasattr(core, "mv"):
    for path in ("/usr/lib/vapoursynth/libmvtools.so",
                 os.path.expanduser("~/.local/lib/vapoursynth/libmvtools.so"),
                 os.path.expanduser("~/.local/lib/vapoursynth/mvtools.so")):
        if os.path.exists(path):
            core.std.LoadPlugin(path)
            break

opts = {"cadence": 2, "factor": 2, "strips": 8, "margin": 48, "rate": "60000/1001"}
for item in str(globals().get("user_data", "")).split(";"):
    key, _, value = item.partition("=")
    key, value = key.strip(), value.strip()
    if key == "rate" and value.replace("/", "", 1).isdigit():
        opts[key] = value
    elif key in opts and value.isdigit():
        opts[key] = int(value)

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
