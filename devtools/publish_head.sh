#!/bin/bash
# Hesperos DX – neue Version auf GitHub veröffentlichen. Läuft auf einem PC mit git und GitHub-Zugang (SSH-Schlüssel),
# nicht auf dem Pi. Die Pis holen sich die Version dann selbst (Dashboard: „Jetzt aktualisieren“ oder bin/update.sh).
#
#   bash hesperos-publish.sh
#
# Arbeitskopie: Ordner „hesperos-dx“ neben dieser Datei (beim ersten Mal per git clone angelegt, danach aktualisiert;
# ein Ordner „hamscanpi“ von früher wird einmal umbenannt und auf die neue Adresse umgestellt).
# Andere GitHub-Adresse: HSP_REPO=git@github.com:<konto>/hesperos-dx.git bash hesperos-publish.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${HSP_WORK:-$HERE/hesperos-dx}"
REPO="${HSP_REPO:-git@github.com:do1gmt/hesperos-dx.git}"
# am Ende immer (fertig oder abgebrochen) ein Trennstrich mit Leerzeile davor und danach – mehrere Läufe
# hintereinander bleiben im Terminal gut auseinanderzuhalten (1.8.74)
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"; printf "\n%s\n\n" "────────────────────────────────────────────────────────────"' EXIT
bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*"; exit 1; }
command -v git >/dev/null || die "git fehlt: sudo apt install git"

sed -n '/^__PAYLOAD__$/,$p' "$0" | tail -n +2 | base64 -d > "$TMP/p.tgz"
mkdir -p "$TMP/new" && tar xzf "$TMP/p.tgz" -C "$TMP/new"
# Zwei Arten: vollständig (das ganze Projekt) oder nur die Änderungen seit der letzten Veröffentlichung (.hsp-delta/:
# BASE = Stand auf GitHub, auf dem sie aufbauen, TREE = Prüfsumme des Ergebnisses, files/ = geänderte und neue
# Binärdateien, text.patch = Änderungen der Textdateien, deleted = gelöschte, mit NUL getrennt)
DELTA=0
if [ -f "$TMP/new/.hsp-delta/BASE" ]; then
    DELTA=1
    V="$(cat "$TMP/new/.hsp-delta/VERSION")"; BASE="$(cat "$TMP/new/.hsp-delta/BASE")"
    BASEV="$(cat "$TMP/new/.hsp-delta/BASE_VERSION")"; TREE="$(cat "$TMP/new/.hsp-delta/TREE")"
else
    V="$(cat "$TMP/new/VERSION")"
fi
bold "Hesperos DX $V veröffentlichen"
echo "  $HSP_MSG"

bold "1/4 Arbeitskopie"
# Repository hieß bis 1.8.07 „hamscanpi“: alte Arbeitskopie neben dieser Datei übernehmen statt neu zu klonen
# (nur eine reine Arbeitskopie – eine Pi-Installation mit data/ oder Einstellungen bleibt, wo sie ist)
if [ -z "${HSP_WORK:-}" ] && [ ! -e "$WORK" ] && [ -d "$HERE/hamscanpi/.git" ] && [ ! -e "$HERE/hamscanpi/data" ] \
   && [ ! -e "$HERE/hamscanpi/config/web_settings.json" ]; then
    mv "$HERE/hamscanpi" "$WORK" && ok "alte Arbeitskopie übernommen: $HERE/hamscanpi → $WORK"
fi
# Adresse der Arbeitskopie: alter Repository-Name → die Adresse, unter der veröffentlicht wird
if [ -d "$WORK/.git" ]; then
    OU="$(git -C "$WORK" remote get-url origin 2>/dev/null || true)"
    if [ "$OU" != "$REPO" ] && printf '%s' "$OU" | grep -qE '/hamscanpi(\.git)?/?$'; then
        git -C "$WORK" remote set-url origin "$REPO" && ok "GitHub-Adresse umgestellt: $REPO"
    fi
fi
if [ -d "$WORK/.git" ]; then
    git -C "$WORK" fetch -q origin || die "GitHub nicht erreichbar (ssh -T git@github.com prüfen)"
    git -C "$WORK" checkout -q main
    git -C "$WORK" reset -q --hard origin/main
    git -C "$WORK" clean -qfd
    ok "aktualisiert: $WORK"
