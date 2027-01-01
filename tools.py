# variables used by more than 1 class
import sys
import os
import configparser 
import re
import locale
import ctypes
import time
import operator
import threading
import queue
import socket
import ntpath
import copy
import subprocess, json
import shutil
import argparse
import inspect
import tkinter.messagebox as mb

import tkinter as tk
import tkinter.ttk as ttk
from tkinter.constants import *
from tkinter import filedialog as fd
from tkinter import messagebox
from tkinter import Scrollbar
from tkinter import ttk
from tkinter import Frame
from tkinter import Label
from tkinter import Canvas
from tkinter import Menu
from tkinter.font import Font
import Tooltip as TT

from time import gmtime, strftime

from datetime import datetime, timezone
from PIL import Image, ImageTk, ExifTags
import hashlib
from io import BytesIO

# checks file type from content not from suffix
try:
    from magical_py import FileKind, detect
except ImportError:
    FileKind = None
    detect = None
    print(f"WARNING: magical_py not found, detection of Image types will not work. Pleas run 'pip install magical_py'")

"""
Aliasse
"""
Inner = dict[str, str]
Metadata = dict[str, Inner]



INCLUDE = 1
EXCLUDE = 2

# Encoding für die internen cmd-Dateien (copy/delete/delrelpath).
# Muss in Schreiber (Dateimeister_support.write_cmdfile) und Leser
# (Dateimeister_exec) identisch sein - die Dateien werden ausschließlich
# App-intern verwendet.
CMD_FILE_ENCODING = "utf-8"

# some colors...
_bgcolor = 'grey90'
_bgcolor_dbg = 'green'
_fgcolor = 'black'

def get_first_frame(video_path: str) -> Image.Image:
    """Extrahiert den ersten Frame eines Videos und gibt ihn als PIL Image zurück."""
    result = subprocess.run(
        [
            "ffmpeg", "-i", video_path,
            "-frames:v", "1",
            "-f", "image2pipe",
            "-vcodec", "png",
            "-"
        ],
        capture_output=True,
        check=True,
    )
    return Image.open(BytesIO(result.stdout))


# some universal functions
def count_files_top(path):
    with os.scandir(path) as it:
        return sum(1 for entry in it if entry.is_file())

def count_files_recursive(path, prune=None):
    """Zaehlt Dateien rekursiv. prune(root, dirs) darf dirs in-place kuerzen (wie im Scan),
    damit die Gesamtzahl fuer den Fortschrittsbalken zu den tatsaechlich gescannten Ordnern passt."""
    total = 0
    for root, dirs, files in os.walk(path):
        if prune:
            prune(root, dirs)
        total += len(files)
    return total


# Mapping: erkannte FileKinds -> (Typname, empfohlener process_type)
# None als process_type = nicht verarbeitbar / kein Bild
_IMAGE_KIND_MAP = {}
if FileKind is not None:
    _IMAGE_KIND_MAP = {
        FileKind.Png:    ("PNG",    "JPEG"),
        FileKind.Jpg:    ("JPEG",   "JPEG"),
        FileKind.GIF:    ("GIF",    "JPEG"),
        FileKind.WEBP:   ("WEBP",   "JPEG"),
        FileKind.Bitmap: ("BMP",    "JPEG"),
        FileKind.Tiff:   ("TIFF",   "JPEG"),
        FileKind.IsoMedia:               ("MP4/MOV", "VIDEO"),
        FileKind.MatroskaMediaContainer: ("MKV/WEBM", "VIDEO"),
        FileKind.MpegProgramStream:      ("MPG",     "VIDEO"),
    }

# only these suffixes are canditates for further investigation. .txt will not be checked forinstance
POSSIBLE_IMAGE_SUFFIXES = {
    # Standard-Bildformate
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".tif", ".tiff", ".bmp",

    # RAW-Formate
    ".nef", ".nrw",
    ".cr2", ".cr3",
    ".arw", ".srf", ".sr2",
    ".raf", ".orf", ".rw2",
    ".pef", ".dng", ".rwl",
    ".srw", ".3fr", ".fff",

    # Videoformate
    ".avi", ".mp4", ".mov", ".mkv", ".webm",
    ".mpg", ".mpeg", ".m4v", ".mts", ".m2ts",
    ".3gp",
}

def is_processable_image(path: str):
    """Prueft, ob path eine Datei ist, die Dateimeister prinzipiell verarbeiten koennte.

    Rueckgabe: (True, typname, process_type) bei Erfolg,
               (False, None, None) wenn keine verarbeitbare Image-/Videodatei.
    """

    # 0. Endung pruefen
    suffix = os.path.splitext(path)[1].lower()
    if suffix not in POSSIBLE_IMAGE_SUFFIXES:
        return (False, None, None)

    # 1. Magic-Bytes-Erkennung
    if detect is not None:
        try:
            kind = detect(path)
        except OSError:
            kind = None

        # TIFF zuerst auf RAW pruefen (z.B. Nikon NEF)
        if kind == FileKind.Tiff:
            try:
                import rawpy
                with rawpy.imread(path):
                    return (True, "RAW", "RAW")
            except Exception:
                pass

        if kind is not None and kind in _IMAGE_KIND_MAP:
            typname, process_type = _IMAGE_KIND_MAP[kind]
            return (True, typname, process_type)

    # 2. AVI-Erkennung anhand des Datei-Headers
    try:
        with open(path, "rb") as f:
            header = f.read(12)

        if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
            return (True, "AVI", "VIDEO")
    except OSError:
        pass

    # 3. RAW-Fallback
    try:
        import rawpy
        with rawpy.imread(path):
            return (True, "RAW", "RAW")
    except Exception:
        pass

    return (False, None, None)

