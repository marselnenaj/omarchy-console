# Console for Omarchy

Your PlayStation, Xbox or Switch in a window on your Omarchy desktop. Plug the console into a USB
capture card, press **Play** in the bar and play next to your other windows, with the game's sound,
about 20 ms behind the console. No more switching the monitor's input.

<p align="center">
  <img src="preview.png" width="380" alt="The Console panel in the Omarchy bar before playing: the PS5 drawn next to the Cam Link and a 4K screen, Play, upscaling, anti-aliasing and frame generation, and links to Settings, Remote Play and Keys">
  &nbsp;
  <img src="screenshots/panel-playing.png" width="380" alt="The panel while playing: the live picture with 14 ms delay and 59.94 fps, Show window, Record, Save 30 s and Quit, then upscaling, anti-aliasing and frame generation">
</p>

- **Plug in and play.** Console finds the card, its best mode and its sound by itself.
- **Sharper than the card.** Most cards pass 1080p; Console upscales it to your 1440p or 4K screen.
- **Smoother than the game.** Frame generation turns 30 fps games into 60.
- **Made for Omarchy.** A bar icon, a panel in the theme's colours, 50 languages, no settings files
  to touch.

[Install](#install) · [Your console](#your-console-and-card) · [Delay](#how-much-delay) ·
[Frame generation](#frame-generation) · [DLSS 5](#dlss-5-on-nvidia) · [Remote Play](#remote-play-without-a-capture-card) · [HDR](#hdr) · [Settings](#settings) ·
[Troubleshooting](#when-something-is-off) · [Questions](#questions)

## Install

```sh
omarchy plugin add https://github.com/marselnenaj/omarchy-console --enable
```

1. Plug the capture card into a USB 3 port (usually blue) and the console into the card.
2. Click the controller icon in the bar and press **Play**. The picture opens in a window; `f`
   makes it full screen.
3. In the panel, say what is plugged in and pick upscaling and frame generation.

A middle click on the icon plays straight away, or brings the window to the front.

Needs `mpv`, `v4l-utils` and PipeWire's `pactl`, `parec` and `pacat`, all part of a standard
Omarchy install. Frame generation needs a one-time build, see [below](#frame-generation).

## What it does

<p align="center"><img src="screenshots/game-window.jpg" width="800" alt="The game window with its controls shown after a mouse move: the console's name, delay, frame rate and upscaler at the top, recording time on the right, and a control bar for full screen, upscaling, frame generation, recording, saving the last 30 seconds, sound, the menu and quit"></p>

| | |
| --- | --- |
| **Finds everything** | Picks the capture card (webcams and virtual cameras are left out), its best mode and the card's own sound input. A card that takes 4K at 60 fps plays 4K60; one that takes 4K only at 30 fps plays 1080p60 and Console upscales it. Every mode the card offers can also be picked in the panel. With several cards you pick one; the choice survives replugging. |
| **Low delay** | mpv reads straight from the card, nothing is buffered. See [How much delay](#how-much-delay). |
| **Upscaling** | ArtCNN (an AI upscaler), ArtCNN+ (sharper, about 13 ms of GPU per frame), FSR (fast and clean) or off, with an anti-aliasing pass before it. |
| **Frame generation** | In-between frames for 30 fps games, from motion vectors on the CPU or from RIFE, a neural network on the GPU. |
| **DLSS 5 on NVIDIA** | With an RTX card and the DLSSNR helper, DLSS 5 neural rendering on the console picture. |
| **Recording** | Record button and "save the last 30 seconds" in the panel (or `Ctrl+r` and `s` in the window): the game picture with only the game's sound, into `~/Videos/Console`. |
| **Sound** | Plays as a normal audio client, so Discord and other screen sharing pick it up. |
| **Lag guard** | When the GPU falls behind and frames back up, Console switches to a lighter upscaler and, if needed, reconnects. |
| **Quiet background jobs** | GPU-heavy user services you name are frozen while you play and resumed afterwards. |
| **Controls in the game window** | Move the mouse for a control bar, press `Tab` for a quick menu with every setting and the game's volume. Nothing covers the game while you play. |
| **The panel** | The live picture with its delay and frame rate while you play; the console, card and screen drawn with what Console found while you do not; every setting and every key. |

Everything runs on your machine. Console opens no network connections; only the optional frame
generation setup downloads source code.

## Keys in the window

| Key | | Key | |
| --- | --- | --- | --- |
| `f` | full screen | `Esc` | back to a window |
| `r` | reconnect picture and sound | `u` | next upscaler |
| `a` | anti-aliasing on or off | `g` | frame generation on or off |
| `m` | sound on or off | `i` / `I` | statistics once / always |
| `Ctrl+r` | record, again to stop | `s` | save the last 30 seconds |
| `Tab` | quick menu | `?` | all keys |
| `9` / `0` | game volume down, up | | |
| `q` | quit | double click | full screen |

Move the mouse and the window shows a status line (delay, frame rate, upscaler, recording time)
and a control bar for two seconds; otherwise nothing covers the game. `Tab` opens a quick menu with
every setting and the game's volume, `?` lists all keys, and saved clips show a short notice.

<p align="center">
  <img src="screenshots/quick-menu.jpg" width="400" alt="The quick menu on Tab: upscaling, anti-aliasing, frame generation with its method, the game's volume, recording and keeping the last 30 seconds">
  &nbsp;
  <img src="screenshots/keys.jpg" width="400" alt="All keys on ?, with a notice in the corner that the last 30 seconds were saved to Videos/Console">
</p>

<sub>The game picture in these images is a stand-in photo: "Caliente Mountain Road at Sunset" by the
Bureau of Land Management California, public domain, via Wikimedia Commons.</sub>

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
| Plain, FSR upscaling | 11 ms inside the player, about 21 ms measured from outside |
| Frame generation, motion vectors | about 52 ms |
| Frame generation, RIFE | about 60 ms |

For reference: a 30 fps game shows each frame for 33 ms, a 60 Hz screen refreshes every 17 ms.

## Frame generation

Frame generation makes in-between frames for 30 fps games, so they move at 60 fps (or 120 on a
120 Hz screen). The game itself still runs at 30, so it does not react faster; it looks smoother.
Two ways, picked in the panel:

| | How | Strong at | Weak at |
| --- | --- | --- | --- |
| **Motion vectors** | MVTools on the CPU, about 16 ms per game frame | Sharp in-between frames, the lowest delay (about 52 ms) | Very fast pans are found, but a few odd blocks can show at the seam in the middle of the picture |
| **RIFE** | A neural network on the GPU, through Vulkan (AMD, NVIDIA, Intel) | The cleanest motion, also on the fastest pans | About 60 ms delay, in-between frames slightly softer (made at 40 % size), 60 fps only; ArtCNN+ is switched to ArtCNN while it runs |

Measured live with a PlayStation 5 on a Radeon RX 6800: both hold 59.94 fps with no dropped frames.

Both need mpv with VapourSynth plus a small patch that stops mpv from holding every frame back
before the filter. In the panel press **Set up frame generation**: a terminal opens, asks before
installing packages (`vapoursynth`, `vapoursynth-plugin-mvtools`, build tools), builds mpv 0.42.0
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

**DLSS 5** then appears under Upscale in the panel. Console starts its player with the layer on
(`VKLayer_DLSS5=1`) and leaves its own upscaling off.

I have an AMD card and could not test this path. DLSSNR is experimental and not certified by
NVIDIA; reports are welcome. On AMD and Intel cards, ArtCNN (AI upscaling) and RIFE (AI frame
generation) are the equivalents that run everywhere.

## Remote Play, without a capture card

No card? Console plays your console over the network instead. With no card plugged in, the
panel shows your linked console with **Play**; with a card, open **Remote Play** at the bottom of
the panel.

<p align="center">
  <img src="screenshots/panel-remote.png" width="380" alt="The panel without a capture card: the linked PS5 drawn large, on and ready, a Play button, and Xbox below with Install">
  &nbsp;
  <img src="screenshots/remote-play.png" width="380" alt="The Remote Play page: a PS5 found on this network but not linked yet, with three steps and a Link button, and an Xbox ready to play or to open Cloud Gaming">
</p>

- **PlayStation 5 and 4**, in the same Console window as a capture card: overlay, keys, full
  screen, upscaling, anti-aliasing, frame generation and recording all work. Press **Install**
  (it builds the Remote Play part once, from chiaki-ng's library), then **Link**: the panel walks
  you through it. Turn on Remote Play on the
  console, sign in to PlayStation Network once (skipped when chiaki-ng already knows your
  account), choose Link Device and type its 8-digit code into the panel. After that **Play**
  wakes the console from rest mode and streams it. Turn your controller on connected to this
  computer (USB, or Bluetooth paired with it), not to the console: a controller that connects
  to the PS5 makes it end Remote Play.
- **Xbox Series X|S and One** through [Greenlight](https://github.com/unknownskl/greenlight).
  **Play** opens it on your consoles; the first time, sign in with your Microsoft account.
- **Xbox Cloud Gaming**: Game Pass games with no console at all, from the same app.

The stream is 1080p at 60 fps (the PS5's own Remote Play maximum; it refuses 1440p and 2160p).
The bitrate is picked before each start from the path to the console: 100 Mbit/s over a cable,
10 to 30 over Wi-Fi depending on how even it is, 30 through Tailscale. Set `remoteBitrate` to a
number to fix it. When the link drops, the window connects again by itself, and a PS5 still
busy with the last stream is retried until it is free. When the PS5 asks for its user's login passcode, type it into the window; with
`R` it is remembered for this user only (`~/.config/console-capture/ps5-passcode`, readable by
nobody else), and Settings can forget it.

Console installs the Xbox client for you, as a fixed release checked against its SHA-256, into
`~/.local/opt/console-capture/remote`; a chiaki-ng or Greenlight you installed yourself is used
as is. Over the network the picture is about 40 to 80 ms behind, depending on your network (a
cable helps); with a capture card it is about 20 ms. Upscaling, frame generation and recording
belong to the capture card player.

### Away from home, with Tailscale

The PlayStation cannot run Tailscale itself, but a device that stays at home (a Raspberry Pi, a
home server) can make it reachable in your tailnet. Share only the console, not your home
network, and only its Remote Play ports:

1. **Give the console a fixed address** in your router (a DHCP reservation), for example
   `192.168.1.25`.
2. **On the device at home**, share that one address (a /32 route) and approve it in the
   Tailscale admin console:

   ```sh
   sudo tailscale set --advertise-routes=192.168.1.25/32
   ```

3. **Allow only your devices, only Remote Play**, in the tailnet policy file:

   ```json
   "grants": [
     {
       "src": ["autogroup:member"],
       "dst": ["192.168.1.25/32"],
       "ip": ["tcp:9295", "udp:9295-9304", "udp:987"]
     }
   ]
   ```

   Narrow `src` to yourself (your login or a group) if others share the tailnet.
4. **On the computer you take with you**, accept the route:

   ```sh
   sudo tailscale set --accept-routes
   ```

   Leave it off on computers that stay at home: Linux would send the stream the long way
   through the device at home. For a laptop that is sometimes at home and sometimes away, set
   `"autoRoutes": true` in Console's settings: before each start Console asks the console over
   the local network and turns "accept routes" off at home and on away (this needs
   `sudo tailscale set --operator=$USER` once). Leave it off if you reach other networks
   through Tailscale routes from home.

Console then reaches the console by its home address (it remembers it from home), wakes it and
streams it; the panel shows "via Tailscale". Expect more delay than at home, and look for a direct
Tailscale connection (`tailscale ping` the device at home) rather than a relay.

## HDR

Turn on **HDR** in the panel. What you get depends on the card:

- **The card sends HDR** (10-bit P010, such as the Elgato 4K X or 4K S): Console plays it as HDR10
  (BT.2020, PQ). Frame generation is off while the picture is HDR. I have not had such a card yet,
  so please report how it goes.
- **The card sends SDR** (the Cam Link 4K and most cards): Console expands the picture to HDR,
  like Auto HDR on Windows.

Your desktop stays SDR: only while you play, Console switches the player's screen to HDR
(10 bits, Hyprland's `cm = "hdr"`) and puts it back exactly as it was when you quit. Monitor
daemons that would undo the switch (hyprmoncfg, kanshi, shikane) are paused for that time. The
screen needs HDR10 support; on an SDR screen leave HDR off.

## Settings

The panel covers the everyday ones. All of them live in `~/.config/console-capture/settings.json`:

| Key | Values | |
| --- | --- | --- |
| `mode` | `""` for auto, or like `"3840x2160@59.94:NV12"` | the card's mode |
| `upscaler` | `artcnn`, `artcnn-strong`, `fsr`, `dlss`, `off` | upscaling to your screen |
| `antialias` | `smaa`, `fxaa`, `off` | anti-aliasing before upscaling: SMAA keeps edges and text sharp, FXAA is softer |
| `framegen` | `true`, `false` | frame generation |
| `framegenMethod` | `mvtools`, `rife` | how in-between frames are made |
| `framegenTarget` | `60`, `120` | frames per second it makes |
| `fullscreen` | `true`, `false` | remembered from the last session |
| `monitor` | a name from `hyprctl monitors` | open on this screen |
| `autoOpen` | `true`, `false` | open when the card is plugged in |
| `pauseUnits` | `["my-gpu-job.service"]` | user services frozen while you play |
| `lagGuard` | `true`, `false` | clear backed-up frames by itself |
| `replay` | `true`, `false` | keep the last 30 seconds while playing |
| `hdr` | `true`, `false` | HDR10 from the card, or SDR expanded to HDR |
| `captureCard` | `auto`, `on`, `off` | `off` hides the capture card parts for Remote Play only; `auto` hides them until a card has been plugged in once |
| `remoteBitrate` | `"auto"`, or `2` to `100` | Remote Play bitrate in Mbit/s |
| `autoRoutes` | `true`, `false` | switch Tailscale "accept routes" by itself, see [Away from home](#away-from-home-with-tailscale) |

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

**HDR?** Yes, with the **HDR** switch in the panel, see [HDR](#hdr).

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

**Does it work without a capture card, over Remote Play?** Yes, see
[Remote Play](#remote-play-without-a-capture-card). It is about 40 to 80 ms behind instead of 20.

**Why mpv?** It reads the card directly, has a low-latency mode, runs shaders on the GPU and can
run VapourSynth filters, which is everything this needs.

## How it works

<p align="center"><img src="screenshots/how-it-works.png" width="900" alt="How it works: the console sends 1080p60 over HDMI to the capture card, which goes over USB 3 to the Console player (mpv on the GPU). The player reads the card with no frame held back, optionally generates frames (about 50 ms in all, with RIFE 60) and upscales 1080p to 4K (FSR 0.7 ms, ArtCNN+ 13 ms a frame) for a 4K 60 Hz screen. The card's sound goes to a Console audio stream that Discord and screen sharing hear, then to speakers. gpu-screen-recorder records the window with the card's sound, or keeps the last 30 seconds, into ~/Videos/Console."></p>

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

## Support

Console is free. If it saves you an input switch every evening,
[sponsoring me on GitHub](https://github.com/sponsors/marselnenaj) helps me keep improving it.

## Licence

Console is MIT (`LICENSE`). One part is not: `agpl/psregist.py`, which links a PlayStation, is a
port of chiaki-ng's code and AGPL-3.0-only (`LICENSES/AGPL-3.0.txt`); Console runs it as a
separate program.

MIT. Shaders, the mpv patch and the optional RIFE build keep their own licences, see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Console is not affiliated with Sony, Microsoft,
Nintendo, Valve, NVIDIA or Elgato; their product names only say what it works with.