else
    git clone -q "$REPO" "$WORK" || die "git clone $REPO fehlgeschlagen (ssh -T git@github.com prüfen)"
    ok "angelegt: $WORK"
fi
OLDV="$(cat "$WORK/VERSION" 2>/dev/null || echo ?)"
[ -n "$(git -C "$WORK" config --get user.name)" ] || die "git kennt deinen Namen nicht: git config --global user.name \"…\" (und user.email)"
ALREADY=0
if git -C "$WORK" rev-parse -q --verify "refs/tags/v$V" >/dev/null; then
    ok "v$V ist schon auf GitHub – nur noch fehlende Releases nachtragen"
    ALREADY=1
fi
if [ "$ALREADY" = 0 ]; then

bold "2/4 Neuer Stand"
if [ "$DELTA" = 1 ]; then
    # nur die Änderungen: passen nur auf genau den Stand, aus dem sie gebaut wurden
    if [ "$(git -C "$WORK" rev-parse HEAD)" != "$BASE" ]; then
        die "Diese Datei enthält nur die Änderungen seit Version $BASEV – auf GitHub steht aber $OLDV. Zuerst die Datei für die fehlende Version veröffentlichen oder eine vollständige Datei anfordern. Nichts geändert."
    fi
    cd "$WORK"
    # Textdateien: Patch; Binärdateien: ganz – ohne die alten Zeitstempel (-m), sonst könnte git eine geänderte
    # Datei für unverändert halten
    if [ -s "$TMP/new/.hsp-delta/text.patch" ]; then
        git apply --index --whitespace=nowarn "$TMP/new/.hsp-delta/text.patch" \
            || { git reset -q --hard; die "Änderungen ließen sich nicht einspielen – nichts veröffentlicht"; }
    fi
    if [ -d "$TMP/new/.hsp-delta/files" ]; then
        tar cf - -C "$TMP/new/.hsp-delta/files" . | tar xmf - -C "$WORK" \
            || { git reset -q --hard; die "Änderungen ließen sich nicht einspielen – nichts veröffentlicht"; }
    fi
    if [ -s "$TMP/new/.hsp-delta/deleted" ]; then
        xargs -0 -a "$TMP/new/.hsp-delta/deleted" git rm -q --cached --ignore-unmatch -- >/dev/null
        xargs -0 -a "$TMP/new/.hsp-delta/deleted" rm -f --
    fi
    git add -A
    # Prüfsumme: das Ergebnis muss Datei für Datei dem Stand entsprechen, aus dem die Datei gebaut wurde
    [ "$(git write-tree)" = "$TREE" ] || { git reset -q --hard; die "Ergebnis weicht vom erwarteten Stand ab – nichts veröffentlicht"; }
    ok "Änderungen seit $BASEV eingespielt und geprüft"
else
    # alles außer .git ersetzen: so verschwinden auch Dateien, die es im neuen Stand nicht mehr gibt
    find "$WORK" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
    # ohne die alten Zeitstempel kopieren: hätte eine geänderte Datei dieselbe Größe und dieselbe Sekunde wie die in der
    # Arbeitskopie, hielte git sie sonst für unverändert – die Änderung käme nicht mit
    cp -R --preserve=mode,links "$TMP/new/." "$WORK/"
    git -C "$WORK" update-index -q --really-refresh >/dev/null 2>&1 || true
    cd "$WORK"
    git add -A
fi
BAD="$(git diff --cached --name-only | grep -E '(^|/)auth\.json$|(^|/)web_settings\.json$|^config/scanner\.json$|^(data|recordings|reports|log|backup)/' || true)"
[ -z "$BAD" ] || { git reset -q --hard; die "persönliche Dateien wären im Repository gelandet: $BAD"; }
GONE="$(git diff --cached --name-only --diff-filter=D)"
if [ -n "$GONE" ]; then
    warn "Diese Dateien gibt es im neuen Stand nicht mehr und werden auf GitHub gelöscht:"
    echo "$GONE" | sed 's/^/      /'
    read -r -p "  Trotzdem veröffentlichen? [j/N] " a
    [[ "$a" =~ ^[jJyY]$ ]] || { git reset -q --hard; die "abgebrochen – nichts geändert"; }