def create_widgets_from_dict(dict_widgets, parent, p_orientation, font, bgcolor): 
    """
    Create multiple widgets in a horizontal or vertical line inside a parent widget (usually a frame).
    Supported widget types include Button, Radiobutton, Entry and Label. Other widget types may work but must be tested first.
    Because mixed widget types are now supported, the function always fills the entire parent area.
    Offsets and sizes are normalized so that their total always equals 1.
    we calculate throughout with relative values
    RELH / RELW represent and the widget height when orientare the relative height / width of the widget

    If orientation is HORIZONTAL:
        - If widget height >= parent height, the widget height is clamped to the parent height.
        - If widget height < parent height, the widget is placed at the top (ANCHOR=START),
          bottom (ANCHOR=END), or vertically centered (ANCHOR=CENTER).

    If orientation is VERTICAL:
        - If widget width >= parent width, the widget width is clamped to the parent height.
        - If widget width < parent width, the widget is placed at the left (ANCHOR=START),
          right (ANCHOR=END), or horizontally centered (ANCHOR=CENTER).

    Title: we can define a title, e.g. for an Entry. The Syntax is:
        '<string>', <relsize>, <position>
        with: <string > = Text to be displayed, <relsize> = relative size within the space available for the widget, 
            <position> = one os START, END where START / END means Top / Bottom  if orientation = HORIZONTAL, left / right if orientation = VERTICAL

    For each widget, the following attributes are applied if provided:
        - VAR:variable name (assigned to the caller object)
        - OFFSET: space before Widget starts
        - RELW: relative width
        - RELH: relative height
        - ANCHOR: START / END /CENTER
        - TEXT:text
        - CALLBACK:callback
        - TT:tooltip
        - STATE:state
        - FONT:font
        - JUSTIFY:left, right,...
        - TITLE: string defining title (s.o.)
    
    for radiobuttons we check if associated variable RB_VAR and value RB_VALUE are given
    for checkbuttons we check if associated variable RB_VAR and value RB_VALUE and type RB_TYPE are given
    """
     
    # get stackframe of caller
    frame = inspect.currentframe().f_back
    # extract caller object (self)
    caller = frame.f_locals.get("self", None)
    debug = caller.debug

    num_widgets = 0
    sum_offsets = 0
    sum_widgets = 0
    if p_orientation.upper() == "HORIZONTAL":
        orientation = p_orientation.upper()
    elif p_orientation.upper() == "VERTICAL":
        orientation = p_orientation.upper()
    else:
        raise ValueError("{:s}.{:s}: {:s} {!r} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, "wrong orientation", p_orientation,
          "represents a hidden bug, do not catch this"))

    for i in dict_widgets:
        sum_offsets = sum_offsets + dict_widgets[i]["OFFSET"]
        if orientation == "HORIZONTAL":
            sum_widgets = sum_widgets + dict_widgets[i]["RELW"]
        else:
            sum_widgets = sum_widgets + dict_widgets[i]["RELH"]
        num_widgets += 1
        factor = 1 / (sum_offsets + sum_widgets)
    nextpos = 0 # we always fill the whole parent area
    for i in dict_widgets:
        # construct the widget in parent
        widget_cls = dict_widgets[i]["WIDGET"]
        if getattr(widget_cls, "__module__", "").startswith("tkinter.ttk"):
            b = widget_cls(parent)          # ttk-Widgets kennen "background" nicht, Farbe läuft über Styles
        else:
            b = widget_cls(parent, background = bgcolor)        
        # we have to find out if this widget is a radiobutton. if yes we need two special parameters: the variable associated with the group and the resp. value
        if dict_widgets[i]["WIDGET"] is tk.Radiobutton:
            if "RB_VAR" not in dict_widgets[i] or dict_widgets[i]["RB_VAR"] == "":
                raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "parameter not specified for radio button", "RB_VAR",
                  "represents a hidden bug, do not catch this"))
            if "RB_VALUE" not in dict_widgets[i] or dict_widgets[i]["RB_VALUE"] == "":
                raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "parameter not specified for radio button", "RB_VALUE",
                  "represents a hidden bug, do not catch this"))
            b.config(variable=dict_widgets[i]["RB_VAR"])
            b.config(value=dict_widgets[i]["RB_VALUE"], indicatoron = 0)
        # we have to find out if this widget is a checkbutton. if yes we need three special parameters: the variable associated with the widget, the type (e.g IntVar and the value)
        if dict_widgets[i]["WIDGET"] is tk.Checkbutton:
            if "RB_VAR" not in dict_widgets[i] or dict_widgets[i]["RB_VAR"] == "":
                raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "parameter not specified for check button", "RB_VAR",
                  "represents a hidden bug, do not catch this"))
            if "RB_TYPE" not in dict_widgets[i] or dict_widgets[i]["RB_TYPE"] == "":
                raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "parameter not specified for check button", "RB_TYPE",
                  "represents a hidden bug, do not catch this"))
            if "RB_VALUE" not in dict_widgets[i] or dict_widgets[i]["RB_VALUE"] == "":
                raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "parameter not specified for check button", "RB_VALUE",
                  "represents a hidden bug, do not catch this"))
            b.config(variable=dict_widgets[i]["RB_VAR"], anchor = "w")
            v = dict_widgets[i]["RB_TYPE"]()
            v.set(dict_widgets[i]["RB_VALUE"])
            setattr(caller, dict_widgets[i]["RB_VAR"], v)
            b.config(variable=v)
        # neu, z.B. direkt nach dem Radiobutton/Checkbutton-Block:
        if "VALUES" in dict_widgets[i] and dict_widgets[i]["VALUES"] is not None:
            b.config(values = dict_widgets[i]["VALUES"])

        t_text    = ""
        t_relsize = 0
        t_pos     = ""
        t_font = font # this is the default font if non is specified for the widget
        if "TITLE" in dict_widgets[i] and dict_widgets[i]["TITLE"] is not None:
            result = parse_title(dict_widgets[i]["TITLE"])
            if result is None:
                raise ValueError("{:s}.{:s}: line {!r} {:s} {!r} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "wrong expression", dict_widgets[i]["TITLE"],
                  "represents a hidden bug, do not catch this"))
            else:
                t_text, t_relsize, t_pos = result
                print("TITLE text:{:s}, relsize:{:f}, position:{:s}".format(t_text, t_relsize, t_pos)) if debug else True
            title_yn = 'y'
        else:
            title_yn = 'n'
        if "FONT" in dict_widgets[i] and dict_widgets[i]["FONT"] is not None: # if we have a font, we use it also for text-label 
            b.config(font=dict_widgets[i]["FONT"])
            t_font = dict_widgets[i]["FONT"]
            
        if orientation == "HORIZONTAL":
            offset = dict_widgets[i]["OFFSET"] * factor
            relh   = dict_widgets[i]["RELH"]
            relw   = dict_widgets[i]["RELW"] * factor
            size_available = relh # the size available
            if relh >= 1: 
                relh = 1
            if dict_widgets[i]["ANCHOR"] == "START":
                dist = 0
            elif dict_widgets[i]["ANCHOR"] == "END":
                dist = 1 - relh
            elif dict_widgets[i]["ANCHOR"] == "CENTER":
                dist = (1 - relh) / 2
            else:
                raise ValueError("{:s}.{:s}: line {!r} {:s} {!r} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "wrong ANCHOR", dict_widgets[i]["ANCHOR"],
                  "represents a hidden bug, do not catch this"))
            if title_yn == 'y': # create Label and correct some values
                # Example: relh = 0.8, t_relsize = 0.3, after correction relh = 0.56, t_relsize = 0.3 * 0.8 = 0.24. Sum is .56 + .24 = 0.8
                relh = relh * (1 - t_relsize) # relh (heihgt of widget) has to be shared with label
                t_relsize = t_relsize * size_available
                if t_pos.upper() == "START":
                    # create the label
                    l = tk.Label(parent, text = t_text, font = font, bg = parent["bg"])
                    l.place(relx = nextpos + offset, rely=dist, relheight=t_relsize, relwidth = relw)
                    # now adjust dist for placement of widget
                    dist += t_relsize
                elif t_pos.upper() == "END":
                    # create the label
                    l = tk.Label(parent, text = t_text, font = t_font, bg = parent["bg"])
                    l.place(relx = nextpos + offset, rely=dist + relh, relheight=t_relsize, relwidth = relw)
            b.place(relx = nextpos + offset, rely=dist, relheight=relh, relwidth = relw)
            nextpos += relw + offset
        else: # must be vertical, we have checked this already
            offset = dict_widgets[i]["OFFSET"] * factor
            relh   = dict_widgets[i]["RELH"] * factor 
            relw   = dict_widgets[i]["RELW"]
            size_available = relw # the size available
            if relw >= 1: 
                relw = 1
            if dict_widgets[i]["ANCHOR"] == "START":
                dist = 0
            elif dict_widgets[i]["ANCHOR"] == "END":
                dist = 1 - relw
            elif dict_widgets[i]["ANCHOR"] == "CENTER":
                dist = (1 - relw) / 2
            else:
                raise ValueError("{:s}.{:s}: line {!r} {:s} {!r} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
                  i, "wrong ANCHOR", dict_widgets[i]["ANCHOR"],
                  "represents a hidden bug, do not catch this"))
            if title_yn == 'y': # create Label and correct some values
                # Example: relw = 0.8, t_relsize = 0.3, after correction relw = 0.56, t_relsize = 0.3 * 0.8 = 0.24. Sum is .56 + .24 = 0.8
                relw = relw* (1 - t_relsize) # relw (width of widget) has to be shared with label
                t_relsize = t_relsize * size_available
                if t_pos.upper() == "START":
                    # create the label
                    l = tk.Label(parent, text = t_text, font = font, bg = parent["bg"])
                    l.place(relx = dist, rely=nextpos + offset, relheight=relh, relwidth = t_relsize)
                    # now adjust dist for placement of widget
                    dist += t_relsize
                elif t_pos.upper() == "END": # we have to leave place for the title above the widget
                    # create the label
                    l = tk.Label(parent, text = t_text, font = t_font, bg = parent["bg"])
                    l.place(relx = dist + relw, rely=nextpos + offset, relheight=relh, relwidth = t_relsize)
            b.place(relx = dist, rely=nextpos + offset, relheight=relh, relwidth = relw)
            nextpos += relh + offset
        if "TEXT" in dict_widgets[i] and dict_widgets[i]["TEXT"] is not None: 
            b.config(text=dict_widgets[i]["TEXT"])
        if "JUSTIFY" in dict_widgets[i] and dict_widgets[i]["JUSTIFY"] is not None: 
            b.config(justify=dict_widgets[i]["JUSTIFY"])
        if "CALLBACK" in dict_widgets[i] and dict_widgets[i]["CALLBACK"] is not None: 
            b.config(command=dict_widgets[i]["CALLBACK"])
        if "STATE" in dict_widgets[i] and dict_widgets[i]["STATE"] is not None: 
            b.config(state=dict_widgets[i]["STATE"])
        if "VAR" in dict_widgets[i] and dict_widgets[i]["VAR"] is not None: 
            setattr(caller, dict_widgets[i]["VAR"], b)
        else: #VAR must be given
            raise ValueError("{:s}.{:s}: line {!r} {:s} {:s} ({:s})".format(__name__, inspect.currentframe().f_code.co_name, 
              i, "parameter not specified", "VAR",
              "represents a hidden bug, do not catch this"))
        if "TT" in dict_widgets[i] and dict_widgets[i]["TT"] is not None: # we need a variable for the tooltip
            setattr(caller, dict_widgets[i]["VAR"] + "_tooltip", TT.ToolTip(b, dict_widgets[i]["TT"]))
 

