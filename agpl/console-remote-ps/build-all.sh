#!/usr/bin/env bash
# Build console-remote-ps from scratch. Usage: build-all.sh [WORK_DIR] [INSTALL_DIR]
#   WORK_DIR     where chiaki-ng is cloned and built (default: this directory)
#   INSTALL_DIR  where the program goes (default: WORK_DIR)
# Needs: git cmake ninja cc pkg-config python-protobuf protobuf, and the libraries
#   ffmpeg sdl2 (or sdl2-compat) opus openssl json-c miniupnpc curl libevent
# Only libchiaki is built (no GUI, no CLI, no tests): about 70 files, well under a minute.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$HERE}; DEST=${2:-$WORK}
COMMIT=43728af2e639fecb8a7af1cd68c29820a40de973
SUBMODULES=(third-party/nanopb third-party/jerasure third-party/gf-complete)
fail() { echo "$*" >&2; exit 1; }
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || fail "not a full commit SHA: $COMMIT"
[ -n "$WORK" ] || fail "no work directory"
mkdir -p "$WORK" "$DEST"
# Every build starts from a fresh checkout of the pinned commit. A source tree or build
# directory left from an earlier run is never reused, so nothing but the pinned revision
# and its pinned submodules is ever compiled.
rm -rf -- "$WORK/chiaki-ng" "$WORK/build-chiaki"
src="$WORK/chiaki-ng"
git init -q "$src"
git -C "$src" remote add origin https://github.com/streetpea/chiaki-ng
git -C "$src" fetch -q --depth 1 origin "$COMMIT"
git -C "$src" checkout -q --detach "$COMMIT"
[ "$(git -C "$src" rev-parse HEAD)" = "$COMMIT" ] || fail "chiaki-ng is not at the pinned commit"
git -C "$src" submodule update -q --init --depth 1 "${SUBMODULES[@]}"
for sub in "${SUBMODULES[@]}"; do
  # The commit the pinned chiaki-ng revision records for this submodule.
  want=$(git -C "$src" ls-tree "$COMMIT" -- "$sub" | awk '$2 == "commit" { print $3 }')
  have=$(git -C "$src/$sub" rev-parse HEAD 2>/dev/null || true)
  [[ "$want" =~ ^[0-9a-f]{40}$ ]] && [ "$have" = "$want" ] || fail "$sub is not at the commit chiaki-ng $COMMIT pins"
  [ -z "$(git -C "$src/$sub" status --porcelain)" ] || fail "$sub has changes"
done
[ -z "$(git -C "$src" status --porcelain --ignore-submodules=none)" ] || fail "chiaki-ng has changes"
# Our changes to libchiaki (AGPL, as the rest): a larger stream socket buffer.
for p in "$HERE"/libchiaki-*.patch; do
  [ -e "$p" ] || continue
  git -C "$src" apply --check "$p" 2>/dev/null || fail "$(basename "$p") does not apply"
  git -C "$src" apply "$p"
done
cmake -Wno-dev -G Ninja -S "$WORK/chiaki-ng" -B "$WORK/build-chiaki" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
  -DCMAKE_C_FLAGS="-fstack-protector-strong -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3" \
  -DCHIAKI_ENABLE_TESTS=OFF -DCHIAKI_ENABLE_CLI=OFF -DCHIAKI_ENABLE_GUI=OFF -DCHIAKI_ENABLE_SETSU=OFF \
  -DCHIAKI_ENABLE_STEAMDECK_NATIVE=OFF -DCHIAKI_ENABLE_FFMPEG_DECODER=OFF -DCHIAKI_ENABLE_PI_DECODER=OFF \
  -DCHIAKI_ENABLE_SPEEX=OFF -DCHIAKI_ENABLE_STEAM_SHORTCUT=OFF -DCHIAKI_USE_SYSTEM_CURL=ON > "$WORK/cmake.log" 2>&1
ninja -C "$WORK/build-chiaki" > "$WORK/ninja.log" 2>&1
B="$WORK/build-chiaki"
read -ra pkg_flags <<<"$(pkg-config --cflags --libs libavformat libavcodec libavutil sdl2 opus openssl json-c miniupnpc libcurl libevent libevent_pthreads)"
cc -O2 -Wall -Wextra -Wno-unused-parameter \
  -fstack-protector-strong -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fPIE -pie \
  -Wl,-z,relro,-z,now,-z,noexecstack \
  -o "$DEST/console-remote-ps" "$HERE/console-remote-ps.c" \
  -I"$WORK/chiaki-ng/lib/include" -I"$B/lib/include" \
  "$B/lib/libchiaki.a" "$B/third-party/libjerasure.a" "$B/third-party/libgf_complete.a" "$B/third-party/nanopb/libprotobuf-nanopb.a" \
  "${pkg_flags[@]}" -lpthread -lm
echo "built $DEST/console-remote-ps (libchiaki of chiaki-ng $COMMIT)"
