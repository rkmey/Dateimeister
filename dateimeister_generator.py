#! /usr/bin/env python3
#  -*- coding: utf-8 -*-

import sys
import os.path
import re
from datetime import datetime, timezone
import functools

# Ordner, die beim rekursiven Scan nicht betreten werden (Namensvergleich ohne Gross/Kleinschreibung).
# Dort liegen keine Fotos, die man verwalten will, aber viele defekte/gesperrte Dateien.
#
# SKIP_DIRS_TOP: Systemordner, nur DIREKT unter dem gewaehlten Eingabeverzeichnis (indir) ausgeschlossen.
#                Scannt man C:\, sind C:\Windows usw. draussen; ein eigener Ordner 'Windows' oder
#                'Recovery' irgendwo tiefer in den Fotos wird dagegen normal gescannt.
# SKIP_DIRS_ANY: auf jeder Ebene ausgeschlossen. 'appdata' enthaelt viele Cache-Bilder.
#
# Die Listen stehen in Dateimeister.ini, Section [scan] (skip_dirs_top / skip_dirs_any) und werden beim
# Start mit configure_skip_dirs() gesetzt. Die Werte hier sind die Standardwerte, falls die ini sie nicht enthaelt.
DEFAULT_SKIP_DIRS_TOP = (
    '$recycle.bin', 'system volume information', 'windows',
    '$windows.~bt', '$windows.~ws', 'recovery', 'config.msi',
    'program files', 'program files (x86)', 'programdata',
)
DEFAULT_SKIP_DIRS_ANY = ('appdata',)
SKIP_DIRS_TOP = set(DEFAULT_SKIP_DIRS_TOP)
SKIP_DIRS_ANY = set(DEFAULT_SKIP_DIRS_ANY)

def parse_dir_list(text, default):
    """Wandelt einen ini-Wert (Eintraege durch Komma und/oder Zeilenumbruch getrennt) in ein Set kleingeschriebener
    Ordnernamen um. None oder leer -> default; 'none' -> leere Menge (nichts ausschliessen)."""
    if text is None or not str(text).strip():
        return set(default)
    if str(text).strip().lower() == "none":
        return set()
    items = re.split(r"[,\r\n]+", str(text))
    return {i.strip().strip('"').lower() for i in items if i.strip()}

def configure_skip_dirs(top_text, any_text, verbose = False):
    """Setzt SKIP_DIRS_TOP / SKIP_DIRS_ANY aus den ini-Werten (Strings oder None)."""
    global SKIP_DIRS_TOP, SKIP_DIRS_ANY
    SKIP_DIRS_TOP = parse_dir_list(top_text, DEFAULT_SKIP_DIRS_TOP)
    SKIP_DIRS_ANY = parse_dir_list(any_text, DEFAULT_SKIP_DIRS_ANY)
    if verbose:
        print("Dateimeister Scan: excluded if directly under:", ", ".join(sorted(SKIP_DIRS_TOP)) or "-")
        print("Dateimeister Scan: excluded generally:    ", ", ".join(sorted(SKIP_DIRS_ANY)) or "-")

def prune_dirs(root, dirs, indir):
    """Entfernt In-place (nur das beeinflusst os.walk) auszuschliessende Ordner aus dirs.
    root: aktuell besuchter Ordner, indir: Startverzeichnis des Scans.
    Junctions (z.B. 'Documents and Settings') werden auf jeder Ebene uebersprungen -> keine Doppelscans."""
    at_top = os.path.normcase(os.path.normpath(root)) == os.path.normcase(os.path.normpath(indir))
    dirs[:] = [d for d in dirs
               if d.lower() not in SKIP_DIRS_ANY
               and not (at_top and d.lower() in SKIP_DIRS_TOP)
               and not os.path.isjunction(os.path.join(root, d))]