def parse_title(s):
    # helper function for create_widgets_from_dict
    pattern = re.compile(r"^\s*(['\"])(.*?)\1\s*,\s*([0-9]*\.?[0-9]+)\s*,\s*(START|END)\s*$")
    m = pattern.match(s)
    if not m:
        return None
    text, relsize, pos = m.group(2), float(m.group(3)), m.group(4)
    return text, relsize, pos

def place_box_with_scrollbars(caller, frame, element, sb_h, sb_v, rw, d_n, d_e, d_s, d_w,
                              show_h=True, show_v=True):
    """
    this function places a listbox or other scrollable element in a given Frame with horizontal and vertical scrollbars
    element ist the element to be placed, sb_h and sb_v the scrollbars (horizonzal, vertical)
    d_n, d_e, d_s, d_w are the rel. distances from the frame borders (North, east, south, west.
    the box with the scrollbars fills the area in the frame completely.
    the relative width is given with respect to the listbox to be constructed, so we have to correct it according to its rel. width
    The height of the horizontal scrollbar is the same as the width of the vertical scrollbar
    on call the frame is given and the width of the vertical scrollbar.

    show_h / show_v: if False, the respective scrollbar is not placed and its
    space is given to the element. Both default to True (previous behaviour).
    """
    # scrollbar width as fraction of frame-width
    parent_width_in_pixel  = frame.winfo_width()
    parent_height_in_pixel = frame.winfo_height()
    element_width_in_pixel  = parent_width_in_pixel * (1 - d_w - d_e)
    element_height_in_pixel = parent_height_in_pixel * (1 - d_n - d_s)
    factor = parent_width_in_pixel / parent_height_in_pixel
    rel_size_sb_x = rw * element_width_in_pixel / parent_width_in_pixel
    rel_size_sb_y = rel_size_sb_x * factor # width relative to y

    if show_v:
        element_width = element_width_in_pixel / parent_width_in_pixel - rel_size_sb_x
    else:
        element_width = element_width_in_pixel / parent_width_in_pixel

    if show_h:
        element_height = element_height_in_pixel / parent_height_in_pixel - rel_size_sb_y
    else:
        element_height = element_height_in_pixel / parent_height_in_pixel

    element.place(relx = d_w, rely = d_n, relheight = element_height, relwidth = element_width, anchor = tk.NW)

    if show_h:
        sb_h.place(relx = d_w, rely = d_n + element_height, relheight = rel_size_sb_y,
                   relwidth = element_width, anchor = tk.NW)
    else:
        sb_h.place_forget()

    if show_v:
        sb_v.place(relx = d_w + element_width, rely = d_n, relheight = element_height,
                   relwidth = rel_size_sb_x, anchor = tk.NW)
    else:
        sb_v.place_forget()

""" 
does the same thing as place_box_with_scrollbars using grid
"""
def grid_box_with_scrollbars(frame, widget, hs, vs):
    frame.grid_rowconfigure(0, weight=1)
    frame.grid_columnconfigure(0, weight=1)

    widget.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")


# ------------------------------------------------------------------------------
# Verzeichnispruefung (auch fuer Netzlaufwerke): schnell und ohne die GUI zu blockieren
# ------------------------------------------------------------------------------
def _case_walk(path, lookup):
    """Ersetzt jede Komponente von path durch lookup(teilpfad) (= echte Schreibweise dieser Komponente;
    None oder eine Exception: Komponente bleibt, wie sie ist). Laufwerk bzw. UNC-Wurzel (Server und
    Freigabe) bleiben unveraendert. Plattformunabhaengig (ntpath), damit der Ablauf ohne Windows testbar ist."""
    p = path.replace('/', '\\')
    drive, rest = ntpath.splitdrive(p)
    prefix = drive + ('\\' if rest.startswith('\\') else '')
    done = []
    for name in [x for x in rest.split('\\') if x]:
        partial = prefix + '\\'.join(done + [name])
        try:
            real = lookup(partial)
        except Exception:
            real = None
        done.append(real if real else name)
    return prefix + '\\'.join(done)

_win_find = None    # (kernel32, WIN32_FIND_DATAW) - erst beim ersten Aufruf unter Windows aufgebaut

def _win_find_real_name(partial):
    """Echte Schreibweise der LETZTEN Komponente von partial (FindFirstFileW) oder None."""
    global _win_find
    if _win_find is None:
        class WIN32_FIND_DATAW(ctypes.Structure):
            _fields_ = [("dwFileAttributes", ctypes.c_uint32),
                        ("ftCreationTime", ctypes.c_uint32 * 2),
                        ("ftLastAccessTime", ctypes.c_uint32 * 2),
                        ("ftLastWriteTime", ctypes.c_uint32 * 2),
                        ("nFileSizeHigh", ctypes.c_uint32),
                        ("nFileSizeLow", ctypes.c_uint32),
                        ("dwReserved0", ctypes.c_uint32),
                        ("dwReserved1", ctypes.c_uint32),
                        ("cFileName", ctypes.c_wchar * 260),
                        ("cAlternateFileName", ctypes.c_wchar * 14)]
        k32 = ctypes.WinDLL("kernel32", use_last_error = True)   # eigene Instanz: ctypes.windll nicht veraendern
        k32.FindFirstFileW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(WIN32_FIND_DATAW)]
        k32.FindFirstFileW.restype = ctypes.c_void_p
        k32.FindClose.argtypes = [ctypes.c_void_p]
        _win_find = (k32, WIN32_FIND_DATAW)
    k32, data_cls = _win_find
    data = data_cls()
    handle = k32.FindFirstFileW(partial, ctypes.byref(data))
    if handle is None or handle == ctypes.c_void_p(-1).value:   # INVALID_HANDLE_VALUE
        return None
    k32.FindClose(handle)
    return data.cFileName

def true_case_path(path):
    """Liefert den Pfad in der Schreibweise, wie sie im Dateisystem steht (nur Windows noetig:
    dort ist der Key-Pfad aus der Listbox kleingeschrieben, die cmd-Files brauchen aber die echte
    Schreibweise). Existiert der Pfad nicht oder geht etwas schief: unveraendert zurueck."""
    if sys.platform != "win32" or not path:
        return path
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetLongPathNameW(os.path.normpath(path), buf, len(buf))
        if 0 < n < len(buf):
            p = buf.value
            # GetLongPathName korrigiert nicht zuverlaessig jede Komponente (die letzte blieb in der
            # uebergebenen Schreibweise) -> jede Komponente einzeln beim Dateisystem nachfragen
            try:
                p = _case_walk(p, _win_find_real_name)
            except Exception:
                pass
            if len(p) > 1 and p[1] == ':':
                p = p[0].upper() + p[1:]          # Laufwerksbuchstabe gross
            return p.replace('\\', '/')           # wie bisher mit / weiterarbeiten
    except Exception:
        pass
    return path
    
def _unc_host(path):
    """Rechnername, wenn path auf einer Netzwerkfreigabe liegt (UNC-Pfad oder gemapptes Laufwerk), sonst None."""
    if sys.platform != "win32" or not path:
        return None
    p = path.replace('/', '\\')
    host = None
    if p.startswith('\\\\'):
        host = p[2:].split('\\')[0]
    elif len(p) >= 2 and p[1] == ':':
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(len(buf))
            if ctypes.windll.mpr.WNetGetConnectionW(p[:2], buf, ctypes.byref(size)) == 0:
                remote = buf.value
                if remote.startswith('\\\\'):
                    host = remote[2:].split('\\')[0]
        except Exception:
            return None
    # Sonderformen (\\?\, WebDAV mit @SSL, IPv6-Literal) nicht vorab testen
    if not host or host in ('?', '.') or '@' in host or host.lower().endswith('.ipv6-literal.net'):
        return None
    return host

