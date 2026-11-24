#!/bin/sh
# Build the same restricted Opus/PCM toolchain for local ASR evaluation on each host.
set -eu

usage='usage: build_asr_decoder.sh FFMPEG_TAR_XZ OPUS_TAR_GZ NEW_BUILD_DIR'
ffmpeg_input=${1:?$usage}
opus_input=${2:?$usage}
target=${3:?$usage}

pinned_archive() {
    archive=$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")
    if command -v sha256sum >/dev/null 2>&1; then
        checksum=$(sha256sum "$archive")
    else
        checksum=$(shasum -a 256 "$archive")
    fi
    if [ "${checksum%% *}" != "$2" ]; then
        printf '%s\n' 'Source checksum differs from the pinned release.' >&2
        exit 2
    fi
    printf '%s\n' "$archive"
}

ffmpeg_archive=$(pinned_archive "$ffmpeg_input" 8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e)
opus_archive=$(pinned_archive "$opus_input" 6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1)
jobs=${ASR_DECODER_BUILD_JOBS:-2}

mkdir "$target"
cd "$target"
build_dir=$(pwd -P)
mkdir opus ffmpeg
tar -xf "$opus_archive" -C opus --strip-components=1
cd opus
./configure \
    --prefix="$build_dir/opus-install" --disable-shared --enable-static \
    --enable-fixed-point --disable-asm --disable-intrinsics --disable-rtcd \
    --disable-extra-programs --disable-doc \
    CFLAGS='-O2 -fwrapv -ffp-contract=off -fno-fast-math'
make -j "$jobs" install

cd "$build_dir/ffmpeg"
tar -xf "$ffmpeg_archive" --strip-components=1
PKG_CONFIG_LIBDIR="$build_dir/opus-install/lib/pkgconfig" ./configure \
    --disable-everything --disable-autodetect --disable-network \
    --disable-asm --disable-runtime-cpudetect --disable-debug --disable-doc \
    --disable-ffplay --disable-avdevice --disable-swscale \
    --enable-pthreads --enable-ffmpeg --enable-ffprobe \
    --enable-protocol=file,pipe --enable-demuxer=ogg,wav --enable-muxer=pcm_s16le,wav \
    --enable-libopus --pkg-config-flags=--static \
    --enable-decoder=libopus,pcm_s16le --enable-encoder=pcm_s16le \
    --enable-filter=aresample,aformat,anull,abuffer,abuffersink,atrim \
    --extra-version=vibechecker-opus1.6.1-fixed \
    --extra-cflags='-ffp-contract=off -fno-fast-math'
make -j "$jobs" ffmpeg ffprobe
