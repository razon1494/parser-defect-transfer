#!/usr/bin/env bash
# Clone and build each target under AddressSanitizer + UndefinedBehaviorSanitizer.
#
# Flags, and why:
#   -fsanitize=address,undefined   memory safety + UB
#   -fno-sanitize-recover=all      UBSan aborts instead of print-and-continue;
#                                  without it a UB finding prints "runtime
#                                  error:" and still exits 0, scoring clean
#   -fno-omit-frame-pointer        keep stacks walkable for crash dedup
#   -g                             symbolize frames so signatures are stable
#   -O1                            close to how these ship, still debuggable
#
# Commits are NOT hardcoded. Each clone records the SHA it resolved to into
# targets/<id>.sha, which is what makes a run reproducible -- a guessed SHA
# that does not exist is worse than a recorded one that does.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
SRC="${ROOT}/targets"
OUT="${ROOT}/build"
DRV="${HERE}/drivers"

mkdir -p "$SRC" "$OUT"

CFLAGS="-std=c11 -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"
CXXFLAGS="-std=c++11 -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"

clone() {  # clone <id> <url>
  local id="$1" url="$2"
  if [ ! -d "${SRC}/${id}/.git" ]; then
    git clone --quiet --depth 1 "$url" "${SRC}/${id}" || { echo "  ${id}: CLONE FAILED"; return 1; }
  fi
  git -C "${SRC}/${id}" rev-parse HEAD > "${SRC}/${id}.sha"
  return 0
}

build() {  # build <id> <ok-message>
  if [ -x "${OUT}/${1}" ]; then
    echo "  ${1}: built  $(cut -c1-9 < "${SRC}/${1}.sha")"
  else
    echo "  ${1}: BUILD FAILED"
  fi
}

echo "building targets with ASan+UBSan"

if clone parson https://github.com/kgabis/parson.git; then
  gcc $CFLAGS -I"${SRC}/parson" -o "${OUT}/parson" \
      "${DRV}/drv_parson.c" "${SRC}/parson/parson.c" -I"${DRV}" 2>"${OUT}/parson.log"
  build parson
fi

if clone cjson https://github.com/DaveGamble/cJSON.git; then
  gcc $CFLAGS -I"${SRC}/cjson" -o "${OUT}/cjson" \
      "${DRV}/drv_cjson.c" "${SRC}/cjson/cJSON.c" -I"${DRV}" -lm 2>"${OUT}/cjson.log"
  build cjson
fi

if clone jsmn https://github.com/zserge/jsmn.git; then
  gcc $CFLAGS -I"${SRC}/jsmn" -o "${OUT}/jsmn" \
      "${DRV}/drv_jsmn.c" -I"${DRV}" 2>"${OUT}/jsmn.log"
  build jsmn
fi

if clone tomlc99 https://github.com/cktan/tomlc99.git; then
  gcc $CFLAGS -I"${SRC}/tomlc99" -o "${OUT}/tomlc99" \
      "${DRV}/drv_tomlc99.c" "${SRC}/tomlc99/toml.c" -I"${DRV}" 2>"${OUT}/tomlc99.log"
  build tomlc99
fi

if clone inih https://github.com/benhoyt/inih.git; then
  gcc $CFLAGS -I"${SRC}/inih" -o "${OUT}/inih" \
      "${DRV}/drv_inih.c" "${SRC}/inih/ini.c" -I"${DRV}" 2>"${OUT}/inih.log"
  build inih
fi

if clone tinyxml2 https://github.com/leethomason/tinyxml2.git; then
  g++ $CXXFLAGS -I"${SRC}/tinyxml2" -o "${OUT}/tinyxml2" \
      "${DRV}/drv_tinyxml2.cpp" "${SRC}/tinyxml2/tinyxml2.cpp" -I"${DRV}" 2>"${OUT}/tinyxml2.log"
  build tinyxml2
fi

echo
echo "binaries:"; ls -1 "${OUT}" 2>/dev/null | grep -v '\.log$' | sed 's/^/  /'