def host_reachable(host, timeout = 2.0):
    """Schneller Erreichbarkeitstest des Fileservers (SMB-Port 445, ersatzweise 139)."""
    for port in (445, 139):
        try:
            with socket.create_connection((host, port), timeout = timeout):
                return True
        except OSError:
            continue
    return False

def isdir_fast(path):
    """Wie os.path.isdir, aber bei Netzwerkfreigaben mit vorgeschaltetem Kurztest: ist der Server nicht
    erreichbar, kommt das Ergebnis nach ca. 2-4 s statt nach dem langen Windows-Timeout."""
    host = _unc_host(path)
    if host is not None and not host_reachable(host):
        return False
    return os.path.isdir(path)

def isfile_fast(path):
    """Wie isdir_fast, aber fuer Dateien (os.path.isfile)."""
    host = _unc_host(path)
    if host is not None and not host_reachable(host):
        return False
    return os.path.isfile(path)

class DirChecker:
    """Existenzpruefung von Verzeichnissen im Hintergrund, damit nicht erreichbare Netzlaufwerke
    (langer Windows-Timeout) die Tk-Oberflaeche nicht blockieren.
    Pro Anwendung eine Instanz: DirChecker(root). Alle Callbacks laufen im Tk-Hauptthread.
      cache   : Verzeichnis (= Listbox-Text) -> existiert? (Ergebnisse bisheriger Pruefungen)
      pending : Verzeichnis -> Callbacks einer gerade laufenden Pruefung"""
    def __init__(self, root, debug = False):
        self.root = root
        self.debug = debug
        self.cache = {}
        self.pending = {}

    def check_bg(self, d, callback, isfile = False):
        """Existenzpruefung in einem Hintergrund-Thread; callback(ok) laeuft im Tk-Hauptthread.
        Laeuft fuer d schon eine Pruefung (z.B. vom Start), wird callback nur angehaengt: die Wartezeit
        beginnt dann nicht von vorn. Netzwerkpfade: siehe isdir_fast."""
        if d in self.pending:
            self.pending[d].append(callback)
            return
        self.pending[d] = [callback]
        q = queue.Queue()

        def worker():
            try:
                ok = isfile_fast(d) if isfile else isdir_fast(d)
            except Exception:
                ok = False
            q.put(ok)

        def poll():
            try:
                if not self.root.winfo_exists():
                    return
                try:
                    ok = q.get_nowait()
                except queue.Empty:
                    self.root.after(50, poll)
                    return
                for cb in self.pending.pop(d, []):
                    cb(ok)
            except tk.TclError:                 # Fenster wurde inzwischen geschlossen
                return

        threading.Thread(target = worker, daemon = True).start()
        self.root.after(20, poll)

    def mark(self, lb, d, ok):
        """Ergebnis einer Pruefung merken und den Listbox-Eintrag entsprechend einfaerben."""
        self.cache[d] = ok
        for i in range(lb.size()):
            if lb.get(i) == d:
                lb.itemconfig(i, fg = "black" if ok else "gray")

    def check_on_select(self, lb, name, parent = None, title = "showerror", isfile = False):
        """Wird beim Anklicken eines Listbox-Eintrags aufgerufen. Bekannt nicht vorhandene Eintraege
        werden sofort abgelehnt (kein Warten auf den Netz-Timeout); ansonsten laeuft die Pruefung im
        Hintergrund, und der Eintrag wird ggf. nachtraeglich wieder abgewaehlt.
        parent/title: fuer die Fehlermeldung, isfile=True: Eintraege sind Dateien statt Verzeichnisse."""
        sel = lb.curselection()
        if not sel:
            return
        index = sel[0]
        d = lb.get(index) # because listbox has single selection
        print("current selection is: " + d + " INDEX: " + str(index)) if self.debug else True

        def show_error():
            kw = {"parent": parent} if parent is not None else {}
            messagebox.showerror(title, name + ": " + d + " does not exist, choose another one", **kw)

        if self.cache.get(d) is False:
            lb.selection_clear(index) # dont select, MessageBox
            show_error()
            # im Hintergrund neu pruefen: ist das Laufwerk wieder da, wird der Eintrag wieder schwarz
            self.check_bg(d, lambda ok: self.mark(lb, d, ok), isfile)
            return

        def done(ok):
            self.mark(lb, d, ok)
            if not ok:
                for i in range(lb.size()):
                    if lb.get(i) == d and i in lb.curselection():
                        lb.selection_clear(i)
                show_error()
        self.check_bg(d, done, isfile)

    def check_list(self, lb, label, dirs, isfile = False):
        """Prueft die Existenz der Verzeichnisse parallel im Hintergrund (siehe check_bg).
        Nicht existierende Eintraege werden in der Listbox ausgegraut. Das Label bekommt den ersten
        existierenden Eintrag (= zuletzt benutzt), sobald alle davor stehenden Eintraege geprueft sind -
        aber nur, wenn der Benutzer das Label inzwischen nicht selbst geaendert hat.
        label = None: nur Ausgrauen. isfile=True: Eintraege sind Dateien statt Verzeichnisse."""
        initial_text = label.cget('text') if label is not None else None
        order = list(dirs)
        results = {}
        state = {"label_done": False}

        def choose_label():
            if label is None or state["label_done"]:
                return
            for d in order:
                if d not in results:
                    return                      # ein weiter oben stehender Eintrag ist noch offen
                if results[d]:
                    state["label_done"] = True
                    if label.cget('text') == initial_text:   # Benutzer hat nichts anderes gewaehlt
                        label.config(text = d)
                    return
            state["label_done"] = True          # keiner existiert

        def on_result(d, ok):
            results[d] = ok
            self.mark(lb, d, ok)        # Cache + Einfaerben
            choose_label()

        for d in order:
            self.check_bg(d, lambda ok, d = d: on_result(d, ok), isfile)

    def select_in_listbox(self, lb, directory):
        """Zeigt directory in der Listbox (neu ganz oben, falls noch nicht vorhanden) und selektiert es."""
        norm = re.sub(r'\\', '/', directory).lower()
        items = [re.sub(r'\\', '/', lb.get(i)).lower() for i in range(lb.size())]
        if norm in items:
            idx = items.index(norm)
        else:
            lb.insert(0, norm)   # Liste ist nach usedate absteigend sortiert: neu = oben
            idx = 0
        self.cache[lb.get(idx)] = True   # kam aus dem Dateidialog, existiert also
        lb.itemconfig(idx, fg="black")   # evtl. vorher ausgegraut, weil das Verzeichnis fehlte
        lb.selection_clear(0, END)
        lb.selection_set(idx)
        lb.see(idx)


# some attributes will be added from inifile-processing
class Globals:
    imagetype = ""
    imagetypes_selected = []    # NEU: semantische Typen in Auswahl-Reihenfolge (Klick-Reihenfolge)
    generated = False # set to true if generated, set to false after selection of camera
    screen_width = 0
    screen_height = 0
    gap = 10
    dict_thumbnails = {}
    dict_duplicates = {}
    list_result_diatisch = []
    resized = False # only temporary set to True on resize window
    eventManager = None
    thumbnails = {}
    files_for_exec = 0

def info_box(nachricht = None, level="info", parent = None):
    """
    Zeigt eine Box mit Source-Infos an.
    level: "info", "warnung" oder "fehler" (beendet Programm)
    """
    caller = inspect.currentframe().f_back
    datei = os.path.basename(caller.f_code.co_filename)
    zeile = caller.f_lineno
    funktion = caller.f_code.co_name
    parent = parent
    
    # Herkunft zusammenbauen
    klasse = caller.f_locals.get('self').__class__.__name__ + "." if 'self' in caller.f_locals else ""
    source_info = f"\n\n[Ort: {datei} -> {klasse}{funktion}() -> Zeile {zeile}]"
    
    voller_text = f"{nachricht}{source_info}"

    if level.lower() == "fehler":
        mb.showerror("Kritischer Fehler", voller_text, parent = parent)
        sys.exit()  # Beendet das Programm sofort
    elif level.lower() == "warnung":
        mb.showwarning("Warnung", voller_text, parent = parent)
    else:
        mb.showinfo("Information", voller_text, parent = parent)

