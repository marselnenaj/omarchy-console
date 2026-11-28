# Console for Omarchy

Play your PlayStation, Xbox, Switch or any other HDMI device on your Omarchy desktop through a USB
capture card. Click Play in the bar's panel and the picture opens in a window, with its sound,
11 to 25 ms behind the console. No more switching the monitor's input.

<p align="center"><img src="docs/preview.png" width="420" alt="The Console panel in the Omarchy bar: the drawn connection from the PS5 through the Cam Link to the screen, sharpening and frame generation, the device and every key"></p>

## What you get

| | |
| --- | --- |
| **It finds everything by itself** | Plug in the card. Console picks it (webcams and virtual cameras are left out), takes its best mode (60 fps first, then the highest resolution) and the card's own sound input. With several cards you pick one in the panel, and the choice survives replugging. |
| **A low-latency window** | mpv straight from the card, nothing buffered. On an Elgato Cam Link 4K a frame is 11 ms old inside the player and about 21 ms measured from outside. |
| **Sharpening to your screen** | Most cards pass 1080p at 60 fps. On a 1440p or 4K screen Console sharpens it up: ArtCNN (an AI upscaler), ArtCNN+ (sharper, about 13 ms of GPU per frame), FSR (fast and clean) or off, with an anti-aliasing pass before it. |
| **Frame generation** | In-between frames turn a 30 fps game into 60 fps, or 120 on a 120 Hz screen: motion vectors on the CPU, or RIFE, a neural network on the GPU. Optional, see below. |
| **DLSS 5 on NVIDIA** | With an RTX card and the DLSSNR helper, DLSS 5 neural rendering works on the console picture. Untested by me, see below. |
| **Sound your friends hear** | The card's audio plays as a normal audio client, so Discord and other screen sharing pick it up. |
| **A lag guard** | If the GPU falls behind and frames back up, Console switches to a lighter sharpener and, if that is not enough, reconnects. |
| **Quiet background jobs** | GPU-heavy user services you list are frozen while you play and resumed afterwards. |
| **The panel** | The live picture with its delay and frame rate while you play, the connection drawn with what Console found while you do not, every setting and every key. In all 50 Omarchy languages. |

Everything runs on your machine. Console opens no network connections; only the optional
frame generation setup downloads mpv's source.

## Install

```sh
omarchy plugin add https://github.com/marselnenaj/omarchy-console --enable
```

Then:

1. Plug the capture card into a USB 3 port and the console into the card.
2. Click the controller icon in the bar and press **Play** in the panel. The picture opens in a
   window; `f` makes it full screen.
3. In the panel say what is plugged in, pick sharpening, set up frame generation.

A middle click on the icon plays straight away, or brings the window to the front.

Needs `mpv`, `v4l-utils` and PipeWire's `pactl`, `parec` and `pacat`, all on
a standard Omarchy install.

## Keys in the window

| Key | | Key | |
| --- | --- | --- | --- |
| `f` | full screen | `Esc` | back to a window |
| `r` | reconnect picture and sound | `u` | next sharpener |
| `a` | anti-aliasing on or off | `g` | frame generation on or off |
| `m` | sound on or off | `i` / `I` | statistics once / always |
| `q` | quit | double click | full screen |

The window shows the main keys for a few seconds when it opens; the panel lists all of them.

## Your console and card

| Console | What to set |
| --- | --- |
| PlayStation 5 | Settings, System, HDMI: turn off **Enable HDCP**, or the card shows NO SIGNAL. Video output 1080p or automatic. |
| PlayStation 4 | Settings, System: turn off **Enable HDCP**. |
| Xbox Series X\|S, Xbox One | Games are not protected. Streaming apps stay black. |
| Nintendo Switch | Works in the dock. Switch 2 not tested yet. |
| Steam Deck, PC, camera | Works as is. |

- **USB 3.** Cards need a USB 3 port (usually blue) for 1080p at 60 fps. The panel turns the USB
  link red when the card sits on USB 2.
- **4K cards.** Many take 4K only at 30 fps. Console prefers 60 fps and sharpens to your screen.
- **Tested** with an Elgato Cam Link 4K and a PlayStation 5. Other UVC capture cards (Elgato,
  AVerMedia, Magewell, the common MS2109 and MS2130 sticks and their many brands) are recognized
  and handled by the same code, but I could only test my own. Reports are welcome.
- **Which console is plugged in** cannot be read through a USB capture card, so you pick it once in
  the panel. Console remembers it per card.

## Frame generation

Frame generation makes in-between frames for 30 fps games: 60 fps, or 120 on a 120 Hz screen.
Two ways, picked in the panel:

