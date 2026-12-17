# Changelog

## 0.2.6 — 2026-12-17

- Gate `CONSOLE_REMOTE_AUDIO_CMD` behind test-only compile flag and harden `console-remote-ps` C build (`-fstack-protector-strong`, `_FORTIFY_SOURCE=3`, PIE, RELRO, `explicit_bzero`, allocation checks).
- Make `Chiaki.conf` writes atomic with mode `0600`, fix `player.py` i18n formatting and `screenhdr.py` Lua escaping.
- Harden invite host validation, Bluetooth HID verification, PIN scrubbing, and CI checks.

## 0.2.5 (2026-12-16)

- Harden `bin/console-capture-framegen-setup` to match `agpl/console-remote-ps/build-all.sh`: always start from a fresh checkout (never reuse a cached source tree), verify clean working trees and recursive submodule pins against `git ls-tree`, check patches with `git apply --check`, and quote package arrays with `--` terminators.
- Enforce HTTPS and hard response-size limits in `lib/consolecap/remote.py` (512 MiB cap, cleanup of partial downloads on any error, close log FD in parent) and `agpl/psregist.py` (1 MiB JSON cap, proper URL encoding for OAuth token exchange and token-info lookups).
- Scrub the 8-digit PlayStation link PIN from `Panel.qml` on submit, navigation away, and panel close.
- Improve Omarchy 4.6 bar & theme fidelity: adapt idle bar icon to `bar.barForeground` for transparent bars, use `Style.bar.*` / `Style.space()` tokens and RTL-aware dot placement in `BarWidget.qml`, throttle/pause polling while `underFullscreen`, and use `Commons.Color.popups.text` + alpha-dimmed captions in `Panel.qml` for light and dark themes.
- Add regression tests for setup pinning, bounded HTTPS downloads, PIN scrubbing, and QML static safety, and lint all three shell scripts in CI.

## 0.2.4 (2026-12-16)

- Qualify all remaining `Commons.Color` references in `BarWidget.qml` for Qt 6.12 / Omarchy 4.5+ compatibility and fix `Commons.Color.warning` and boolean `visible` bindings in `Panel.qml`.
- Adapt the bar widget's playing indicator to vertical bars (`root.vertical`, `root.barSize`) and set `barWidget.defaultSection` explicitly to `centerEnd`.
- Force `Text.PlainText` on dynamic display labels in `ConnectionScene.qml` and respect `Style.duration()` in pulsing animations when animations are disabled.

## 0.2.3 (2026-12-05)

- Remote Play setup builds from a fresh checkout every time: the chiaki-ng source and build
  directories from an earlier run are deleted first, the pinned commit is fetched and checked,
  and each submodule must be at the commit that revision records. A cached tree that differs
  from the pins is never compiled.

## 0.2.2 (2026-11-30)

- Chiaki.conf, its backup and every file with Remote Play keys are written 0600 through a
  fresh temporary file, whatever mode the old file or the umask had; Console also narrows an
  existing Chiaki.conf that an earlier version left readable by others.
- The PS5's link code, the login passcode and the PSN sign-in address travel over stdin,
  never as process arguments.
- Remote Play and the recorder find processes by their executable and signal only after
  checking owner, executable and start time again; Stop ends only the client Console started.

## 0.2.1 (2026-11-29)

- Runtime files (sockets, locks, logs, small state) stay in a private directory:
  without `XDG_RUNTIME_DIR` Console uses `~/.cache/console-capture/run` instead of
  `/tmp`, and refuses a directory that is a symlink or belongs to someone else.
- Recording and replay check that the saved process is still the same
  gpu-screen-recorder (owner, executable, start time) before every signal, so a
  reused PID never gets one.

## 0.2.0 (2026-11-29)

- PlayStation Remote Play in the Console window (a bridge on chiaki-ng's library,
  AGPL, built by Install): the window's overlay, keys, upscaling, frame generation
  and recording work as with a capture card; 1080p60; the login passcode is typed
  into the window and can be remembered; clips record only the game's sound.
- Remote Play over Wi-Fi and Tailscale holds up: the bitrate is picked from the
  path to the console (cable 100, Wi-Fi 10 to 30 by its jitter, Tailscale 30), a
  4 MB stream socket buffer and a memory queue to the player stop packet loss, a
  latency guard drops a backlog until the next key frame instead of falling
  behind, the window reconnects by itself after a drop, and a PS5 still busy with
  the last stream is retried until it is free.
- Remote only mode: without a capture card the panel shows the PS5 as its picture
  and hides the card parts (`captureCard` auto, on or off). The panel fits smaller
  laptop screens and closes when the game window opens.
- Laptops with ARM big.LITTLE CPUs (Apple Silicon under Asahi): the player runs on
  the performance cores with two decoder threads.
- Optional `autoRoutes`: a laptop takes the direct way at home and Tailscale away.
- Remote Play without a capture card: PlayStation 5 and 4 through chiaki-ng, Xbox
  and Xbox Cloud Gaming through Greenlight, installed by Console (pinned releases,
  SHA-256 checked), with a guided link in the panel and wake from rest mode.
- Anti-aliasing is a choice now: SMAA (new default, sharp edges and text), FXAA
  (softer) or off. Settings from 0.1 move over by themselves.
- Frame generation: motion vectors search with 32 px blocks (far fewer artifacts on
  shelves, grids and other repeating patterns, and faster), and a guard shows the
  real frame again where motion cannot be followed. It switches inside the running
  window, and the player gets CPU priority over background jobs.
- HDR switch: real HDR10 from cards that send 10-bit P010, otherwise the SDR
  picture expanded to HDR (inverse tone mapping). The player's screen switches to
  HDR only while playing and back afterwards (monitor daemons paused meanwhile).

## 0.1.0 (2026-11-28)

First release.

- Finds the capture card by itself (any UVC card, webcams and virtual cameras
  left out), picks its best mode (60 fps first, then resolution) and pairs it
  with the card's own audio input.
- Low-latency player on mpv: about 11 to 25 ms from the card to the screen,
  measured on an Elgato Cam Link 4K.
- Sharpening to the screen's resolution: ArtCNN, ArtCNN+, FSR or off, and an
  FXAA pass before it.
- Frame generation for 30 fps games, to 60 or 120 fps, with motion vectors on
  the CPU or RIFE on the GPU, and an optional one-time build of what it needs.
- DLSS 5 neural rendering on NVIDIA RTX cards through the DLSSNR layer
  (experimental, untested by the author).
- Frame generation setup builds mpv 0.42.0 (and libplacebo 7.387.0 where the
  system's is older), every source pinned to its commit.
- Lag guard and a live filter in the bundled mpv patch: frames that back up after
  a stall are dropped, so the delay comes back within a second.
- Pauses chosen user services while playing (`pauseUnits`).
- Recording and a 30 second replay buffer through gpu-screen-recorder, with
  the card's own sound.
- Live video of the game in the panel, copied by the compositor on the GPU.
- Every mode the card offers can be picked; auto prefers 60 fps.
- Sound as a normal audio client, so Discord and other screen sharing pick it up.
- Bar icon and panel with the live picture, its delay, frame rate and all
  settings; 50 languages.