"""
this method determines if an object with item id is (partially) visible on the canvas - or scrolded away, for instance
returns true if partially visible othewise false
"""
def is_visible(canvas, item):
    bbox = canvas.bbox(item)
    if bbox is None:
        info_box(f"object {item} does not exist")  # object does not exist
        return False
    x1, y1, x2, y2 = bbox

    vx1 = canvas.canvasx(0)
    vy1 = canvas.canvasy(0)
    vx2 = canvas.canvasx(canvas.winfo_width())
    vy2 = canvas.canvasy(canvas.winfo_height())

    # overlap of rectangles
    return not (x2 < vx1 or x1 > vx2 or y2 < vy1 or y1 > vy2)

""" 
20260915 keeps a dict of event_names, values are list of functions to be called when event is fired
listeners must call bind, giving the event_name and a callback-function
when the listener is destroyed it must call unbind to prevent the event manager from calling a function from no more existing object
when someone wants to trigger the manager it must call generate with an event of appropriate type which is passed to callback functions
"""
class EventManager:

    def __init__(self):
        self.listeners = {}

    def bind(self, event_name, callback):
        if event_name not in self.listeners:
            self.listeners[event_name] = []

        self.listeners[event_name].append(callback)

    def unbind(self, event_name, callback):
        if event_name in self.listeners:
            if callback in self.listeners[event_name]:
                self.listeners[event_name].remove(callback)

            if not self.listeners[event_name]:
                del self.listeners[event_name]

    def generate(self, event_name, event): # iterate over COPY of list to cope with parallel bind / unbind / generate
        for callback in list(self.listeners.get(event_name, [])):
            callback(event)
 
""" 
events with their data are passed to EventManager, which calls the registrated listeners
"""
# file state (include / exclude) changes
class FileStateEvent:
    def __init__(self, filename: str, state: int, do_historize: bool = True):
        self.filename = filename
        self.state = state
        self.do_historize = do_historize        
"""
window is closing
works in both directions: 
if FS is closed caller deletes from dict filename -> FS if FS is (not == !) event.obj 
if Parent is closed, FS closes itself if parent is event.obj 
"""          
class ClosingEvent:
    def __init__(self, filename: str, obj: object):
        self.filename = filename
        self.obj = obj # an object of Type MyFSImage or MyFSVideo or Dateimeister_support or Dateimeister_duplicates
            

class FSActionEvent:
    """Fired by the button of an FSImage window which does not toggle INCLUDE / EXCLUDE but
    asks its owner for an action (e.g. Diatisch: copy source image / delete target image).
    The owner decides what to do and closes the window.

    filename:  file shown in the window
    obj:       the FSImage window which fired the event
    """
    def __init__(self, filename: str, obj: object):
        self.filename = filename
        self.obj = obj

class PrintRequestEvent:
    """Wird gefeuert, wenn irgendwo ein Druckwunsch entsteht.
    Die zentrale Drucklogik (Dateimeister_support) verarbeitet ihn.

    filename:  vollständiger Pfad der zu druckenden Datei
    source:    das Objekt, das den Request ausgelöst hat (FSImage, FSVideo,
               MyDuplicates, Dateimeister_support, ...) - dient nur zur
               Unterscheidung / zum Debuggen
    """
    def __init__(self, filename: str, source: object = None):
        self.filename = filename
        self.source = source

class CameraChangedEvent:
    """released when Dateimeister_camera changes a camera.
    camera:    name of the camera in uper case which is changed
    source:    object which releases the event (FSImage, FSVideo,
               MyDuplicates, Dateimeister_support, Dateimeister_camera...)
    """
    def __init__(self, camera: str, source: object = None):
        self.camera = camera
        self.source = source

class ModifiedFileAddedEvent:
    """Fired by an FSImage window after it saved a modified image as a new file.
    filename:          original file shown in the FSImage window (FSImage.file)
    modified_filename: full path of the newly created modified file
    source:            the FSImage window which fired the event
    video_filename:    path of the video the still originated from (set for stills opened from FSVideo), else None/empty
    """
    def __init__(self, filename: str, modified_filename: str, source: object = None, video_filename: str = None):
        self.filename = filename
        self.modified_filename = modified_filename
        self.source = source
        self.video_filename = video_filename


class BusyDialog:
    def __init__(self, root, title="Bitte warten", text="Vorgang läuft…",
                 position="NW", relative_to="screen"):

        self.root = root
        self.cancelled = False

        self.dialog = tk.Toplevel(root)
        self.dialog.title(title)
        self.dialog.geometry("480x240")
        self.dialog.resizable(False, False)

        # Modal
        self.dialog.transient(root)
        self.dialog.grab_set()

        # Cursor
        self.dialog.config(cursor="watch")
        root.config(cursor="watch")

        # Text
        self.label_text = tk.Label(self.dialog, text=text)
        self.label_text.pack(pady=10)

        # Fortschrittsbalken
        self.progress = ttk.Progressbar(
            self.dialog,
            orient="horizontal",
            length=250,
            mode="determinate"
        )
        self.progress.pack(pady=5)

        # Prozentanzeige
        self.label_progress = tk.Label(self.dialog, text="0 %")
        self.label_progress.pack()

        # Abbrechen-Knopf
        self.button_cancel = tk.Button(
            self.dialog,
            text="Abbrechen",
            command=self._cancel
        )
        self.button_cancel.pack(pady=10)

        # Größe an den tatsächlichen Inhalt anpassen
        self.dialog.update_idletasks()
        req_w = self.dialog.winfo_reqwidth()
        req_h = self.dialog.winfo_reqheight()

        width = max(480, req_w)
        height = max(240, req_h)

        self.dialog.geometry(f"{width}x{height}")
        self.dialog.update_idletasks()

        # Bezugsbereich bestimmen
        if relative_to.lower() == "screen":
            x = 0
            y = 0
            area_width = self.dialog.winfo_screenwidth()
            area_height = self.dialog.winfo_screenheight()

        elif relative_to.lower() == "root":
            x = root.winfo_rootx()
            y = root.winfo_rooty()
            area_width = root.winfo_width()
            area_height = root.winfo_height()

        else:
            raise ValueError("relative_to muss 'screen' oder 'root' sein")

        # Positionen
        positions = {
            "NW":     (0,   0),
            "N":      (0.5, 0),
            "NE":     (1,   0),
            "W":      (0,   0.5),
            "CENTER": (0.5, 0.5),
            "E":      (1,   0.5),
            "SW":     (0,   1),
            "S":      (0.5, 1),
            "SE":     (1,   1),
        }

        try:
            px, py = positions[position.upper()]
        except KeyError:
            raise ValueError(f"Ungültige Position: {position}")

        pos_x = x + int((area_width - width) * px)
        pos_y = y + int((area_height - height) * py)

        self.dialog.geometry(f"+{pos_x}+{pos_y}")

        self.dialog.update()

    def _cancel(self):
        self.cancelled = True

    def update_progress(self, current, total):
        percent = int(current / total * 100)

        # Fortschrittsbalken aktualisieren
        self.progress["value"] = percent

        # Text aktualisieren
        self.label_progress.config(text=f"{percent} %   ({current} / {total})")

        # GUI aktualisieren
        self.dialog.update()

    def close(self):
        self.dialog.destroy()
        self.root.config(cursor="")
        self.root.update()

class RestartableTimer:
    def __init__(self, root, interval_ms, callback):
        self.root = root
        self.interval_ms = interval_ms
        self.callback = callback
        self._timer_id = None

    def start(self):
        self.cancel()  # Falls bereits laufend, abbrechen
        self._timer_id = self.root.after(self.interval_ms, self._execute)

    def cancel(self):
        if self._timer_id is not None:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None

    def _execute(self):
        self._timer_id = None
        self.callback()
        
