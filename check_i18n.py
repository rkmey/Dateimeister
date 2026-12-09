#! /usr/bin/env python3
#  -*- coding: utf-8 -*-
"""Pruefwerkzeug fuer die Uebersetzung (ersetzt das 'xgettext' von gettext).

Aufruf:   python check_i18n.py [Sprache] Datei1.py Datei2.py ...
Beispiel: python check_i18n.py de Dateimeister_support.py Dateimeister_camera_autocreate.py

Es sucht in den Quelldateien alle  _("...")  -Aufrufe (mit AST, also auch ueber mehrere Zeilen verteilte Texte) und
vergleicht sie mit dem Katalog i18n_<Sprache>.py:
  MISSING      : Text steht im Programm, aber nicht im Katalog (wird auf Englisch angezeigt)
  UNUSED       : Text steht im Katalog, aber nirgends mehr im Programm (veraltet, kann geloescht werden)
  PLACEHOLDERS : {name}-Platzhalter im Original und in der Uebersetzung sind nicht dieselben (-> .format() wuerde scheitern)
Rueckgabewert 0 = alles in Ordnung, 1 = Probleme.
"""
import ast, importlib, re, string, sys

def source_texts(path):
    tree = ast.parse(open(path, encoding='utf-8').read())
    found = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == '_' and n.args:
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                found.setdefault(a.value, []).append(f"{path}:{n.lineno}")
            else:
                print(f"NOT A LITERAL (cannot be translated): {path}:{n.lineno}")
    return found

def placeholders(text):
    return sorted({f[1].split('!')[0].split(':')[0].split('.')[0].split('[')[0]
                   for f in string.Formatter().parse(text) if f[1] is not None})

def main(argv):
    lang, files = argv[0], argv[1:]
    cat = importlib.import_module("i18n_" + lang).CATALOG
    src = {}
    for f in files:
        for k, v in source_texts(f).items():
            src.setdefault(k, []).extend(v)
    bad = 0
    for k in src:
        if k not in cat:
            bad += 1; print("MISSING     :", repr(k), "<-", src[k][0])
        else:
            try:
                if placeholders(k) != placeholders(cat[k]):
                    bad += 1; print("PLACEHOLDERS:", repr(k), placeholders(k), "vs", placeholders(cat[k]))
            except ValueError as e:
                bad += 1; print("BAD FORMAT  :", repr(k), e)
    for k in cat:
        if k not in src:
            bad += 1; print("UNUSED      :", repr(k))
    print(f"{len(src)} texts in program, {len(cat)} in catalog, {bad} problem(s)")
    return 1 if bad else 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(2)
    sys.exit(main(sys.argv[1:]))
