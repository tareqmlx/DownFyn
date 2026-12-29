#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cache="$root/.local/build"
build=$(mktemp -d "$cache/engine.XXXXXXXX")
python3 "$root/tools/build.py" engine-inputs "$(basename "$build")"
echo "Building private helper and TLS dependencies"
cd "$build"
export LC_ALL=C
unset CFLAGS CXXFLAGS CPPFLAGS LIBS LDFLAGS CPATH LIBRARY_PATH
export CONFIG_SITE=/dev/null
# The OpenSSL CLI loads configuration before parsing the command line.
: > "$build/empty.cnf"
export OPENSSL_CONF="$build/empty.cnf"
case "$(uname -s)" in
  Darwin) target=darwin64-arm64-cc; export MACOSX_DEPLOYMENT_TARGET=15.0 LIBS="-framework Security" ;;
  Linux) target=linux-x86_64 ;;
  MINGW*|MSYS*) target=mingw64; export LDFLAGS="-static -static-libgcc -static-libstdc++" LIBS="-lcrypt32 -lws2_32" ;;
  *) exit 2 ;;
esac
jobs=${JOBS:-6}
tar xzf "$cache/openssl.tar.gz"
(cd openssl-3.5.10
   # OpenSSL embeds the installation prefix in both executables. Keep the
   # machine-specific staging directory out of the compiled paths.
   ./Configure "$target" no-shared no-tests no-module no-autoload-config --prefix=/ssl --libdir=lib
   make -j"$jobs" build_sw
   make DESTDIR="$build" install_sw) > ssl.log 2>&1
export PKG_CONFIG_PATH= PKG_CONFIG_LIBDIR="$build/ssl/lib/pkgconfig" PKG_CONFIG_SYSROOT_DIR="$build"
export CPPFLAGS="-I$build/ssl/include" LDFLAGS="-L$build/ssl/lib ${LDFLAGS:-}"
tar xf "$cache/aria2.tar.xz"
cd aria2-1.37.0
patch -p1 < "$root/engine/redirect.patch"
./configure --disable-shared --enable-static --disable-nls \
  --disable-bittorrent --disable-metalink --disable-websocket \
  --without-appletls --without-wintls --without-gnutls --with-openssl \
  --without-libnettle --without-libgcrypt --without-libgmp --without-libcares \
  --without-libxml2 --without-libexpat --without-libz --without-libssh2 \
  --without-sqlite3 --disable-dependency-tracking CFLAGS="-O2" CXXFLAGS="-O2 -std=c++14" > "$build/configure.log" 2>&1
make -j"$jobs" > "$build/aria2.log" 2>&1
src/aria2c --version | tee "$build/version.log"
grep -Fx "Enabled Features: HTTPS, Message Digest" "$build/version.log"
"$build/ssl/bin/openssl" version | grep -F "OpenSSL 3.5.10 "
python3 "$root/tools/build.py" engine-built "$(basename "$build")"
basename "$build" > "$cache/engine-dir"
