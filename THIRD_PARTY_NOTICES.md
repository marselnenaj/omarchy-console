# Third-party notices

Everything here is MIT licensed (see `LICENSE`) except the parts below, which
keep their own licences and notices.

| Part | Source | Licence |
| --- | --- | --- |
| `shaders/ArtCNN_C4F16_DS.glsl`, `shaders/ArtCNN_C4F32_DS.glsl` | ArtCNN by Joao Chrisostomo and Kacper Michajlow, https://github.com/Artoriuz/ArtCNN | MIT, notice in each file |
| `shaders/FSR.glsl` | AMD FidelityFX Super Resolution 1.0.2, ported to mpv by agyild, with optimizations credited to atyuwen | MIT, AMD's notice in the file |
| `i18n/locales.json` | Omarchy's language registry, https://github.com/basecamp/omarchy | MIT |
| `framegen/mpv-live.patch` | A change to mpv's `video/filter/vf_vapoursynth.c`, https://github.com/mpv-player/mpv | Applies to mpv under mpv's own licence (LGPL-2.1-or-later for this file); the patch itself is offered under the same terms |

Not bundled, used at runtime when installed: mpv, VapourSynth, MVTools
(`vapoursynth-plugin-mvtools`, GPL-2.0), v4l-utils, PipeWire/PulseAudio tools.

The translations in `i18n/` other than English began with machine assistance
and are checked by `tests/test_i18n.py` for structure; native speakers have
not reviewed all of them. Corrections are welcome.

PlayStation, Xbox, Nintendo Switch, Steam Deck, Elgato and Cam Link are
trademarks of their owners. They are named only to say what the plugin works
with; this project is not affiliated with or endorsed by any of them.
