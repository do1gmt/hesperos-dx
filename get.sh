#!/bin/bash
# Hesperos DX – Einrichten auf einem frischen Raspberry Pi, ohne Vorwissen (seit 1.8.99).
#
#   curl -fsSL https://raw.githubusercontent.com/do1gmt/hesperos-dx/main/get.sh -o get.sh && bash get.sh
#
# Prüft zuerst, ob alles passt (System, Platz, Internet, Stick), fragt dann nur mit Auswahl-Nummern (Sprache,
# Systemupdate, Port) und erledigt den Rest: git installieren, Hesperos DX holen, ./install.sh, zum Schluss
# nachsehen, ob das Dashboard wirklich antwortet. Ist Hesperos DX schon da: auf den neuesten Stand bringen.
#
# Ohne Fragen:  bash get.sh --yes [--lang de|en] [--port 8090] [--no-upgrade]
# Für Tests:    HSP_REPO_URL (woher), HSP_DIR (wohin, Vorgabe ~/HesperosDX), HSP_GET_TEST=1 (Selbsttest: ohne die
#               Prüfung auf root und System)
set -u
REPO_URL="${HSP_REPO_URL:-https://github.com/do1gmt/hesperos-dx.git}"
DIR="${HSP_DIR:-$HOME/HesperosDX}"
LNG=""; PORT=""; YES=0; UPG=""
while [ $# -gt 0 ]; do
    case "$1" in
        --lang) LNG="$2"; shift 2;;
        --port) PORT="$2"; shift 2;;
        --yes|-y) YES=1; shift;;
        --no-upgrade) UPG=no; shift;;
        *) shift;;
    esac
done

# ---------------------------------------------------------------- Ausgabe und Auswahl
TTY=/dev/tty
{ [ -r "$TTY" ] && : < "$TTY"; } 2>/dev/null || TTY=""            # ohne Terminal (z. B. über ssh ohne -t): Vorgaben
[ -z "$TTY" ] && YES=1
t() { if [ "$LNG" = de ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$1"; }
step() { printf '\n\033[1m%s\033[0m\n' "$1"; }
stop() { bad "$1"; [ -n "${2:-}" ] && printf '    %s\n' "$2"; printf '\n%s\n' "$(t "Abgebrochen – es wurde nichts verändert, was stören könnte." "Stopped – nothing was changed that could get in the way.")"; exit 1; }

# choose "Frage" Vorgabe "Wahl 1" "Wahl 2" … → Nummer in $CHOICE (1 …). Nur Nummern, falsche Eingabe = noch einmal.
choose() {
    local q="$1" def="$2"; shift 2
    local i=1 a
    if [ "$YES" = 1 ]; then CHOICE="$def"; return; fi
    printf '\n  %s\n' "$q"
    for o in "$@"; do printf '    [%d] %s\n' "$i" "$o"; i=$((i + 1)); done
    while :; do
        read -r -p "  [$def] > " a < "$TTY" || a=""
        a="${a:-$def}"
        if [[ "$a" =~ ^[0-9]+$ ]] && [ "$a" -ge 1 ] && [ "$a" -le $# ]; then CHOICE="$a"; return; fi
        printf '  %s\n' "$(t "Bitte nur die Nummer eingeben (1–$#)." "Please type just the number (1–$#).")"
    done
}

# ---------------------------------------------------------------- Sprache
if [ -z "$LNG" ]; then
    case "${LANG:-}" in de*) d=1;; *) d=2;; esac
    printf '\n  \033[1mHesperos DX · Ham Radio Watch\033[0m\n'
    LNG=en; choose "Sprache / Language" "$d" "Deutsch" "English"
    [ "$CHOICE" = 1 ] && LNG=de || LNG=en
fi
[ "$LNG" = de ] || LNG=en

# ---------------------------------------------------------------- Prüfen
step "$(t "1. Prüfen, ob alles passt" "1. Checking that everything fits")"
TEST="${HSP_GET_TEST:-}"
[ "$(id -u)" = 0 ] && [ "$TEST" != 1 ] && stop "$(t "Bitte als normaler Benutzer starten, nicht als root." "Please run as your normal user, not as root.")" \
                          "$(t "Also ohne sudo:  bash get.sh" "So without sudo:  bash get.sh")"
command -v apt-get >/dev/null || stop "$(t "Kein Raspberry Pi OS / Debian gefunden (apt-get fehlt)." "No Raspberry Pi OS / Debian found (apt-get missing).")"
command -v sudo >/dev/null || stop "$(t "sudo fehlt." "sudo is missing.")"
. /etc/os-release 2>/dev/null || true
[ "$TEST" = 1 ] && VERSION_CODENAME=trixie
case "${VERSION_CODENAME:-}" in
    bookworm|trixie) ok "$(t "System: ${PRETTY_NAME:-Debian}" "System: ${PRETTY_NAME:-Debian}")";;
    *) warn "$(t "System ${PRETTY_NAME:-unbekannt} ist nicht getestet (gedacht für Raspberry Pi OS 12 „bookworm“ oder 13 „trixie“)." \
                 "System ${PRETTY_NAME:-unknown} is not tested (meant for Raspberry Pi OS 12 \"bookworm\" or 13 \"trixie\").")"
       choose "$(t "Trotzdem weitermachen?" "Continue anyway?")" 2 "$(t "ja" "yes")" "$(t "nein, abbrechen" "no, stop")"
       [ "$CHOICE" = 1 ] || stop "$(t "Auf Wunsch abgebrochen." "Stopped as asked.")";;
