# Console for Omarchy

Your PlayStation, Xbox or Switch in a window on your Omarchy desktop. Plug the console into a USB
capture card, press **Play** in the bar and play next to your other windows, with the game's sound,
about 20 ms behind the console. No more switching the monitor's input.

<p align="center"><img src="docs/preview.png" width="400" alt="The Console panel in the Omarchy bar: the PS5 drawn next to the Cam Link and the screen, sharpening and frame generation, what is plugged in, switches and every key"></p>

- **Plug in and play.** Console finds the card, its best mode and its sound by itself.
- **Sharper than the card.** Most cards pass 1080p; Console sharpens it to your 1440p or 4K screen.
- **Smoother than the game.** Frame generation turns 30 fps games into 60.
- **Made for Omarchy.** A bar icon, a panel in the theme's colours, 50 languages, no settings files
  to touch.

[Install](#install) · [Your console](#your-console-and-card) · [Delay](#how-much-delay) ·
[Frame generation](#frame-generation) · [DLSS 5](#dlss-5-on-nvidia) · [Settings](#settings) ·
[Troubleshooting](#when-something-is-off) · [Questions](#questions)

## Install

```sh
omarchy plugin add https://github.com/marselnenaj/omarchy-console --enable
```

1. Plug the capture card into a USB 3 port (usually blue) and the console into the card.
2. Click the controller icon in the bar and press **Play**. The picture opens in a window; `f`
   makes it full screen.
3. In the panel, say what is plugged in and pick sharpening and frame generation.

A middle click on the icon plays straight away, or brings the window to the front.

Needs `mpv`, `v4l-utils` and PipeWire's `pactl`, `parec` and `pacat`, all part of a standard
Omarchy install. Frame generation needs a one-time build, see [below](#frame-generation).

## What it does

| | |
| --- | --- |
| **Finds everything** | Picks the capture card (webcams and virtual cameras are left out), its best mode and the card's own sound input. A card that takes 4K at 60 fps plays 4K60; one that takes 4K only at 30 fps plays 1080p60 and Console sharpens it. Every mode the card offers can also be picked in the panel. With several cards you pick one; the choice survives replugging. |
| **Low delay** | mpv reads straight from the card, nothing is buffered. See [How much delay](#how-much-delay). |
| **Sharpening** | ArtCNN (an AI upscaler), ArtCNN+ (sharper, about 13 ms of GPU per frame), FSR (fast and clean) or off, with an anti-aliasing pass before it. |
| **Frame generation** | In-between frames for 30 fps games, from motion vectors on the CPU or from RIFE, a neural network on the GPU. |
| **DLSS 5 on NVIDIA** | With an RTX card and the DLSSNR helper, DLSS 5 neural rendering on the console picture. |
| **Recording** | Record button and "save the last 30 seconds" in the panel (or `Ctrl+r` and `s` in the window): the game picture with only the game's sound, into `~/Videos/Console`. |
| **Sound** | Plays as a normal audio client, so Discord and other screen sharing pick it up. |
| **Lag guard** | When the GPU falls behind and frames back up, Console switches to a lighter sharpener and, if needed, reconnects. |
| **Quiet background jobs** | GPU-heavy user services you name are frozen while you play and resumed afterwards. |
| **Controls in the game window** | Move the mouse for a control bar, press `Tab` for a quick menu with every setting and the game's volume. Nothing covers the game while you play. |
| **The panel** | The live picture with its delay and frame rate while you play; the console, card and screen drawn with what Console found while you do not; every setting and every key. |

Everything runs on your machine. Console opens no network connections; only the optional frame
generation setup downloads source code.

## Keys in the window

| Key | | Key | |
| --- | --- | --- | --- |
| `f` | full screen | `Esc` | back to a window |
| `r` | reconnect picture and sound | `u` | next sharpener |
| `a` | anti-aliasing on or off | `g` | frame generation on or off |
| `m` | sound on or off | `i` / `I` | statistics once / always |
| `Ctrl+r` | record, again to stop | `s` | save the last 30 seconds |
| `Tab` | quick menu | `?` | all keys |
| `9` / `0` | game volume down, up | | |
| `q` | quit | double click | full screen |

Move the mouse and the window shows a status line (delay, frame rate, sharpener, recording time)
and a control bar for two seconds; otherwise nothing covers the game. `Tab` opens a quick menu with
every setting and the game's volume, `?` lists all keys, and saved clips show a short notice.

## Your console and card

| Console | What to set |
| --- | --- |
| PlayStation 5 | Settings, System, HDMI: turn off **Enable HDCP**, or the card shows NO SIGNAL. Video output 1080p or automatic. |
| PlayStation 4 | Settings, System: turn off **Enable HDCP**. |
| Xbox Series X\|S, Xbox One | Games are not protected. Streaming apps stay black. |
| Nintendo Switch | Works in the dock. Switch 2 not tested yet. |
| Steam Deck, PC, camera | Works as is. |

- **USB 3.** Cards need USB 3 for 1080p at 60 fps. The panel draws the USB link red when the card
  sits on USB 2.
- **Modes.** Auto takes 60 fps first, then the highest resolution: 4K60 on cards that can, 1080p60
  on the many that take 4K only at 30 fps. Under **Picture from the card** the panel lists every
  mode the card offers right now; the drawing shows what comes in (like `1080p60`) and what your
  screen shows (like `4K, 60 Hz`).
- **Tested** with an Elgato Cam Link 4K and a PlayStation 5. Other UVC capture cards (Elgato,
  AVerMedia, Magewell, the common MS2109 and MS2130 sticks and their many brands) are recognized
  and handled by the same code, but I could only test my own. Reports are welcome.
- **Which console is plugged in** cannot be read through a USB capture card, so you pick it once in
  the panel. Console remembers it per card.

## How much delay

Measured with a PlayStation 5, an Elgato Cam Link 4K, a Radeon RX 6800 and a 4K 60 Hz screen. The
delay is the age of the frame on screen, counted from the moment the card delivered it.

| Setup | Delay |
| --- | --- |
| Plain, FSR sharpening | 11 ms inside the player, about 21 ms measured from outside |
| Frame generation, motion vectors | about 52 ms |
| Frame generation, RIFE | about 70 ms |

For reference: a 30 fps game shows each frame for 33 ms, a 60 Hz screen refreshes every 17 ms.

## Frame generation

Frame generation makes in-between frames for 30 fps games, so they move at 60 fps (or 120 on a
120 Hz screen). The game itself still runs at 30, so it does not react faster; it looks smoother.
Two ways, picked in the panel:

| | How | Strong at | Weak at |
| --- | --- | --- | --- |
| **Motion vectors** | MVTools on the CPU, about 16 ms per game frame | Sharp in-between frames, the lowest delay (about 52 ms) | Very fast pans are found, but a few odd blocks can show at the seam in the middle of the picture |
| **RIFE** | A neural network on the GPU, through Vulkan (AMD, NVIDIA, Intel) | The cleanest motion, also on the fastest pans | About 70 ms delay, in-between frames slightly softer (made at half size), 60 fps only; leave ArtCNN+ off with it |

Measured live with a PlayStation 5 on a Radeon RX 6800: both hold 59.94 fps with no dropped frames.

Both need mpv with VapourSynth plus a small patch that stops mpv from holding every frame back
before the filter. In the panel press **Set up frame generation**: a terminal opens, asks before
installing packages (`vapoursynth`, `vapoursynth-plugin-mvtools`, build tools), builds mpv 0.41.0
into `~/.local/opt/console-capture/mpv` and, if you want, RIFE into `~/.local/lib/vapoursynth/rife`.
Your system mpv is not touched.

`python3 tests/bench-framegen.py picture.png` measures motion vectors on your machine,
`METHOD=rife MODEL=65 python3 tests/bench-framegen.py picture.png` measures RIFE.

## DLSS 5 on NVIDIA

With an NVIDIA RTX card, Console can hand its picture to DLSS 5 neural rendering through
[DLSSNR](https://github.com/van-thieu/DLSSNR-Video), a community Vulkan layer that runs NVIDIA's
Windows runtime under Wine. Console does not ship it or NVIDIA's files.

1. Install DLSSNR as its README describes.
2. Import `nvngx_dlssnr.dll` from NVIDIA's Windows software: `dlssnr-helper import-binaries <folder>`.
3. Start the helper: `dlssnr-helper start`.

**DLSS 5** then appears under Sharpen in the panel. Console starts its player with the layer on
(`VKLayer_DLSS5=1`) and leaves its own sharpening off.

I have an AMD card and could not test this path. DLSSNR is experimental and not certified by
NVIDIA; reports are welcome. On AMD and Intel cards, ArtCNN (AI upscaling) and RIFE (AI frame
generation) are the equivalents that run everywhere.

## Settings

The panel covers the everyday ones. All of them live in `~/.config/console-capture/settings.json`:

| Key | Values | |
| --- | --- | --- |
| `mode` | `""` for auto, or like `"3840x2160@59.94:NV12"` | the card's mode |
| `upscaler` | `artcnn`, `artcnn-strong`, `fsr`, `dlss`, `off` | sharpening |
| `antialias` | `true`, `false` | FXAA before sharpening |
| `framegen` | `true`, `false` | frame generation |
| `framegenMethod` | `mvtools`, `rife` | how in-between frames are made |
| `framegenTarget` | `60`, `120` | frames per second it makes |
| `fullscreen` | `true`, `false` | remembered from the last session |
| `monitor` | a name from `hyprctl monitors` | open on this screen |
| `autoOpen` | `true`, `false` | open when the card is plugged in |
| `pauseUnits` | `["my-gpu-job.service"]` | user services frozen while you play |
| `lagGuard` | `true`, `false` | clear backed-up frames by itself |
| `replay` | `true`, `false` | keep the last 30 seconds while playing |

## When something is off

- **Black picture or NO SIGNAL:** HDCP is on, see [Your console](#your-console-and-card).
- **The card is gone after replugging:** unplug USB and HDMI for 30 seconds and plug the card into a
  port on the computer, not a hub.
- **The picture lags more and more:** something else uses the GPU. The lag guard reconnects; name
  the job in `pauseUnits` to have it paused while you play.
- **No game sound in Discord:** share the window with audio; the stream is called Console.
- **The card stutters while showing NO SIGNAL:** some cards drop frames on their own test picture
  while their audio runs. With a real picture they do not.

## Questions

**Does the game react faster with frame generation?** No. The console still runs the game at its
own frame rate; frame generation makes motion smoother on your screen and adds delay.

**HDR?** Not yet. Most USB capture cards, the Cam Link 4K included, pass SDR only.

**Can I record or stream while playing?** Yes, three ways:

- **In the panel:** Record, and Keep the last 30 seconds with Save last 30 s, like a console's
  share button. Console records its own window (or its screen in full screen) with the sound
  straight from the card, so a clip holds only the game, no notifications or voice chat. Files go
  to `~/Videos/Console`. This uses gpu-screen-recorder, the same recorder as Omarchy's, so the
  recording indicator in the bar lights up too. The 30 second buffer stays in memory (about
  200 MB) and runs only while the player is open.
- **With Omarchy's recorder, a capture plugin or OBS's screen capture:** the game is a normal
  window and its sound a normal audio stream called Console. Tested with gpu-screen-recorder at
  4K and 60 fps while playing, with no effect on the delay or frame rate.
- **Not possible:** a second program opening the capture card itself (OBS's video capture device
  source) while Console runs; Linux lets one program read a capture card at a time.

**Why 59.94 and not 60 fps?** That is what the console sends: PlayStation and Xbox output the
59.94 Hz TV rate, and the card passes on exactly what it receives. Making 60.00 from it would mean
inventing or repeating a frame every 17 seconds. On a 60 Hz screen this shows as one repeated frame
in about 1000; a screen with variable refresh (VRR) avoids even that.

**Does it work without a capture card, over Remote Play?** No, Console reads a capture card.

**Why mpv?** It reads the card directly, has a low-latency mode, runs shaders on the GPU and can
run VapourSynth filters, which is everything this needs.

## How it works

```
console --HDMI--> capture card --USB--> mpv (v4l2) --> frame generation --> sharpening --> screen
                                   \--> card's sound input --> parec | pacat --> speakers
```

- `bin/console-capture`: the one helper. `status` (JSON for the panel), `play`, `open`, `quit`,
  `reconnect`, `set`, `console`, `record`, `snapshot`, `launcher`, `setup-framegen`.
- `lib/consolecap/`: finding cards in sysfs and udev, picking the mode from `v4l2-ctl`, pairing the
  sound input through the card's USB device, settings, the player loop.
- `mpv/console.lua` (keys, live settings), `mpv/lagguard.lua`, `framegen/framegen.vpy`.
- `BarWidget.qml`, `Panel.qml`, `ConnectionScene.qml`: the bar icon and the panel. The device
  drawings come from a design sheet and are drawn in the theme's colours. Strings in `i18n/`.

## Develop

```sh
python3 -I -m unittest discover -s tests   # engine and catalog tests, no hardware needed
omarchy plugin validate .
```

Translations: `i18n/en.json` is the source; every language has the same keys and placeholders,
checked by `tests/test_i18n.py`. Most were written with machine help; corrections from native
speakers are welcome.

## Remove

```sh
omarchy plugin remove io.github.marselnenaj.console-capture
rm -rf ~/.config/console-capture ~/.local/opt/console-capture ~/.cache/console-capture
rm -rf ~/.local/lib/vapoursynth/rife
rm -f ~/.local/share/applications/console-capture.desktop
```

## Licence

MIT. Shaders, the mpv patch and the optional RIFE build keep their own licences, see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Console is not affiliated with Sony, Microsoft,
Nintendo, Valve, NVIDIA or Elgato; their product names only say what it works with.
