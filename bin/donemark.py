#!/usr/bin/env python3
"""Bis wohin eine Auswertung nach dem Scan schon gekommen ist (1.8.143).

Die Auswerter (analyze_recordings, analyze_fm, analyze_vhf, decode_recordings, decode_rds) gingen nach jedem Scan
alle Treffer der Datenbank durch – inzwischen Tausende – und prüften bei jedem, ob seine Dateien schon da sind.
Jetzt merkt sich jeder, bis zu welcher Treffer-Nummer er fertig ist (Tabelle meta, Schlüssel done.<name>), und
nimmt nur neuere. Neue Treffer bekommen immer eine Nummer über der höchsten vorhandenen; was ein Überflug oder Scan später
einträgt, ist also immer größer. Nach dem Löschen von Treffern senkt clamp() die Marken (webapp.delete_hit).
"""


def last(db, name):
    """Höchste schon bearbeitete Treffer-Nummer (0 = noch nie: dann alle, wie früher)."""
    try:
        db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        r = db.execute("SELECT v FROM meta WHERE k = ?", ("done." + name,)).fetchone()
        return int(r[0]) if r else 0
    except Exception:
        return 0


def clamp(db):
    """Nach dem Löschen von Treffern aufrufen: SQLite vergibt die Nummern ab der höchsten vorhandenen neu. Läge eine
    Marke darüber, blieben die nächsten neuen Treffer unausgewertet – also auf die höchste vorhandene Nummer senken."""
    try:
        top = db.execute("SELECT MAX(id) FROM peak").fetchone()[0] or 0
        db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        db.execute("UPDATE meta SET v = ? WHERE k LIKE 'done.%' AND CAST(v AS INTEGER) > ?", (str(int(top)), int(top)))
    except Exception:
        pass


def mark(db, name, peak_id):
    """Fertig bis peak_id merken (nur vorwärts, nur wenn sich etwas ändert)."""
    if not peak_id:
        return
    try:
        if int(peak_id) <= last(db, name):
            return
        db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", ("done." + name, str(int(peak_id))))
        db.commit()
    except Exception:
        pass
