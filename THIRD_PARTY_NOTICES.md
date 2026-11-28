# Third-party notices

Everything here is MIT licensed (see `LICENSE`) except the parts below, which
keep their own licences and notices.

| Part | Source | Licence |
| --- | --- | --- |
| `shaders/ArtCNN_C4F16_DS.glsl`, `shaders/ArtCNN_C4F32_DS.glsl` | ArtCNN by Joao Chrisostomo and Kacper Michajlow, https://github.com/Artoriuz/ArtCNN | MIT, notice in each file |
| `shaders/SMAA.glsl`, `tools/make_smaa.py` | SMAA by Jorge Jimenez, Jose I. Echevarria, Belen Masia, Fernando Navarro and Diego Gutierrez, https://github.com/iryoku/smaa (commit 71c806a), ported to an mpv user shader for Console | MIT, notice in the file |
| `shaders/FSR.glsl` | AMD FidelityFX Super Resolution 1.0.2, ported to mpv by agyild, with optimizations credited to atyuwen | MIT, AMD's notice in the file |
| `i18n/locales.json` | Omarchy's language registry, https://github.com/basecamp/omarchy | MIT |
| `framegen/mpv-live.patch` | Changes to mpv 0.42.0 (`vf_vapoursynth.c`, a new `live` filter, the Vulkan and Wayland output), https://github.com/mpv-player/mpv | Applies to mpv under mpv's own licence (LGPL-2.1-or-later for these files); the patch itself is offered under the same terms |
| `framegen/libplacebo.wrap` | Points the build at libplacebo 7.387.0, https://github.com/haasn/libplacebo, pinned to its commit | libplacebo is LGPL-2.1-or-later; built into the local mpv only when the system's is older |
| `assets/console-capture.svg` | The controller outline from Material Design Icons (google-controller), https://pictogrammers.com, as shipped in the Nerd Fonts | Apache-2.0 |

`agpl/psregist.py` links a PlayStation for Remote Play. It is a port of parts of chiaki-ng
(https://github.com/streetpea/chiaki-ng, commit 43728af) and therefore licensed AGPL-3.0-only
(`LICENSES/AGPL-3.0.txt`), unlike the rest of Console (MIT). It is a separate program that
Console runs; its tests are `tests/test_psregist.py` with fixtures in `tests/fixtures/psregist`.

Downloaded on request for Remote Play (not bundled): chiaki-ng 1.10.1
(AGPL-3.0, https://github.com/streetpea/chiaki-ng) and Greenlight 2.4.2 (MIT,
https://github.com/unknownskl/greenlight), each checked against its SHA-256.

Not bundled, used at runtime when installed: mpv, VapourSynth, MVTools
(`vapoursynth-plugin-mvtools`, GPL-2.0), v4l-utils, PipeWire/PulseAudio tools,
VapourSynth-RIFE-ncnn-Vulkan (MIT, with ncnn, BSD-3-Clause; built by the setup script
from https://github.com/styler00dollar/VapourSynth-RIFE-ncnn-Vulkan) and its RIFE
models (Practical-RIFE, MIT), and for DLSS 5 the DLSSNR layer (AGPL-3.0,
https://github.com/van-thieu/DLSSNR-Video) with NVIDIA's own runtime, which every user
obtains from NVIDIA.

The translations in `i18n/` other than English began with machine assistance
and are checked by `tests/test_i18n.py` for structure; native speakers have
not reviewed all of them. Corrections are welcome.

PlayStation, Xbox, Nintendo Switch, Steam Deck, Elgato, Cam Link, NVIDIA and DLSS are
trademarks of their owners. They are named only to say what the plugin works
with; this project is not affiliated with or endorsed by any of them.

## Screenshot background

The game picture in `screenshots/` is "Caliente Mountain Road at Sunset (51280834522)" by
blmcalifornia (Bureau of Land Management California), public domain,
https://commons.wikimedia.org/wiki/File:Caliente_Mountain_Road_at_Sunset_(51280834522).jpg