esac
case "$(uname -m)" in
    aarch64|x86_64) ok "$(t "64 Bit ($(uname -m))" "64 bit ($(uname -m))")";;
    *) warn "$(t "$(uname -m): 32-Bit-System – geht, ist aber langsamer. Empfohlen: Raspberry Pi OS Lite 64 Bit." \
                 "$(uname -m): 32-bit system – works, but slower. Recommended: Raspberry Pi OS Lite 64 bit.")";;
esac
MODEL=""; [ -r /proc/device-tree/model ] && MODEL="$(tr -d '\0' < /proc/device-tree/model)"
case "$MODEL" in
    *"Pi 3"*|*"Pi Zero"*) warn "$(t "$MODEL: geht, aber langsam (Pi 4 oder 5 empfohlen)." "$MODEL: works, but slowly (Pi 4 or 5 recommended).")";;
    "") :;;
    *) ok "$MODEL";;
esac
MEM_MB=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo 2>/dev/null || echo 0)
[ "$MEM_MB" -ge 900 ] && ok "$(t "Arbeitsspeicher $MEM_MB MB" "Memory $MEM_MB MB")" \
    || warn "$(t "Nur $MEM_MB MB Arbeitsspeicher – Satelliten und Live werden knapp." "Only $MEM_MB MB memory – satellites and Live will be tight.")"
mkdir -p "$(dirname "$DIR")"
FREE_MB=$(df -Pm "$(dirname "$DIR")" | awk 'NR == 2 {print $4}')
[ "${FREE_MB:-0}" -ge 2000 ] || stop "$(t "Zu wenig Platz: ${FREE_MB:-?} MB frei, mindestens 2000 MB nötig." "Not enough space: ${FREE_MB:-?} MB free, at least 2000 MB needed.")" \
                                     "$(t "Größere Speicherkarte nehmen oder Platz schaffen." "Use a bigger card or free some space.")"
ok "$(t "Platz: $((FREE_MB / 1024)) GB frei" "Space: $((FREE_MB / 1024)) GB free")"
if command -v curl >/dev/null && ! curl -fsI --max-time 15 "$(printf '%s' "$REPO_URL" | sed -E 's#^(https?://[^/]+).*#\1#')" >/dev/null 2>&1 \
   && [[ "$REPO_URL" == http* ]]; then
    stop "$(t "Kein Internet – GitHub ist nicht erreichbar." "No internet – GitHub cannot be reached.")" \
         "$(t "Netzwerkkabel bzw. WLAN prüfen (WLAN wird im Raspberry Pi Imager eingetragen)." "Check the cable or Wi-Fi (Wi-Fi is set in Raspberry Pi Imager).")"
