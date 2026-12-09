#! /usr/bin/env python3
#  -*- coding: utf-8 -*-
"""Mehrsprachigkeit fuer den Dateimeister.

Prinzip: Im Programm steht ueberall der ENGLISCHE Text, eingepackt in _():
        tk.Label(root, text = _("Select Indir"))
_() schlaegt den Text im Katalog der Sprache nach und liefert die Uebersetzung. Gibt es keine, kommt der englische Text
zurueck - ein fehlender Eintrag fuehrt also nie zu einem Fehler, nur zu einem englischen Text.

Die Kataloge sind einfache Python-Dateien  i18n_<Sprache>.py  mit einem Dict CATALOG = {"english": "uebersetzt", ...}.
Neue Sprache = neue Datei kopieren (z.B. i18n_fr.py) und uebersetzen.

Sprachwahl beim Import dieses Moduls:
  1. Umgebungsvariable DATEIMEISTER_LANG (z.B. "en" oder "de"; zum Testen),
  2. Windows: UI-Sprache des Betriebssystems,
  3. sonst LC_ALL / LC_MESSAGES / LANG, dann locale,
  4. sonst Englisch.

Texte mit eingesetzten Werten immer mit benannten Platzhaltern schreiben und NACH der Uebersetzung einsetzen:
        _("Camera '{camera}' could not be selected.").format(camera = cam)
Nie Satzteile mit + zusammenbauen: die Wortstellung ist in anderen Sprachen anders.
Nicht uebersetzen: alles, was das Programm intern vergleicht oder speichert (Typnamen, process_types, ini/xml-Werte, Pfade).
"""
import importlib
import locale
import os

language = "en"     # aktive Sprache (Kuerzel)
_catalog = {}       # englischer Text -> Uebersetzung

def detect_language():
    forced = os.environ.get("DATEIMEISTER_LANG", "").strip()
    if forced:
        return forced.lower()[:2]
    try:                                    # Windows: UI-Sprache des Betriebssystems
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lang_id)
        if name:
            return name.split("_")[0].lower()
    except Exception:                       # kein Windows (kein windll) oder unbekannte ID
        pass
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(var, "")
        if value and value.lower() not in ("c", "posix"):
            return value.replace(":", "_").split("_")[0].split(".")[0].lower()
    try:
        value = locale.getlocale()[0]
        if value:
            return value.split("_")[0].lower()
    except Exception:
        pass
    return "en"

def set_language(lang):
    """Katalog laden. Unbekannte Sprache oder 'en' -> kein Katalog, die englischen Texte bleiben."""
    global language, _catalog
    language, _catalog = "en", {}
    if lang and lang != "en":
        try:
            _catalog = importlib.import_module("i18n_" + lang).CATALOG
            language = lang
        except ImportError:
            print("i18n: no catalog for language '" + lang + "', using English")
    return language

def _(text):
    """Uebersetzung von text in der aktiven Sprache (oder text selbst)."""
    return _catalog.get(text, text)

set_language(detect_language())
print("i18n: language is " + language)