| | How | Good at | Measured (RX 6800, 32-thread CPU, 33 ms per game frame) |
| --- | --- | --- | --- |
| **Motion vectors** | MVTools on the CPU | Sharp in-between frames | 21 ms for 60 fps, 29 ms for 120 fps. Very fast pans can tear between strips. |
| **RIFE** | A neural network on the GPU (Vulkan: AMD, NVIDIA, Intel) | Clean on fast pans: 8 times less error than motion vectors there | 19 ms for 60 fps. The new frames are made at half size, so they are a little softer; 120 fps is too slow on this GPU. |

Both need mpv with VapourSynth plus a small patch that stops mpv from holding every frame back
before the filter. In the panel press **Set up frame generation**: a terminal opens, asks before
installing packages (`vapoursynth`, `vapoursynth-plugin-mvtools`, build tools), builds mpv 0.41.0
into `~/.local/opt/console-capture/mpv` and, if you want, RIFE into
`~/.local/lib/vapoursynth/rife`. Your system mpv is not touched.

`python3 tests/bench-framegen.py picture.png` measures motion vectors on your machine,
`METHOD=rife MODEL=65 python3 tests/bench-framegen.py picture.png` measures RIFE.

## DLSS 5 on NVIDIA

With an NVIDIA RTX card, Console can hand its picture to DLSS 5 neural rendering through
[DLSSNR](https://github.com/van-thieu/DLSSNR-Video), a community Vulkan layer that runs NVIDIA's
Windows runtime under Wine. Console does not ship it or NVIDIA's files. Install DLSSNR, import
`nvngx_dlssnr.dll` from NVIDIA's Windows software with `dlssnr-helper import-binaries`, start
`dlssnr-helper start`, and **DLSS 5** appears under Sharpen in the panel. Console then starts its
player with the layer on (`VKLayer_DLSS5=1`) and leaves its own sharpening off.

I have an AMD card and could not test this path. DLSSNR is experimental and not certified by
NVIDIA; reports are welcome. On AMD and Intel cards, ArtCNN (AI upscaling) and RIFE (AI frame
generation) are the equivalents that run everywhere.

## Settings

The panel covers the everyday ones. All of them live in `~/.config/console-capture/settings.json`:

| Key | Values | |
| --- | --- | --- |
| `upscaler` | `artcnn`, `artcnn-strong`, `fsr`, `dlss`, `off` | sharpening |
| `antialias` | `true`, `false` | FXAA before sharpening |
| `framegen` | `true`, `false` | frame generation |
| `framegenTarget` | `60`, `120` | frames per second it makes |
| `framegenMethod` | `mvtools`, `rife` | how in-between frames are made |
| `fullscreen` | `true`, `false` | remembered from the last session |
| `monitor` | a name from `hyprctl monitors` | open on this screen |
| `autoOpen` | `true`, `false` | open when the card is plugged in |
| `pauseUnits` | `["my-gpu-job.service"]` | user services frozen while you play |
| `lagGuard` | `true`, `false` | clear backed-up frames by itself |

## When something is off

- **Black picture or NO SIGNAL:** HDCP is on, see the table above.
- **The card is gone after replugging:** unplug USB and HDMI for 30 seconds and plug the card into a
  port on the computer, not a hub.
- **The picture lags more and more:** something else uses the GPU. The lag guard reconnects; list
  the job in `pauseUnits` to have it paused while you play.
- **No game sound in Discord:** share the window with audio; the stream is called Console.
- **The card stutters while showing NO SIGNAL:** some cards drop frames on their own test picture
  while their audio runs. With a real picture they do not.

## How it works

```
console --HDMI--> capture card --USB--> mpv (v4l2) --> sharpening shaders --> your screen
                                   \--> card's audio input --> parec | pacat --> your speakers
```

- `bin/console-capture`: the one helper. `status` (JSON for the panel), `play`, `open`, `quit`,
  `reconnect`, `set`, `console`, `snapshot`, `launcher`, `setup-framegen`.
- `lib/consolecap/`: finding cards in sysfs and udev, picking the mode from `v4l2-ctl`, pairing the
  sound input through the card's USB device, settings, the player loop.
- `mpv/console.lua` (keys, live settings), `mpv/lagguard.lua`, `framegen/framegen.vpy`.
- `BarWidget.qml`, `Panel.qml`, `ConnectionScene.qml`: the bar icon and the panel, in the Omarchy
  theme's colours. Strings in `i18n/`, one file per language.

## Develop

```sh
python3 -I -m unittest discover -s tests   # engine and catalog tests, no hardware needed
omarchy plugin validate .
```

Translations: `i18n/en.json` is the source; every language has the same keys and placeholders,
checked by `tests/test_i18n.py`. Corrections from native speakers are welcome.

## Remove

```sh
omarchy plugin remove io.github.marselnenaj.console-capture
rm -rf ~/.config/console-capture ~/.local/opt/console-capture ~/.cache/console-capture
rm -f ~/.local/share/applications/console-capture.desktop
```

## Licence

MIT. Shaders and the mpv patch keep their own licences, see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Console is not affiliated with Sony, Microsoft,
Nintendo, Valve or Elgato; their product names only say what it works with.