def walk_files(indir):
    """os.walk mit den konfigurierten Ausschluessen (SKIP_DIRS_TOP / SKIP_DIRS_ANY, Junctions).
    Einzige Stelle, an der rekursiv gescannt wird: dateimeister() und count_files() nutzen sie beide,
    damit Zaehlung (Fortschrittsbalken) und Scan immer dieselben Ordner betreffen."""
    for root, dirs, files in os.walk(indir, topdown=True):
        prune_dirs(root, dirs, indir)
        yield root, dirs, files

def count_files(indir, top_text = None, any_text = None):
    """Anzahl der Dateien, die ein rekursiver Scan von indir verarbeiten wuerde (z.B. fuer files_total).
    top_text / any_text wie bei dateimeister(): dieselben Ausschluesse, sonst stimmt der Fortschrittsbalken nicht."""
    configure_skip_dirs(top_text, any_text, verbose = False)
    return sum(len(files) for _root, _dirs, files in walk_files(indir))

# sort functions
def compare_name(a, b):
    if a.name < b.name:
        return -1
    elif a.name ==  b.name:
        return 0
    else:
        return 1

def compare_mts(a, b):
    am = os.stat(a).st_mtime
    bm = os.stat(b).st_mtime
    if am < bm:
        return -1
    elif am ==  bm:
        return 0
    else:
        return 1

def _sort_results(sort_method, dict_result, dict_result_all, dict_result_tooold):
    """Nur intern: sortiert die Ergebnis-Dicts fuer den Parameter sort_method von dateimeister(), den es
    fuer bestehende Aufrufer weiter gibt. Wer spaeter neu sortieren will, macht das selbst (der Generator
    scannt nur und liefert die Dicts).
    1 Name aufsteigend, 2 Name absteigend, 3 Aenderungsdatum aufsteigend, 4 Aenderungsdatum absteigend,
    sonst (z.B. 0) unveraendert, also in Scan-Reihenfolge.
    Der Zeitstempel jeder Datei wird nur einmal gelesen. Ist er nicht lesbar (Datei verschwunden, Zugriff
    verweigert), gilt 0.0, die Datei sortiert dann nach vorn, statt die ganze Sortierung abzubrechen."""
    mtime_cache = {}
    def mtime(path):
        if path not in mtime_cache:
            try:
                mtime_cache[path] = os.stat(path).st_mtime
            except OSError:
                mtime_cache[path] = 0.0
        return mtime_cache[path]

    if sort_method in (1, 2):
        key = lambda x: x[0]
    elif sort_method in (3, 4):
        key = lambda x: mtime(x[0])
    else: # no sort
        return dict_result, dict_result_all, dict_result_tooold
    reverse = sort_method in (2, 4)
    return (dict(sorted(dict_result.items(),       key = key, reverse = reverse)),
            dict(sorted(dict_result_all.items(),   key = key, reverse = reverse)),
            dict(sorted(dict_result_tooold.items(), key = key, reverse = reverse)))

