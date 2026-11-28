# Console for Omarchy

Play your PlayStation, Xbox, Switch or any other HDMI device on your Omarchy desktop through a USB
capture card. Click the controller in the bar and the picture opens in a window, with its sound,
about 11 to 25 ms behind the console. No input switching on the monitor.

![The Console panel in the Omarchy bar](docs/preview.png)

## What you get

- **It finds everything by itself.** Plug in the card: Console picks it (webcams and virtual
  cameras are left out), takes its best mode (60 fps first, then the highest resolution) and the
  card's own sound input. With several cards you pick one in the panel; the choice survives
  replugging.
- **A low-latency window.** mpv straight from the card, no buffering. Measured on an Elgato
  Cam Link 4K: 11 ms inside the player, about 21 ms from the outside.
- **Sharpening to your screen.** Most cards pass 1080p at 60 fps. On a 1440p or 4K screen Console
  sharpens it back up: ArtCNN (an AI upscaler), ArtCNN+ (sharper, about 13 ms of GPU per frame),
  FSR (fast and clean) or off, with an optional anti-aliasing pass before it.
- **Frame generation for 30 fps games.** In-between frames from motion vectors turn 30 fps into 60,
  or into 120 on a 120 Hz screen. It costs about 36 ms more delay at 60 fps. Needs a one-time build,
  see below.
- **Sound your friends hear.** The card's audio plays as a normal audio client, so Discord and
  other screen sharing pick it up.
- **A lag guard.** If the GPU falls behind and frames back up, Console switches to a lighter
  sharpener and, if that is not enough, reconnects.
- **Background jobs pause while you play.** List GPU-heavy user services in `pauseUnits` and they
  are frozen while the window is open, then resumed.
- **The panel.** Right click the bar icon: the live picture with its delay and frame rate,
  sharpening and frame generation with what each costs, what is plugged in and tips for it.
  In all 50 Omarchy languages.

## Install

```sh
omarchy plugin add https://github.com/marselnenaj/omarchy-console-capture --enable
```

Needs `mpv`, `v4l-utils` and PipeWire's `pactl`, `parec` and `pacat` (all on a standard Omarchy
install). Click the controller icon to play, right click for the panel, middle click to quit.

## Hardware

- **A USB 3 port.** Cards need USB 3 (usually a blue port) for 1080p at 60 fps. The panel warns you
  when the card sits on USB 2.
- **HDCP off.** Consoles encrypt the picture with HDCP and capture cards then show a black screen
  or NO SIGNAL. PlayStation 5: Settings, System, HDMI, turn off Enable HDCP. PlayStation 4:
  Settings, System, turn off Enable HDCP. Games on Xbox and Switch are not protected; streaming
  apps on any console stay black.
- **Resolution.** Many cards take 4K only at 30 fps. Set the console to 1080p (or let it pick) and
  let Console sharpen it to your screen.
- **Tested with** an Elgato Cam Link 4K and a PlayStation 5. Other UVC capture cards (Elgato,
  AVerMedia, Magewell, the common MS2109 and MS2130 sticks) are recognized and handled by the same
  code, but I could only test my own. Reports are welcome.

## Frame generation

Frame generation needs mpv with VapourSynth and a small patch that stops mpv from holding every
frame back before the filter. Press **Set up frame generation** in the panel: a terminal opens,
asks before installing packages (`vapoursynth`, `vapoursynth-plugin-mvtools`, build tools) and
builds mpv 0.41.0 into `~/.local/opt/console-capture/mpv`. Your system mpv is not touched.

It is made for 30 fps games in a 60 Hz signal. On my machine (32 threads) 30 to 60 fps takes about
21 ms of CPU per game frame and 30 to 120 fps about 29 ms, both inside the 33 ms a game frame
lasts; `tests/bench-framegen.py` measures yours. Very fast camera pans can show seams between the
strips the frame is computed in.

## Keys in the window

`f` full screen, `Esc` window, `r` reconnect picture and sound, `u` next sharpener, `a` anti-aliasing,
`g` frame generation, `m` sound on or off, `i` statistics, `q` quit.

## Settings

The panel covers the everyday ones. Everything is in `~/.config/console-capture/settings.json`:

```json
{
  "upscaler": "fsr",
  "antialias": true,
  "framegen": false,
  "framegenTarget": 60,
  "fullscreen": false,
  "monitor": "DP-3",
  "autoOpen": false,
  "pauseUnits": ["my-gpu-job.service"],
  "lagGuard": true
}
```

`monitor` opens the window on one screen (names from `hyprctl monitors`). `pauseUnits` takes
systemd user units, frozen with `systemctl --user freeze` while you play.

## When something is off

- **Black picture or NO SIGNAL:** HDCP, see above.
- **The card is gone after replugging:** unplug USB and HDMI for 30 seconds and plug the card
  directly into a port on the computer, not a hub.
- **The picture lags more and more:** something else is using the GPU. The lag guard reconnects;
  list the job in `pauseUnits` to have it paused while you play.
- **No sound in Discord:** share the window with audio; the stream is called Console.

## How it works

`bin/console-capture` is the one helper: `status` (JSON for the panel), `play`, `open`, `quit`,
`reconnect`, `set`, `snapshot`. It finds cards in sysfs and udev, reads modes with `v4l2-ctl`,
pairs the sound input through the card's USB device and runs mpv with `mpv/console.lua` (keys,
live settings) and `mpv/lagguard.lua`. Frame generation is `framegen/framegen.vpy`. The panel is
`BarWidget.qml` and `Panel.qml`, strings in `i18n/`.

```sh
python3 -I -m unittest discover -s tests   # engine and catalog tests, no hardware needed
```

## Remove

```sh
omarchy plugin remove io.github.marselnenaj.console-capture
rm -rf ~/.config/console-capture ~/.local/opt/console-capture ~/.cache/console-capture
rm -f ~/.local/share/applications/console-capture.desktop
```

## Licence

MIT. Shaders and the mpv patch keep their own licences, see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Console is not affiliated with Sony, Microsoft,
Nintendo, Valve or Elgato.