fi
git diff --cached --stat | tail -1 | sed 's/^/  /'

bold "3/4 Festschreiben"
# Betreff kurz (GitHub zeigt ihn je Ordner abgeschnitten an), Einzelheiten aus dem CHANGELOG darunter
awk -v v="$V" '$0 ~ "^## "v" " {f=1; next} /^## / && f {exit} f' CHANGELOG.md > "$TMP/body.txt" 2>/dev/null || true
{ printf '%s\n' "$HSP_MSG"; [ -s "$TMP/body.txt" ] && { echo; sed '/./,$!d' "$TMP/body.txt"; }
  if [ -n "${HSP_TRAILER:-}" ]; then echo; printf '%s\n' "$HSP_TRAILER"; fi; } > "$TMP/msg.txt"
git commit -q -F "$TMP/msg.txt"
git tag -a "v$V" -m "Hesperos DX $V"
ok "$OLDV → $V"

bold "4/4 Hochladen"
git push -q origin main || die "push fehlgeschlagen – nichts veröffentlicht (Arbeitskopie: $WORK)"
git push -q origin "v$V" || warn "Tag v$V nicht hochgeladen"
fi
cd "$WORK"
ok "auf GitHub: $(echo "$REPO" | sed -E 's#^git@github\.com:#https://github.com/#; s#\.git$##')"

# GitHub-Release (Kasten „Releases“ rechts auf der Projektseite) – braucht die GitHub-CLI „gh“, einmal angemeldet.
# Holt auch Releases für frühere Versionen nach, die nur als Tag vorhanden sind (höchstens die letzten 15; in
# aufsteigender Reihenfolge angelegt, so ist die neueste am Ende „Latest“).
GHREPO="$(echo "$REPO" | sed -E 's#^git@github\.com:##; s#^https://github\.com/##; s#\.git$##')"
if ! command -v gh >/dev/null 2>&1; then
    warn "GitHub-Releases nicht angelegt: GitHub-CLI fehlt – einmalig  sudo apt install gh  und  gh auth login"
elif ! gh auth status >/dev/null 2>&1; then
    warn "GitHub-Releases nicht angelegt: gh ist nicht angemeldet – einmalig  gh auth login"
else
    made=0
    for tg in $(git tag --sort=-v:refname | grep -E '^v[0-9]' | head -15 | tac); do
        gh release view "$tg" --repo "$GHREPO" >/dev/null 2>&1 && continue
        vv="${tg#v}"
        git show "$tg:CHANGELOG.md" 2>/dev/null | awk -v v="$vv" '$0 ~ "^## "v" " {f=1; next} /^## / && f {exit} f' > "$TMP/notes.md"
        [ -s "$TMP/notes.md" ] || echo "Hesperos DX $vv" > "$TMP/notes.md"
        if ERR="$(gh release create "$tg" --repo "$GHREPO" --title "Hesperos DX $vv" --notes-file "$TMP/notes.md" 2>&1 >/dev/null)"; then
            ok "GitHub-Release Hesperos DX $vv"; made=1
        else
            warn "Release $tg nicht angelegt: $(echo "$ERR" | tail -1)"
        fi
    done
    # die neueste Version ausdrücklich als „Latest“ markieren (Kasten rechts auf der Projektseite)
    NEWEST="$(git tag --sort=-v:refname | grep -E '^v[0-9]' | head -1)"
    if gh release edit "$NEWEST" --repo "$GHREPO" --latest >/dev/null 2>&1; then
        ok "„Latest“ auf GitHub: ${NEWEST#v}"
    else
        LT="$(gh release list --repo "$GHREPO" --limit 20 2>/dev/null | awk -F'\t' '$2 == "Latest" {print $3}')"
        [ "$LT" = "$NEWEST" ] && ok "„Latest“ auf GitHub: ${NEWEST#v}" || warn "„Latest“ steht auf GitHub bei ${LT:-?} – von Hand: gh release edit $NEWEST --latest"
    fi
fi
echo
echo "  Selbsttest auf GitHub: $(echo "$REPO" | sed -E 's#^git@github\.com:#https://github.com/#; s#\.git$##')/actions"
echo "  Die Pis holen die Version selbst: Dashboard → System → „Jetzt aktualisieren“ (oder bin/update.sh)."
exit 0
__PAYLOAD__