# we have 3 procesing types: 1) list of full filenames (path/file), 2) directory not recursive, 3) directory recursive
def dateimeister(dateityp, endung, indir, outdir, addrelpath, recursive, newer, target_prefix, select_list, sort_method, busy_dialog, files_total, 
    top_text = None, any_text = None, debug = 'n'):
    global dict_result, dict_result_all, dict_result_tooold, dict_relpath, dict_suffixes_count
    # List all files and directories in the specified path, returns list
    #print("Files and Directories in '{:_<10}' typ '{:}' endung '{:}':". format(dateityp, endung, indir))
    if debug:
        debug = True
    else :
        debug = False
    print("Dateimeister addrelpath is: ", addrelpath) if debug else True
    dict_result = {}
    dict_result_all = {} # all matching files of this type, ignoring timestamp / copy-status. The caller picks the JPEGs
                         # it needs for process_type "use_jpeg" by process_type, not by the name of the type.
    dict_result_tooold = {} # we want to keep the files which are not copied because a newer target exist
    dict_suffixes_count = {} # counts number of files with suffix, allows caller to check if possible immage suffixes have been overlooked
    dict_relpath = {}
    list_suffixes = endung.split(',')
    configure_skip_dirs(top_text, any_text, verbose = debug)
    
    ii = 0
    while ii < len(list_suffixes):
        suffix = list_suffixes[ii].strip()
        list_suffixes[ii] = suffix
        ii += 1

    if select_list: # comes from Diatisch
        fctr = 0
        files_total = len(select_list)
        for fullname in select_list:
            if os.path.isfile(fullname):
                filename = os.path.basename(fullname)
                root  = os.path.dirname(fullname)
                #print("generating entry for : " + str(filename))
                filename = re.sub(r"\\", "/", filename) # replace single backslash by slash
                fullname = os.path.join(root, filename)
                if not busy_dialog.cancelled:
                    sourcefile, targetfile, docopy, process = process_file(root, filename, fullname, dateityp, indir, outdir, list_suffixes, addrelpath, newer, target_prefix)
                else: 
                    return False
                targetroot = os.path.dirname(targetfile)
                targetfilename = os.path.basename(targetfile)
                fctr += 1
                busy_dialog.update_progress(fctr, files_total)
                targetfilename = '{:04d}_'.format(fctr) + targetfilename
                targetfile = os.path.join(targetroot, targetfilename)
                targetfile = re.sub(r"\\", "/", targetfile) # replace single backslash by slash
                
                if process == "j":
                    dict_result_all[sourcefile] = targetfile # all matching files regardless of copy-status
                if docopy == "j" or docopy == "o":
                    dict_result[sourcefile] = targetfile
                if docopy == "o": # too old
                    dict_result_tooold[sourcefile] = targetfile
    elif recursive == "n":
        # das hier ist für nicht rekursive Aufrufe. Man verarbeitet einfach nur Files
        # os.walk scheint immer rekursiv zu funktionieren
        with os.scandir(indir) as it:
            direntries = list(it)  # reads all of the directory entries
            direntries.sort(key=lambda x: x.name)
        root = indir
        fctr = 0
        for entry in direntries:
            if entry.is_file():
                filename = entry.name
                #print("generating entry for : " + str(filename))
                filename = re.sub(r"\\", "/", filename) # replace single backslash by slash
                fullname = os.path.join(root, filename)
                if not busy_dialog.cancelled:
                    sourcefile, targetfile, docopy, process = process_file(root, filename, fullname, dateityp, indir, outdir, list_suffixes, addrelpath, newer, target_prefix)
                else:
                    return False
                fctr += 1
                busy_dialog.update_progress(fctr, files_total)
                if process == "j":
                    dict_result_all[sourcefile] = targetfile # all matching files regardless of copy-status
                if docopy == "j" or docopy == "o":
                    dict_result[sourcefile] = targetfile
                if docopy == "o": # too old
                    dict_result_tooold[sourcefile] = targetfile
    else: # no list, recursive
        # für rekursive Aufrufe scheint os.walk besser geeignet, schneller und nimmt einem die Arbeit ab, selbst zu navigieren
        print("Files and Directories in '{:_<10}' typ '{:}' endung '{:}':". format(dateityp, endung, indir))
        fctr = 0
        for root, dirs, files in walk_files(indir):
            print("Dateimeister_generator DIRS {:s}".format(str(dirs))) if debug else True
            for filename in files:
                filename = re.sub(r"\\", "/", filename) # replace single backslash by slash
                fullname = os.path.join(root, filename)
                if not busy_dialog.cancelled:
                    sourcefile, targetfile, docopy, process = process_file(root, filename, fullname, dateityp, indir, outdir, list_suffixes, addrelpath, newer, target_prefix)
                else:
                    return False
                fctr += 1
                busy_dialog.update_progress(fctr, files_total)
                if process == "j":
                    dict_result_all[sourcefile] = targetfile # all matching files regardless of copy-status
                if docopy == "j" or docopy == "o":
                    dict_result[sourcefile] = targetfile
                if docopy == "o": # too old
                    dict_result_tooold[sourcefile] = targetfile
    # now sort results according to sort param
    dict_1, dict_2, dict_3 = _sort_results(sort_method, dict_result, dict_result_all, dict_result_tooold)
    if debug:
        for i in dict_1:
            print("E: {:32s} - {:32s} - {:s}".format(i, dict_1[i], str(datetime.fromtimestamp(os.stat(i).st_mtime))))
        
  
    return dict_1, dict_2, dict_3, dict_relpath, dict_suffixes_count
    
