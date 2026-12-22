#!/bin/bash
# Treiber des RTL-SDR-Blog bauen (1.8.273) – für RTL-SDR Blog V4 und V4L mit eingebautem Aufwärtsmischer.
# Der rtl-sdr-Treiber aus dem Paket von Raspberry Pi OS kennt diese Sticks (noch) nicht: er stimmt sie falsch ab und
# nutzt den Aufwärtsmischer für Kurzwelle nicht. Dieses Skript baut den Treiber aus github.com/rtlsdrblog/rtl-sdr-blog
# und legt ihn nach /usr/local – das Paket rtl-sdr bleibt installiert (Hesperos DX installiert es bei jedem Update
# wieder), die Bibliothek unter /usr/local wird aber zuerst geladen.
#   sudo bash bin/build_rtlsdr_blog.sh          bauen und installieren (einige Minuten)
#   sudo bash bin/build_rtlsdr_blog.sh --remove  wieder entfernen, zurück zum Treiber des Pakets
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo starten: sudo bash $0"; exit 1; }
REPO="https://github.com/rtlsdrblog/rtl-sdr-blog"
LDCONF=/etc/ld.so.conf.d/00-hesperos-rtlsdr-blog.conf
MARK=/usr/local/share/hesperos-rtlsdr-blog.files

if [ "${1:-}" = "--remove" ]; then
    if [ -f "$MARK" ]; then
        xargs -r rm -f < "$MARK"
        rm -f "$MARK"
    fi
    rm -f "$LDCONF"
    ldconfig
    echo "Entfernt – wieder der Treiber aus dem Paket rtl-sdr. Stick einmal ab- und wieder anstecken."
    exit 0
fi

echo "== Pakete zum Bauen"
apt-get install -y --no-install-recommends git cmake build-essential pkg-config libusb-1.0-0-dev
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
echo "== Quelle holen"
git clone --depth 1 "$REPO" "$WORK/src"
echo "== Bauen (einige Minuten)"
cmake -S "$WORK/src" -B "$WORK/build" -DCMAKE_BUILD_TYPE=Release -DINSTALL_UDEV_RULES=OFF -DDETACH_KERNEL_DRIVER=ON \
      -DCMAKE_INSTALL_PREFIX=/usr/local > "$WORK/cmake.log"
make -C "$WORK/build" -j"$(nproc)" > "$WORK/make.log"
echo "== Installieren nach /usr/local"
make -C "$WORK/build" install > "$WORK/install.log"
cp "$WORK/build/install_manifest.txt" "$MARK"
# /usr/local/lib vor den Bibliotheken des Pakets laden (die Dateien in ld.so.conf.d werden nach Namen gelesen)
echo /usr/local/lib > "$LDCONF"
ldconfig
# Hesperos DX prüft Treiber und Schreibweise der Direktabtastung neu
rm -f "$(dirname "$0")/../data/sdr_tools.json" "$(dirname "$0")/../data/sdr_driver.json" 2>/dev/null || true
echo "== Ergebnis"
which rtl_sdr
ldd "$(which rtl_sdr)" | grep -i librtlsdr || true
if grep -aq "Blog V4L" "$(ldd "$(which rtl_sdr)" | awk '/librtlsdr/ {print $3}')"; then
    echo "OK: der Treiber kennt die RTL-SDR Blog V4/V4L. Stick einmal ab- und wieder anstecken."
else
    echo "Achtung: rtl_sdr lädt noch nicht den neuen Treiber – Pi einmal neu starten und nochmal prüfen."
fi