class MyThumbnail:
    #image = "" # hier stehen Klassenvariablen, im Gegensatz zu den Instanzvariablen

    def __init__(
        self,
        image,
        pmain,
        start,
        end,
        file,
        mts,
        showfile,
        id,
        text_id,
        rect_id,
        frameids,
        lineno,
        player,
        duplicate,
        canvas,
        targetfile,
        process_type,
        text=None,
        parent=None,
        tooold=False,
    ):

        self.main = pmain
        self.image = image
        self.start = start
        self.end   = end
        self.file = file
        self.mts  = mts
        self.showfile = showfile
        self.image_id = id
        self.state_id_text = text_id
        self.state_id_rect = rect_id
        self.frameids = frameids
        self.lineno = lineno
        self.player = player 
        self.targetfile = targetfile
        self.fsimage = None
        self.dupl = None
        self.state = INCLUDE
        self.canvas = canvas
        self.text = text
        self.parent = parent
        self.duplicate = duplicate
        self.tooold = tooold
        self.broken = False  # Datei nicht lesbar (defektes Bild/Video): keine Detailansicht, kein Druck
        # process_type is the configured processing type from the xml (JPEG, USE_JPEG, VIDEO, RAW)
        # and the only type information of a thumbnail. Everything else derives from it:
        # is_video() / is_raw(), and STILL is simply everything that is neither of them.
        self.process_type = process_type.upper() if process_type else None
        
        self.frame_selected = False # selected = red text line + dotted frame. Must exist before the first setState(); set only via set_selected()
        self.setState(self.state)
        if self.text is not None: # main window: frames are created visible by the caller, hide them until selected
            self.show_hide_frame() # (thumbnails without text, e.g. in the duplicates window, keep their frames as before)

        statinfo = os.stat(file)
        st_ctime = statinfo.st_ctime
        st_mtime = statinfo.st_mtime
        self.filectime = datetime.fromtimestamp(st_ctime).strftime('%Y-%m-%d %H:%M')
        self.filemtime = datetime.fromtimestamp(st_mtime).strftime('%Y-%m-%d %H:%M')
        self.filesize  = os.stat(file).st_size/(1024*1024.0) 
        self.metadata: Metadata = {
            "EXIF": {},
            "GPS": {},
            "Video": {},
            "File": {},
            "General": {}
        }        
        self.metadata_read = False
        

    def set_metadata(self) -> None:
        # Bereits geladen?
        if self.metadata_read:
            return

        path = self.file
        if not os.path.exists(path):
            self.metadata_read = True
            return

        # -----------------------------
        # FOTO: sinnvolle EXIF-Daten
        # -----------------------------
        if not (self.is_video() or self.is_raw()): # STILL: alles, was weder Video noch RAW ist
            ex = self.extract_useful_exif(path)
            for k, v in ex.items():
                self.metadata["EXIF"][k] = v

        # -----------------------------
        # VIDEO: sinnvolle Video-Daten
        # -----------------------------
        elif self.is_video():
            vmeta = self.extract_useful_video_metadata(path)
            for k, v in vmeta.items():
                self.metadata["Video"][k] = v

        # -----------------------------
        # RAW: Metadaten ueber rawpy
        # -----------------------------
        elif self.is_raw():
            import rawpy_loader
            raw_meta = rawpy_loader.load_raw_metadata(path)
            for cat, entries in raw_meta.items():
                self.metadata.setdefault(cat, {}).update(entries)

        # -----------------------------
        # Datei-Infos (fuer alle)
        # -----------------------------
        try:
            stat = os.stat(path)
            self.metadata["File"]["Size"] = str(stat.st_size)
            self.metadata["File"]["Modified"] = datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')
        except Exception as e:
            self.metadata["File"]["Error"] = str(e)

        # Fertig
        self.metadata_read = True

    def extract_useful_exif(self, path: str) -> dict[str, str]:
        useful: dict[str, str] = {}

        try:
            img = Image.open(path)
            exif = img.getexif()
            if not exif:
                return useful

            tag_map = {v: k for k, v in ExifTags.TAGS.items()}

            def get(tag_name: str):
                tag_id = tag_map.get(tag_name)
                if tag_id in exif:
                    return str(exif[tag_id])
                return None

            if (v := get("FNumber")):
                useful["Aperture"] = f"f/{v}"

            if (v := get("ExposureTime")):
                useful["Exposure Time"] = v

            if (v := get("ISOSpeedRatings")):
                useful["ISO"] = v

            if (v := get("FocalLength")):
                useful["Focal Length"] = v

            if (v := get("Model")):
                useful["Camera Model"] = v

            if (v := get("DateTimeOriginal")):
                useful["Original Date"] = v

            if (v := get("ExposureBiasValue")):
                useful["Exposure Bias Value"] = v

            if (v := get("WhiteBalance")):
                useful["White Balance"] = v

            if (v := get("Orientation")):
                useful["Orientation"] = v

            w, h = img.size
            useful["Width"] = str(w)
            useful["Height"] = str(h)

        except Exception:
            pass

        return useful

    def extract_useful_video_metadata(self, path: str) -> dict[str, str]:
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries",
            "stream=codec_name,width,height,avg_frame_rate,bit_rate,display_aspect_ratio,color_space:format=duration",
            "-print_format", "json",
            path
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        data = json.loads(result.stdout)

        meta: dict[str, str] = {}

        fmt = data.get("format", {})
        if "duration" in fmt:
            meta["Duration"] = fmt["duration"]

        streams = data.get("streams", [])
        if streams:
            s = streams[0]

            if "codec_name" in s:
                meta["Codec"] = s["codec_name"]

            if "width" in s and "height" in s:
                meta["Resolution"] = f"{s['width']}×{s['height']}"

            if "avg_frame_rate" in s and s["avg_frame_rate"] != "0/0":
                meta["Framerate"] = s["avg_frame_rate"]

            if "bit_rate" in s:
                meta["Bitrate"] = s["bit_rate"]

            if "display_aspect_ratio" in s:
                meta["Display Aspect Ratio"] = s["display_aspect_ratio"]

            if "color_space" in s:
                meta["Color Space"] = s["color_space"]

            if "rotation" in s.get("tags", {}):
                meta["Rotation"] = s["tags"]["rotation"]

        return meta
    
    def get_metadata(self) -> Metadata | None:
        True

    def get_filectime(self):
        return self.filectime
        
    def get_filemtime(self):
        return self.filemtime
        
    def get_filesize(self):
        return self.filesize
                
    def updateIds(self, text_id, rect_id, frameids): #necessary after sort when thumbnail is reused, but items in canvas are created new
        self.state_id_text = text_id
        self.state_id_rect = rect_id
        self.frameids = frameids

    def getImage(self):
        #print("*** retrieve Image ")
        return self.image    

    def setImage(self, image):
        #print("*** retrieve Image ")
        self.image = image    

    def is_broken(self):
        return self.broken

    def set_broken(self, b):
        self.broken = bool(b)

    def is_video(self):
        """Abspielbares Video: als VIDEO konfiguriert und lesbar. Ein defektes Video (is_broken) wird nur als
        blauer Platzhalter angezeigt und zaehlt deshalb nicht als Video (kein Player, keine Detailansicht)."""
        return self.process_type == "VIDEO" and not self.broken

    def is_raw(self):
        """RAW-Datei. Gilt auch dann, wenn im Canvas nur ein JPEG-Fallback angezeigt wird: die Datei selbst
        ist RAW und die Detailansicht soll sie als RAW oeffnen."""
        return self.process_type == "RAW"

    def get_process_type(self):
        return self.process_type    

    def set_process_type(self, t):
        self.process_type = t.upper() if t else None    


    def setPlayer(self, p):
        self.player = p

    def delete_player(self):
        if self.player:
            self.player.pstop()
            self.player.destroy()
            del self.player
            self.player = None
        
    def setStart(self, start):
        self.start = start   

    def getStart(self):
        return self.start    

    def setEnd(self, end):
        self.end = end   

    def getEnd(self):
        return self.end    

    def getFile(self):
        return self.file    
    def getShowfile(self):
        return self.showfile    

    def setId(self, id):
        self.image_id = id    
    def getId(self):
        return self.image_id    

    def set_tooold(self, tooold):
        self.tooold = tooold    
    def get_tooold(self):
        return self.tooold    

    def getDuplicate(self):
        return self.duplicate    

    def setState(self, state: int = 0, caller:callable = None) -> bool:
        if state != self.state:
            state_changed = True
        else:
            state_changed = False
        self.state = state # neuer Status
        if self.text is not None:
            # change line in text
            # die Textzeile beschaffen
            lstart = "%d.0" % (self.lineno)
            lend   = "%d.0 lineend" % (self.lineno)
            # tindex = "%d.0, %d.0 lineend" % (lineno, lineno + 1)
            line    = self.text.get(lstart, lend)
            #print ("Retrieved Textline: " + line)
        if self.state == INCLUDE:
            self.canvas.itemconfigure(self.state_id_text, state='hidden')
            self.canvas.itemconfigure(self.state_id_rect, state='hidden')
            if self.text is not None:
                linenew = line
                linenew = re.sub(rf"{Globals.uncomment}", '', linenew)
                self.text.delete(lstart, lend) # without delete / insert highlighttag does not work. Bug in Python?
                self.text.insert(lstart, line)
                self.text.tag_add("include", lstart, lend) # normal foreground
                self._apply_text_tag() # keep selection as it is
        if self.state == EXCLUDE and state_changed:
            self.canvas.itemconfigure(self.state_id_text, state='normal')
            self.canvas.itemconfigure(self.state_id_rect, state='normal')
            if self.text is not None:
                linenew = line
                linenew = re.sub(r"^", f"{Globals.uncomment}", linenew)
                self.text.delete(lstart, lend) # without delete / insert highlighttag does not work. Bug in Python?
                self.text.insert(lstart, line)
                self.text.tag_add("exclude", lstart, lend) # exclude foreground(grey)
                self._apply_text_tag() # keep selection as it is
        return state_changed
    def getState(self):
        return self.state   

    def getLineno(self):
        return self.lineno    

    def setLineno(self, lineno):
        self.lineno = lineno 
        
    def _apply_text_tag(self):
        """Tag the text line of this thumbnail: include / exclude x selected / not selected.
        Touches only this line, never the lines of other thumbnails."""
        if self.text is None:
            return
        lstart = "%d.0" % (self.lineno)
        lend   = "%d.0 lineend" % (self.lineno)
        line   = self.text.get(lstart, lend)
        # without delete / insert tag_add will not work. Bug in tkinter?
        self.text.delete(lstart, lend)
        self.text.insert(lstart, line)
        prefix = "select_" if self.frame_selected else "normal_"
        self.text.tag_add(prefix + ("include" if self.getState() == INCLUDE else "exclude"), lstart, lend)

    def set_selected(self, selected, scroll = False):
        """(De)select THIS thumbnail only: text line colour and dotted frame. Other thumbnails are not touched.
        The selection as a whole is managed in Dateimeister_support (selection set)."""
        self.frame_selected = bool(selected)
        self._apply_text_tag()
        self.show_hide_frame()
        if scroll:
            self.scroll_text_to_line()

    def scroll_text_to_line(self):
        if self.text is None:
            return
        lstart = "%d.0" % (self.lineno)
        self.text.see(lstart)
        lineinfo = self.text.dlineinfo(lstart)
        if lineinfo is not None:
            self.text.yview_scroll(lineinfo[1], 'pixels')

    def show_hide_frame(self):
        # only the own frame: other thumbnails may be selected, too
        state = 'normal' if self.frame_selected else 'hidden'
        for frameid in self.frameids:
            self.canvas.itemconfigure(frameid, state = state)
 
    def getTargetfile(self):
        return self.targetfile   

    def getPlayer(self):
        return self.player   
    
    def __del__(self):
        if self.player is not None:
            self.player.pstop()
            del self.player
        width = self.end -self.start 
        #print("*** Deleting MyThumbnail-Objekt. " + self.file + " lineno in cmdfile " + str(self.lineno))