def get_relpath(root, indir):
    """Relativer Pfad von root unter indir, immer mit '/' als Trenner.
    '' wenn root == indir ist oder nicht unter indir liegt (z.B. select_list mit Dateien
    von einem anderen Ordner oder Laufwerk) -> diese Dateien landen dann direkt in outdir."""
    try:
        rel = os.path.relpath(root, indir)
    except ValueError:  # Windows: anderes Laufwerk
        return ""
    rel = rel.replace('\\', '/')
    if rel == '.' or rel == '..' or rel.startswith('../'):
        return ""
    return rel

def process_file(root, filename, fullname, dateityp, indir, outdir, list_suffixes, addrelpath, newer, target_prefix):
    global dict_result, dict_result_all, dict_result_tooold, dict_relpath, dict_suffixes_count
    relpath = ""
    process = "n"
    docopy  = "n"
    sourcefile = ""
    targetfile = ""
    file_suffix = os.path.splitext(filename)[1][1:].upper()
    dict_suffixes_count.setdefault(file_suffix, set()).add(fullname)
    for suffix in list_suffixes:
        match = re.search(rf".*?\.{suffix}$", filename, re.IGNORECASE)
        if match:
            process = "j"
            break
    if process == "j":
        if addrelpath == 'j':
            relpath = get_relpath(root, indir)
            target_dir = outdir + '/' + relpath if relpath else outdir
        else:
            target_dir = outdir
        if newer: # copy only if source file is newer
            st_mtime = os.stat(fullname).st_mtime
            targetfilename = os.path.join(target_dir, target_prefix + filename)
            if os.path.isfile(targetfilename):
                st_mtime_target = os.stat(targetfilename).st_mtime
                if st_mtime > st_mtime_target:
                    docopy = "j"
                else:
                    docopy = "o"
            else: # target does not exist
                docopy = "j"
        else: # copy anyway
            docopy = "j"
        sourcefile = os.path.join(root, filename)
        #20260421 replace // at the beginning by \\ as windows interprets a slash in position 1 as "paramater follows"...
        if sourcefile.startswith("//"):
            sourcefile = re.sub(r"/", r"\\", sourcefile)
        targetfile = os.path.join(target_dir, target_prefix + filename)
        targetfile = re.sub(r"\\", "/", targetfile)
        dict_result_all[sourcefile] = targetfile # all matching files regardless of copy-status
    if docopy == "j" or docopy == "o":
        dict_result[sourcefile] = targetfile
    # dict_relpath is used by the delete script (undo copy) to remove subdirs which are empty after the
    # files have been deleted. Only files that are really copied ("j") can have created their subdir.
    # We register the subdir and all its parents (a, a/b, a/b/c); only the subdir itself counts the file.
    # The order does not matter here, the generator writes the deepest paths first.
    # the numbers dont affect the funcionality, they are just for information!
    if docopy == "j" and relpath:
        parts = relpath.split('/')
        for i in range(1, len(parts) + 1):
            dict_relpath.setdefault('/'.join(parts[:i]), 0)
        dict_relpath[relpath] += 1
    return sourcefile, targetfile, docopy, process