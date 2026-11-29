#!/usr/bin/env bash
# Build console-remote-ps from scratch. Usage: build-all.sh [WORK_DIR] [INSTALL_DIR]
#   WORK_DIR     where chiaki-ng is cloned and built (default: this directory)
#   INSTALL_DIR  where the program goes (default: WORK_DIR)
# Needs: git cmake ninja cc pkg-config python-protobuf protobuf, and the libraries
#   ffmpeg sdl2 (or sdl2-compat) opus openssl json-c miniupnpc curl libevent
# Only libchiaki is built (no GUI, no CLI, no tests): about 70 files, well under a minute.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$HERE}; DEST=${2:-$WORK}
COMMIT=43728af2e639fecb8a7af1cd68c29820a40de973
mkdir -p "$WORK" "$DEST"
if [ ! -d "$WORK/chiaki-ng/.git" ]; then
  git init -q "$WORK/chiaki-ng"
  git -C "$WORK/chiaki-ng" remote add origin https://github.com/streetpea/chiaki-ng
  [[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo "not a full commit SHA: $COMMIT"; exit 1; }
  git -C "$WORK/chiaki-ng" fetch -q --depth 1 origin "$COMMIT"
  git -C "$WORK/chiaki-ng" checkout -q --detach "$COMMIT"
  [ "$(git -C "$WORK/chiaki-ng" rev-parse HEAD)" = "$COMMIT" ] || { echo "chiaki-ng is not at the pinned commit"; exit 1; }
  git -C "$WORK/chiaki-ng" submodule update -q --init --depth 1 third-party/nanopb third-party/jerasure third-party/gf-complete
fi
# Our changes to libchiaki (AGPL, as the rest): a larger stream socket buffer.
for p in "$HERE"/libchiaki-*.patch; do
  [ -e "$p" ] || continue
  if git -C "$WORK/chiaki-ng" apply --check "$p" 2>/dev/null; then git -C "$WORK/chiaki-ng" apply "$p"
  elif ! git -C "$WORK/chiaki-ng" apply --reverse --check "$p" 2>/dev/null; then echo "$(basename "$p") does not apply"; exit 1; fi
done
cmake -Wno-dev -G Ninja -S "$WORK/chiaki-ng" -B "$WORK/build-chiaki" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
  -DCHIAKI_ENABLE_TESTS=OFF -DCHIAKI_ENABLE_CLI=OFF -DCHIAKI_ENABLE_GUI=OFF -DCHIAKI_ENABLE_SETSU=OFF \
  -DCHIAKI_ENABLE_STEAMDECK_NATIVE=OFF -DCHIAKI_ENABLE_FFMPEG_DECODER=OFF -DCHIAKI_ENABLE_PI_DECODER=OFF \
  -DCHIAKI_ENABLE_SPEEX=OFF -DCHIAKI_ENABLE_STEAM_SHORTCUT=OFF -DCHIAKI_USE_SYSTEM_CURL=ON > "$WORK/cmake.log" 2>&1
ninja -C "$WORK/build-chiaki" > "$WORK/ninja.log" 2>&1
B="$WORK/build-chiaki"
cc -O2 -Wall -Wextra -Wno-unused-parameter -o "$DEST/console-remote-ps" "$HERE/console-remote-ps.c" \
  -I"$WORK/chiaki-ng/lib/include" -I"$B/lib/include" \
  "$B/lib/libchiaki.a" "$B/third-party/libjerasure.a" "$B/third-party/libgf_complete.a" "$B/third-party/nanopb/libprotobuf-nanopb.a" \
  $(pkg-config --cflags --libs libavformat libavcodec libavutil sdl2 opus openssl json-c miniupnpc libcurl libevent libevent_pthreads) -lpthread -lm
echo "built $DEST/console-remote-ps (libchiaki of chiaki-ng $COMMIT)"