fi
ok "$(t "Internet" "Internet")"
if grep -qsiE '^(0bda:2838|0bda:2832)' <(for d in /sys/bus/usb/devices/*; do [ -r "$d/idVendor" ] && echo "$(cat "$d/idVendor"):$(cat "$d/idProduct")"; done); then
    ok "$(t "RTL-SDR-Stick steckt" "RTL-SDR stick plugged in")"
else
    warn "$(t "Kein RTL-SDR-Stick gefunden – kein Problem, er kann auch später eingesteckt werden." "No RTL-SDR stick found – no problem, it can be plugged in later.")"
fi

# ---------------------------------------------------------------- schon installiert?
MODE=install
if [ -d "$DIR/.git" ]; then
    choose "$(t "Hesperos DX ist schon da ($DIR). Was tun?" "Hesperos DX is already here ($DIR). What to do?")" 1 \
        "$(t "auf den neuesten Stand bringen (Einstellungen und Daten bleiben)" "bring it up to date (settings and data stay)")" \
        "$(t "System neu einrichten (z. B. nach Problemen; Einstellungen und Daten bleiben)" "set the system up again (e.g. after problems; settings and data stay)")" \
        "$(t "abbrechen" "stop")"
    case "$CHOICE" in 1) MODE=update;; 2) MODE=reinstall;; *) stop "$(t "Auf Wunsch abgebrochen." "Stopped as asked.")";; esac
elif [ -e "$DIR" ]; then
    stop "$(t "$DIR gibt es schon, ist aber kein Hesperos DX." "$DIR exists but is not Hesperos DX.")" \
         "$(t "Umbenennen oder löschen, dann noch einmal starten." "Rename or delete it, then start again.")"
fi

# ---------------------------------------------------------------- Auswahl
step "$(t "2. Ein paar Fragen" "2. A few questions")"
if [ -z "$UPG" ]; then
    choose "$(t "Raspberry Pi OS vorher auf den neuesten Stand bringen?" "Update Raspberry Pi OS first?")" 1 \
        "$(t "ja – empfohlen bei einem frischen System (5–20 Minuten)" "yes – recommended on a fresh system (5–20 minutes)")" \
        "$(t "nein, gleich weiter" "no, go on")"
    [ "$CHOICE" = 1 ] && UPG=yes || UPG=no
fi
port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
if [ "$MODE" = install ] && [ -z "$PORT" ]; then
    opts=(); ports=(8080 8090 8000 8888)
    for p in "${ports[@]}"; do
        if port_busy "$p" || port_busy "$((p + 1))"; then opts+=("$p $(t "(belegt)" "(in use)")"); else opts+=("$p"); fi
    done
    opts[0]="${opts[0]} $(t "– Standard" "– default")"
    def=1; for i in 0 1 2 3; do port_busy "${ports[$i]}" || port_busy "$((${ports[$i]} + 1))" || { def=$((i + 1)); break; }; done
    while :; do
        choose "$(t "Port fürs Dashboard (die Notfall-Seite bekommt Port + 1)" "Port for the dashboard (the rescue page gets port + 1)")" "$def" "${opts[@]}"
        PORT="${ports[$((CHOICE - 1))]}"
        if port_busy "$PORT" || port_busy "$((PORT + 1))"; then
            [ "$YES" = 1 ] && stop "$(t "Port $PORT ist belegt." "Port $PORT is in use.")"
            printf '  %s\n' "$(t "Dieser Port ist schon belegt – bitte einen anderen wählen." "This port is already in use – please choose another one.")"
        else break; fi
    done
fi
[ -n "$PORT" ] || PORT=8080
if [ "$YES" != 1 ]; then
    choose "$(t "Jetzt einrichten? Es dauert ein paar Minuten; sudo fragt einmal nach deinem Passwort." \
                "Set it up now? It takes a few minutes; sudo asks for your password once.")" 1 "$(t "ja, los" "yes, go")" "$(t "nein, abbrechen" "no, stop")"
    [ "$CHOICE" = 1 ] || stop "$(t "Auf Wunsch abgebrochen." "Stopped as asked.")"
fi

# ---------------------------------------------------------------- Einrichten
step "$(t "3. Einrichten" "3. Setting up")"
sudo -v < "${TTY:-/dev/null}" || stop "$(t "sudo ging nicht (Passwort?)." "sudo failed (password?).")"
if [ "$UPG" = yes ]; then
    printf '  %s\n' "$(t "Systemupdate läuft … (das dauert)" "System update running … (this takes a while)")"
    if sudo apt-get update -q >/tmp/hsp-get-apt.log 2>&1 \
       && sudo env DEBIAN_FRONTEND=noninteractive apt-get -y -q -o Dpkg::Options::=--force-confold full-upgrade >>/tmp/hsp-get-apt.log 2>&1; then
        ok "$(t "System auf dem neuesten Stand" "System up to date")"
    else
        warn "$(t "Systemupdate hat nicht geklappt (Protokoll: /tmp/hsp-get-apt.log) – es geht trotzdem weiter." \
                  "System update failed (log: /tmp/hsp-get-apt.log) – going on anyway.")"
    fi
fi
if ! command -v git >/dev/null; then
    printf '  %s\n' "$(t "installiere git …" "installing git …")"
    { sudo apt-get update -q && sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -q git; } >/tmp/hsp-get-git.log 2>&1 \
        || stop "$(t "git ließ sich nicht installieren (Protokoll: /tmp/hsp-get-git.log)." "git could not be installed (log: /tmp/hsp-get-git.log).")"
fi
ok "git $(git --version | awk '{print $3}')"
if [ "$MODE" = install ]; then
    git clone -q "$REPO_URL" "$DIR" || stop "$(t "Herunterladen von GitHub fehlgeschlagen." "Download from GitHub failed.")"
    ok "$(t "Hesperos DX geholt: $DIR" "Hesperos DX fetched: $DIR")"
fi
cd "$DIR" || stop "$DIR"
if [ "$MODE" = update ]; then
    bash bin/update.sh || stop "$(t "Update fehlgeschlagen – Protokoll: $DIR/log/update.log" "Update failed – log: $DIR/log/update.log")"
    ok "$(t "Hesperos DX ist auf dem neuesten Stand." "Hesperos DX is up to date.")"
else
    ./install.sh --lang "$LNG" --port "$PORT" || stop "$(t "Einrichten fehlgeschlagen – die Meldungen oben zeigen, woran es lag." "Setting up failed – the messages above show why.")"
fi
if [ -f /var/run/reboot-required ]; then
    warn "$(t "Das Systemupdate braucht einen Neustart: sudo reboot  (Hesperos DX startet danach von selbst)." \
              "The system update needs a restart: sudo reboot  (Hesperos DX starts by itself afterwards).")"
fi
exit 0