# The following code is added to facilitate the Scrolled widgets
class AutoScroll(object):
    '''Configure the scrollbars for a widget.'''
    def __init__(self, master):
        try: #if which vertical scrolling is not supported...
            vsb = ttk.Scrollbar(master, orient='vertical', command=self.yview)
        except:
            pass
        hsb = ttk.Scrollbar(master, orient='horizontal', command=self.xview)
        try:
            self.configure(yscrollcommand=self._autoscroll(vsb))
        except:
            pass
        self.configure(xscrollcommand=self._autoscroll(hsb))
        self.grid(column=0, row=0, sticky='nsew')
        try:
            vsb.grid(column=1, row=0, sticky='ns')
        except:
            pass
        hsb.grid(column=0, row=1, sticky='ew')
        master.grid_columnconfigure(0, weight=1)
        master.grid_rowconfigure(0, weight=1)
        # Copy geometry methods of master  (taken from ScrolledText.py)
        methods = tk.Pack.__dict__.keys() | tk.Grid.__dict__.keys() \
                  | tk.Place.__dict__.keys()
        for meth in methods:
            if meth[0] != '_' and meth not in ('config', 'configure'):
                setattr(self, meth, getattr(master, meth))

    @staticmethod
    def _autoscroll(sbar):
        '''Hide and show scrollbar as needed.'''
        def wrapped(first, last):
            first, last = float(first), float(last)
            if first <= 0 and last >= 1:
                sbar.grid_remove()
            else:
                sbar.grid()
            sbar.set(first, last)
        return wrapped

    def __str__(self):
        return str(self.master)

def _create_container(func):
    '''Creates a ttk Frame with a given master, and use this new frame to
    place the scrollbars and the widget.'''
    def wrapped(cls, master, **kw):
        container = ttk.Frame(master)
        container.bind('<Enter>', lambda e: _bound_to_mousewheel(e, container))
        container.bind('<Leave>', lambda e: _unbound_to_mousewheel(e, container))
        # NEU: Container muss den Master füllen, sonst bleibt er 1x1
        container.pack(fill='both', expand=True)
        return func(cls, container, **kw)
    return wrapped
    
class ScrolledTreeView(AutoScroll, ttk.Treeview):
    '''A standard ttk Treeview widget with scrollbars that will
    automatically show/hide as needed.'''
    @_create_container
    def __init__(self, master, **kw):
        ttk.Treeview.__init__(self, master, **kw)
        AutoScroll.__init__(self, master)

import platform
def _bound_to_mousewheel(event, widget):
    """
    Bind mousewheel only to the widget (not bind_all), so that other widgets
    (e.g. the canvas in MyFSImage) keep their own mousewheel behaviour.
    """
    child = widget.winfo_children()[0]
    if platform.system() == 'Windows' or platform.system() == 'Darwin':
        child.bind('<MouseWheel>',       lambda e: _on_mousewheel(e, child))
        child.bind('<Shift-MouseWheel>', lambda e: _on_shiftmouse(e, child))
    else:
        child.bind('<Button-4>',         lambda e: _on_mousewheel(e, child))
        child.bind('<Button-5>',         lambda e: _on_mousewheel(e, child))
        child.bind('<Shift-Button-4>',   lambda e: _on_shiftmouse(e, child))
        child.bind('<Shift-Button-5>',   lambda e: _on_shiftmouse(e, child))

def _unbound_to_mousewheel(event, widget):
    """
    Unbind mousewheel from the widget only (not unbind_all).
    """
    child = widget.winfo_children()[0]
    if platform.system() == 'Windows' or platform.system() == 'Darwin':
        child.unbind('<MouseWheel>')
        child.unbind('<Shift-MouseWheel>')
    else:
        child.unbind('<Button-4>')
        child.unbind('<Button-5>')
        child.unbind('<Shift-Button-4>')
        child.unbind('<Shift-Button-5>')

def _on_mousewheel(event, widget):
    if platform.system() == 'Windows':
        widget.yview_scroll(-1*int(event.delta/120),'units')
    elif platform.system() == 'Darwin':
        widget.yview_scroll(-1*int(event.delta),'units')
    else:
        if event.num == 4:
            widget.yview_scroll(-1, 'units')
        elif event.num == 5:
            widget.yview_scroll(1, 'units')

def _on_shiftmouse(event, widget):
    if platform.system() == 'Windows':
        widget.xview_scroll(-1*int(event.delta/120), 'units')
    elif platform.system() == 'Darwin':
        widget.xview_scroll(-1*int(event.delta), 'units')
    else:
        if event.num == 4:
            widget.xview_scroll(-1, 'units')
        elif event.num == 5:
            widget.xview_scroll(1, 'units')

"""
get hashsum as unique value for file
"""
def file_hash(filename: str) -> str:
    h = hashlib.sha256()

    with open(filename, "rb") as f:
        while chunk := f.read(1024 * 1024):   # 1 MB pro Block
            h.update(chunk)

    return h.hexdigest()
    
    

""" 
calculate best fontsize initially and after resizing window.
we want to use this algorithm for all windows
for possible future use we also need physical screen size
"""
def calc_fontsize(physical_width: int, physical_height: int, new_width: int, new_height: int, debug: bool) -> int:
    # we have to change fontsize according to Minimum of new Height / width
    
    # get caller info
    caller = inspect.currentframe().f_back
    file = os.path.basename(caller.f_code.co_filename)
    line = caller.f_lineno
    function = caller.f_code.co_name
    
    # construct string
    c = caller.f_locals.get('self').__class__.__name__ + "." if 'self' in caller.f_locals else ""
    source_info = f"[file: {file} -> {c}{function}() -> Zeile {line}]"
    # get caller info end
    
    fontsize_width  = int(new_width * .007) 
    #fontsize_height = int(.7 * min(12.0, new_height * .75))
    fontsize_height = int(new_height * .007)
    fontsize_use = min(fontsize_width, fontsize_height)
    print(f"RESIZE: ({source_info}) new width {new_width} new height {new_height} set fontsize to {fontsize_use}") if debug else True
    return fontsize_use
    
def calc_fit_fontsize(font, text, avail_w, avail_h, min_size = 6, max_size = 48, pad_x = 8, pad_y = 4):
    """Largest integer fontsize so that <text> really fits into the available
    box (avail_w x avail_h pixels), found by MEASURING (not estimating):

        width : font.measure(text)          <= avail_w - pad_x
        height: font.metrics("linespace")  <= avail_h - pad_y

    The binary search runs directly ON <font>, which must belong EXCLUSIVELY
    to the calling widget. <font> is left at the fitted size, so no temporary
    fonts are created on every resize.
    pad_x should include the indicator space for Checkbutton/Radiobutton.
    Because measure/metrics work in real pixels, DPI differences are
    handled correctly by construction.
    """
    if not text or avail_w <= pad_x or avail_h <= pad_y:
        font.configure(size = min_size)
        return min_size
    lo, hi = min_size, max_size
    while lo < hi:
        mid = (lo + hi + 1) // 2
        font.configure(size = mid)
        if (font.measure(text) <= avail_w - pad_x
                and font.metrics("linespace") <= avail_h - pad_y):
            lo = mid          # fits -> try bigger
        else:
            hi = mid - 1      # does not fit -> try smaller
    font.configure(size = lo)   # ensure final size
    return lo
    
# ----------------------------------------------------------------------
# automatic font fit: reusable helpers for windows laid out with place()
# ----------------------------------------------------------------------

FIT_TYPES = (tk.Button, tk.Label, tk.Checkbutton, tk.Radiobutton, tk.Listbox)

def iter_widgets(parent):
    """Recursively yield ALL descendant widgets of parent."""
    for w in parent.winfo_children():
        yield w
        yield from iter_widgets(w)

class FontFitter:
    """Scales text widget fonts so the text really fits into the current
    widget box (measured, not estimated). Usable for ANY window laid out
    with place().

    - each fitted widget gets its OWN font clone (created lazily on first fit)
    - all widgets of the same class share ONE size: the largest size that
      fits EVERY member of the group (minimum of individual fits) -> calm look
    - place() keeps the boxes fixed, so font changes cannot change the layout
      -> no resize recursion possible
    - Entry / Text / Frame / Canvas are skipped by type; widgets in
      self.exclude stay on the base font

    Usage:
        self.font_fitter = tools.FontFitter(self.text_font)          # once, in __init__
        self.font_fitter.exclude.update({...})                       # optional, any time
        self.font_fitter.fit(self.root)                              # on resize

    class_params: optional per-class overrides, e.g.
        {"Label": {"pad_x": 2, "min_size": 9}}
    min_size is a FLOOR: below it the text may clip, but never vanishes.
    """
    def __init__(self, base_font, exclude = None, min_size = 6, max_size = 48,
                 class_params = None):
        self.base_font = base_font
        self.exclude = set(exclude) if exclude else set()
        self.min_size = min_size
        self.max_size = max_size
        self.class_params = class_params or {}
        self.dict_fonts = {}     # widget -> own font clone (lazily created)

    def fit(self, root):
        """One pass over the widget tree of <root>: measure every text
        widget, then apply ONE uniform size per widget class."""
        groups = {}   # winfo_class -> list of (widget, font, text, pad_x, min_size)
        for w in iter_widgets(root):
            if not isinstance(w, FIT_TYPES) or w in self.exclude:
                continue
            if w not in self.dict_fonts:
                fnt = self.base_font.copy()      # own clone for this widget
                w.configure(font = fnt)
                self.dict_fonts[w] = fnt
            if not w.winfo_ismapped():
                continue
            params = self.class_params.get(w.winfo_class(), {})
            pad_x = params.get("pad_x", 24 if isinstance(w, (tk.Checkbutton, tk.Radiobutton)) else 8)
            if isinstance(w, tk.Listbox):
                text = max(w.get(0, "end"), key = len) if w.size() > 0 else ""
            else:
                text = w.cget("text")
            min_size = params.get("min_size", self.min_size)
            groups.setdefault(w.winfo_class(), []).append((w, self.dict_fonts[w], text, pad_x, min_size))

        # one uniform size per group: the minimum of the individual fits
        for members in groups.values():
            group_size = min(calc_fit_fontsize(fnt, text, w.winfo_width(), w.winfo_height(),
                                               min_size = ms, max_size = self.max_size, pad_x = pad_x)
                             for (w, fnt, text, pad_x, ms) in members)
            for (w, fnt, text, pad_x, ms) in members:
                fnt.configure(size = group_size)    
    

""" creates a new image from <file> with the height <height> abd width according to image size
returns the image, width and height. if img is supplied dont open file else open file
"""
_REPORTED_BAD_IMAGES = set()  # damit jede defekte Datei nur einmal gemeldet wird

def is_bad_image(path):
    """True, wenn new_image() diese Datei nicht lesen konnte (es wurde ein Platzhalter angezeigt)."""
    return path in _REPORTED_BAD_IMAGES

def new_image(file = None, height = 100, pic = None, master = None):
    """Erzeugt ein PhotoImage fuer den uebergebenen Tk-Master.

    master muss der Widget-Besitzer sein (z.B. das Canvas), zu dem das
    Bild gehoert. Wird master nicht uebergeben, nimmt ImageTk den
    Default-Root - das ist bei mehreren Tk-Instanzen (Tests!) die
    falsche und ggf. schon zerstoerte Instanz und fuehrt spaeter zu
    TclError: image "pyimageNNN" doesn't exist.
    """
    img = None
    try:
        if file:
            img  = Image.open(file)
        else:
            img = pic
        image_width_orig, image_height_orig = img.size
        faktor = height / image_height_orig
        newsize = (int(image_width_orig * faktor), int(image_height_orig * faktor))
        r_img = img
        # kein img.load() vorher: thumbnail() nutzt bei JPEG draft() und dekodiert dadurch viel schneller
        r_img.thumbnail(newsize)
    except (OSError, ValueError, SyntaxError, ZeroDivisionError, Image.DecompressionBombError) as e:
        # OSError umfasst PIL.UnidentifiedImageError und abgeschnittene Dateien.
        # SyntaxError wirft PIL bei kaputten PNG-Chunks.
        if file not in _REPORTED_BAD_IMAGES:
            _REPORTED_BAD_IMAGES.add(file)
            print(f"Bild nicht lesbar, Platzhalter wird angezeigt: {file} ({type(e).__name__}: {e})")
        try:
            if img is not None and file:
                img.close()
        except Exception:
            pass
        # blauer Platzhalter im Format 4:3, passend zum Rechteck fuer "kein Bild"
        r_img = Image.new("RGB", (max(1, int(height * 4 / 3)), max(1, int(height))), "blue")
        img = r_img
    pimg = ImageTk.PhotoImage(r_img, master = master)
    image_width, image_height = pimg.width(), pimg.height()
    if file:
        img.close()
    return pimg, image_width, image_height