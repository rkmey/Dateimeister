#! /usr/bin/env python3
#  -*- coding: utf-8 -*-

# In this module we store the full-size images.

import sys
import os
import configparser
import re
import locale
import ctypes
import time
import operator
import threading
import copy
import subprocess
import shutil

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
from time import gmtime, strftime

from PIL import Image, ImageEnhance, ImageTk
from datetime import datetime, timezone
from typing import Callable

from itertools import product

import tools
import Undo_Redo as UR
import dateimeister_video as DV
import Tooltip as TT

from tools import Globals, INCLUDE, EXCLUDE, FileStateEvent, ClosingEvent, PrintRequestEvent, FSActionEvent, ModifiedFileAddedEvent


# ----------------------------------------------------------------------
# Metadata treeview: heading labels
# ----------------------------------------------------------------------
HEAD_CATEGORY    = "Category"
HEAD_KEY         = "Key"
HEAD_VALUE       = "Value"

NO_METADATA_TEXT = "(no metadata)"

# Imagetype value for which the RAW special path applies.


class HistObj:
    """Snapshot of the image edit state kept per history process id in MyFSImage."""
    def __init__(self):
        # absolute crop box relative to image_base, None = full base image
        self.crop_box = None
        # section frame geometry relative to the displayed image
        self.rel_rect_section = (0.0, 0.0, 1.0, 1.0)
        # image parameters (None = neutral/unchanged); see SLIDER_FIELDS for slider defaults
        self.contrast = None
        self.brightness = None
        self.white_balance = None
        self.saturation = None
        self.text = ""


# (slider variable suffix, HistObj field name, neutral default value)
SLIDER_FIELDS = (
    ("brightness", "brightness", 0),
    ("contrast", "contrast", 0),
    ("white_balance", "white_balance", 0),
    ("colour_saturation", "saturation", 100),
)


class MyFSImage:

    # The class "constructor" - It's actually an initializer
    def __init__(
        self,
        file: str = None,
        thumbnail: tools.MyThumbnail = None,
        caller: object = None,  # can be several class instances
        str_title_prefix: str = None,
        str_include: str = None,
        str_exclude: str = None,
        str_included: str = None,
        str_excluded: str = None,
        debug: bool = False,
        action_event: str = None,  # name of an event; if set, the button fires it instead of toggling INCLUDE / EXCLUDE
        dict_modified_images: dict = None,  # caller-owned dict: original path -> [saved modified paths]
        video_file: str = None  # path of the video the still was captured from (FSVideo), empty for normal images
    ):

        self.caller = caller
        self.thumbnail = thumbnail
        self.str_include = str_include
        self.str_exclude = str_exclude
        self.str_included = str_included
        self.str_excluded = str_excluded
        self.debug = debug
        self.file = file
        self.video_file = video_file or ""
        self.action_event = action_event
        self.dict_modified_images = dict_modified_images if dict_modified_images is not None else {}
        
        # variables for image processing ("edit")
        self.edit_section = False
        self.drag_handle = None # edge flags of the handle currently dragged with the mouse
        self.drag_move = False # True when the whole section frame is moved with the mouse
        self.drag_offset = (0.0, 0.0) # pointer offset from the frame top-left while moving
        self.drag_press_rel_rect = None # frame geometry at mouse press, to detect changes on release
        self._active_trough_scale = None # slider whose trough is currently dragged
        self._slider_keyboard_pending = False # True while Ctrl+Arrow changed sliders without commit
        self.UR = UR.Undo_Redo_FSImage(self.debug)
        self.dict_processid_histobj = {} # process id -> HistObj snapshot of the image edit state


        # ------------------------------------------------------------------
        # Display mode (RAW or normal image) comes from the thumbnail's
        # process_type. It may be switched to RAW below (USE_JPEG fallback).
        # ------------------------------------------------------------------
        if thumbnail is None:
            raise RuntimeError("MyFSImage: a thumbnail is required to open the image.")
        self.is_raw = thumbnail.is_raw()

        # ------------------------------------------------------------------
        # Load image. For RAW two variants: embedded JPEG (fast) and full
        # sensor resolution (slow, lazy).
        # ------------------------------------------------------------------
        self.image_embedded = None
        self.image_full     = None
        self.raw_mode       = None

        # process_type is the value from the camera configuration
        # (JPEG, USE_JPEG, VIDEO, RAW, ...). It is only used here, to
        # detect the case where the user asked for a companion JPEG but
        # the canvas could not find one. In that case the file itself
        # is probably a RAW file, even though the thumbnail does not
        # say so.
        process_type = thumbnail.get_process_type() if thumbnail is not None else None

        if self.is_raw:
            import rawpy_loader
            self.image_embedded = rawpy_loader.load_raw_embedded(file)
            self.image = self.image_embedded
            self.raw_mode = "embedded"
        elif process_type == "USE_JPEG":
            # The thumbnail was built from a USE_JPEG fallback (no
            # companion JPEG was found). Try the RAW loader. If it
            # works, treat the file as RAW and switch to
            # RAW mode so the RAW widgets are built below.
            import rawpy_loader
            self.image_embedded = rawpy_loader.load_raw_embedded(file)
            if self.image_embedded is None:
                tools.info_box(
                    f"{file}\n\n"
                    "Diese Datei kann nicht angezeigt werden. "
                    "Sie ist weder ein lesbares Bild noch ein "
                    "unterstuetzte RAW-Format.",
                    "warnung"
                )
                raise RuntimeError(f"File not displayable: {file}")
            self.is_raw = True
            self.image = self.image_embedded
            self.raw_mode = "embedded"
        else:
            self.image = Image.open(file)

        # base image for the edit history (undo / redo apply the HistObj snapshots to it)
        self.image_base = self.image
        self.UR.historize_process("open image")
        self.dict_processid_histobj[self.UR.get_processid_akt()] = HistObj() # crop_box None = full base image
        self.histobj_saved = HistObj() # last saved/original image state (dirty check)

        # Create secondary (or popup) window.
        self.root = tk.Toplevel()
        # Window size
        self.physical_width  = self.root.winfo_screenwidth()
        self.physical_height = self.root.winfo_screenheight()
        self.screen_width  = int(self.root.winfo_screenwidth() * .75)
        self.screen_height = int(self.root.winfo_screenheight() * .75)
        print("Screen is " + str(self.screen_width) + " x " + str(self.screen_height) + " physical: " + str(self.physical_width) + " x " + str(self.physical_height))
        v_dim = str(self.screen_width) + 'x' + str(self.screen_height)
        self.root.geometry(v_dim)
        self.root.minsize(int(self.physical_width / 4), int(self.physical_height / 4))
        self.root.resizable(True, True)

        gap = .005
        relw_frame_canvas = .75
        relh_frame_canvas = 1 - gap
        relw_frame_1      = (1 - relw_frame_canvas) / 2 - 2 * gap
        relw_frame_2      = (1 - relw_frame_canvas) - gap
        relh_1            = .3 - gap
        relh_2            = 1 - relh_1 - 4 * gap
        relh_2_each       = (relh_2 - gap) / 2 # frame_2 and frame_edit_2 share this area equally
        self._relh_frame_edit = .05 # rel height of the frame that holds the controls to process image (size, contrast,...)

        # We store the layout parameters on self so we can restore them
        # after leaving fullscreen.
        self._gap = gap
        self._relw_frame_canvas = relw_frame_canvas
        self._relh_frame_canvas = relh_frame_canvas - self._relh_frame_edit
        self._relw_frame_1 = relw_frame_1
        self._relw_frame_2 = relw_frame_2
        self._relh_1 = relh_1
        self._relh_2_each = relh_2_each

        self.frame_canvas = tk.Frame(self.root)
        self.frame_canvas.place(relx=gap, rely=gap, relheight=self._relh_frame_canvas, relwidth=relw_frame_canvas)
        self.frame_canvas.configure(relief='flat', background=tools._bgcolor)
        self.frame_canvas.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_canvas.update()
        
        # create a frame below frame canvas to hold the controls for image processing.
        self.frame_edit = tk.Frame(self.root)
        self.frame_edit.place(relx=self._gap, rely=self._relh_frame_canvas + self._gap, relheight=self._relh_frame_edit - 2*self._gap, relwidth=self._relw_frame_canvas)
        self.frame_edit.configure(relief='flat', background=tools._bgcolor)
        self.frame_edit.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_edit.update()

        self.frame_1_1 = tk.Frame(self.root)
        self.frame_1_1.place(relx=relw_frame_canvas + 2 * gap, rely=gap, relheight=relh_1, relwidth=relw_frame_1)
        self.frame_1_1.configure(relief='flat', background=tools._bgcolor)
        self.frame_1_1.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_1_1.update()

        self.frame_1_2 = tk.Frame(self.root)
        self.frame_1_2.place(relx=relw_frame_canvas + relw_frame_1 + 3 * gap, rely=gap, relheight=relh_1, relwidth=relw_frame_1)
        self.frame_1_2.configure(relief='flat', background=tools._bgcolor)
        self.frame_1_2.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_1_2.update()

        self.frame_2 = tk.Frame(self.root)
        self.frame_2.place(relx=relw_frame_canvas + 2 * gap, rely=relh_1 + 3 * gap, relheight=relh_2_each, relwidth=relw_frame_2 - 2 * gap)
        self.frame_2.configure(relief='flat', background=tools._bgcolor)
        self.frame_2.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_2.update()

        self.frame_edit_2 = tk.Frame(self.root)
        self.frame_edit_2.place(relx=relw_frame_canvas + 2 * gap, rely=relh_1 + 3 * gap + relh_2_each + gap, relheight=relh_2_each, relwidth=relw_frame_2 - 2 * gap)
        self.frame_edit_2.configure(relief='flat', background=tools._bgcolor)
        self.frame_edit_2.configure(background=tools._bgcolor_dbg) if self.debug else True
        self.frame_edit_2.update()

        self.text_font = Font(family="Helvetica", size=6)
        relw_button = .15
        relh_button = .975
        # ------------------------------------------------------------------
        # Edit controls: size, apply, undo, redo
        # ------------------------------------------------------------------
        dict_widgets = {}
        dict_widgets["2"] = {
          "WIDGET": tk.Button, "VAR": "Button_size", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.edit_section_handler,
          "TEXT": "Edit section ON", "STATE": tk.ACTIVE, "TT": "change section", "FONT": self.text_font}
        dict_widgets["3"] = {
          "WIDGET": tk.Button, "VAR": "Button_undo", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.process_undo,
          "TEXT": "Undo", "STATE": tk.DISABLED, "TT": "undo the last image edit", "FONT": self.text_font}
        dict_widgets["4"] = {
          "WIDGET": tk.Button, "VAR": "Button_redo", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.process_redo,
          "TEXT": "Redo", "STATE": tk.DISABLED, "TT": "redo the last image edit", "FONT": self.text_font}
        dict_widgets["5"] = {
          "WIDGET": tk.Button, "VAR": "Button_apply", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.apply_section_handler,
          "TEXT": "apply section", "STATE": tk.ACTIVE, "TT": "apply the marked section", "FONT": self.text_font}
        dict_widgets["6"] = {
          "WIDGET": tk.Button, "VAR": "Button_original", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.show_original_handler,
          "TEXT": "Show Original", "STATE": tk.ACTIVE, "TT": "show the original image", "FONT": self.text_font}
        tools.create_widgets_from_dict(dict_widgets, self.frame_edit, "HORIZONTAL", font=self.text_font, bgcolor=tools._bgcolor)
        self.endis_buttons()

        # ------------------------------------------------------------------
        # Image parameter sliders in frame_edit_2 (vertical)
        # ------------------------------------------------------------------
        slider_defs = (
            ("brightness", -100, 100, 0),
            ("contrast", -100, 100, 0),
            ("white balance", -100, 100, 0),
            ("colour saturation", 0, 200, 100),
        )
        self.dict_scale_edit = {}
        for idx, (name, from_, to, default) in enumerate(slider_defs):
            relx = idx * 0.25
            attr = name.replace(" ", "_")
            label = tk.Label(
                self.frame_edit_2, text=name, font=self.text_font,
                bg=tools._bgcolor, anchor="center",
            )
            label.place(relx=relx, rely=0.0, relheight=0.15, relwidth=0.25)
            var = tk.IntVar(value=default)
            # Tk vertical Scale places from_ at the top; swap so values rise upward
            scale = tk.Scale(
                self.frame_edit_2, from_=to, to=from_, orient=tk.VERTICAL,
                resolution=1, showvalue=True, variable=var,
                bg=tools._bgcolor, highlightthickness=0,
                command=lambda val, n=name: self._on_slider_command(n, val),
            )
            scale.place(relx=relx, rely=0.15, relheight=0.85, relwidth=0.25)
            scale.bind("<ButtonPress-1>", lambda event, s=scale, v=var: self._on_slider_press(event, s, v))
            scale.bind("<Double-Button-1>", lambda event, s=scale, v=var, d=default: self._on_slider_double_click(event, s, v, d))
            scale.bind("<ButtonRelease-1>", lambda event, s=scale: self._on_slider_release(event, s))
            scale.bind("<B1-Motion>", lambda event, s=scale, v=var: self._on_slider_drag(event, s, v))
            scale.bind("<Control-Up>", lambda event, s=scale, v=var: self._on_slider_key(event, s, v, +1))
            scale.bind("<Control-Down>", lambda event, s=scale, v=var: self._on_slider_key(event, s, v, -1))
            scale.bind("<FocusOut>", lambda event, s=scale: self._on_slider_focus_out(event, s))
            setattr(self, "var_" + attr, var)
            setattr(self, "scale_" + attr, scale)
            self.dict_scale_edit[name] = scale

        relw_button = .975
        # For RAW we need space for one extra button and one extra label.
        if self.is_raw:
            relh_button = .16
        else:
            relh_button = .2

        # ------------------------------------------------------------------
        # Left column of buttons: Fit Canvas, optional RAW toggle, Exclude,
        # view all meta.
        # ------------------------------------------------------------------
        dict_widgets = {}
        dict_widgets["1"] = {
          "WIDGET": tk.Label, "VAR": "future_use", "OFFSET": 0.00, "RELH": .6, "RELW": relw_button,
          "ANCHOR": "START", "TEXT": "future_use", "FONT": self.text_font}
        dict_widgets["2"] = {
          "WIDGET": tk.Button, "VAR": "Button_fit", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.fit_handler,
          "TEXT": "Fit Canvas", "STATE": tk.ACTIVE, "TT": "Scale Image to fit", "FONT": self.text_font}
        if self.is_raw:
            # Toggle between embedded JPEG and full sensor resolution.
            dict_widgets["3"] = {
              "WIDGET": tk.Button, "VAR": "Button_raw", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
              "ANCHOR": "START", "CALLBACK": self.on_button_raw,
              "TEXT": "raw full", "STATE": tk.ACTIVE, "TT": "for RAW toggle between embedded JPEG and full resolution", "FONT": self.text_font}
        dict_widgets["4"] = {
          "WIDGET": tk.Button, "VAR": "Button_exclude", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.on_button_state,
          "TEXT": "Exclude", "STATE": tk.ACTIVE, "TT": "include / exclude", "FONT": self.text_font}
        dict_widgets["5"] = {
          "WIDGET": tk.Button, "VAR": "Button_all_meta", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.on_button_all_meta,
          "TEXT": "view all meta", "STATE": tk.ACTIVE, "TT": "view all metadata", "FONT": self.text_font}
        dict_widgets["6"] = {
          "WIDGET": tk.Label, "VAR": "label_toggle_view", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "TEXT": "Toggle Window / fullscreen", "FONT": self.text_font}
        tools.create_widgets_from_dict(dict_widgets, self.frame_1_1, "VERTICAL", font=self.text_font, bgcolor=tools._bgcolor)

        # ------------------------------------------------------------------
        # Right column: file info, Full scale, optional RAW info label,
        # Include/Exclude status label, Print, Fullscreen.
        # ------------------------------------------------------------------
        dict_widgets = {}
        dict_widgets["1"] = {
          "WIDGET": tk.Label, "VAR": "Label_fileinfo", "OFFSET": 0.00, "RELH": .6, "RELW": relw_button,
          "ANCHOR": "START", "TEXT": "file info", "FONT": self.text_font, "JUSTIFY": "left"}
        dict_widgets["2"] = {
          "WIDGET": tk.Button, "VAR": "Button_fscale", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.fscale_handler,
          "TEXT": "Full scale", "STATE": tk.ACTIVE, "TT": "show image in full resolution", "FONT": self.text_font}
        if self.is_raw:
            # Status label for the RAW mode.
            dict_widgets["3"] = {
              "WIDGET": tk.Label, "VAR": "Label_rawinfo", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
              "ANCHOR": "START", "TEXT": "RAW using embedded", "FONT": self.text_font, "JUSTIFY": "left"}
        dict_widgets["4"] = {
          "WIDGET": tk.Label, "VAR": "Label_status", "OFFSET": 0.00, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "TEXT": "In/Ex", "FONT": self.text_font}
        dict_widgets["5"] = {
          "WIDGET": tk.Button, "VAR": "Button_print", "OFFSET": 0.0, "RELH": relh_button, "RELW": relw_button,
          "ANCHOR": "START", "CALLBACK": self.print_handler,
          "TEXT": "Print", "STATE": tk.ACTIVE, "TT": "send image to print preview", "FONT": self.text_font}
        # --- FULLSCREEN ---
        dict_widgets["6"] = {
          "WIDGET": tk.Button, "VAR": "Button_fullscreen", "OFFSET": 0.0, "RELH": relh_button, "RELW": relh_button,
          "ANCHOR": "START", "CALLBACK": self.toggle_fullscreen,
          "TEXT": "\u26f6", "STATE": tk.ACTIVE, "TT": "full screen, esc to return to window", "FONT": self.text_font}
        tools.create_widgets_from_dict(dict_widgets, self.frame_1_2, "VERTICAL", font=self.text_font, bgcolor=tools._bgcolor)

        # create the canvas
        self.f = tk.Canvas(self.frame_canvas)
        self.f.configure(background="#d9d9d9")
        self.f.configure(borderwidth="2")
        self.f.configure(highlightbackground="#d9d9d9")
        self.f.configure(highlightcolor="black")
        self.f.configure(insertbackground="black")
        self.f.configure(relief="ridge")
        self.f.configure(selectbackground="#c4c4c4")
        self.f.configure(selectforeground="black")
        self.f.bind("<Configure>", self.on_canvas_resize)
        self.f.bind("<Motion>", self.check_mouse)
        self.f.bind("<ButtonPress-1>", self.on_rect_button_press)
        self.f.bind("<B1-Motion>", self.on_rect_drag_motion)
        self.f.bind("<ButtonRelease-1>", self.on_rect_button_release)
        
        # tag line width(lw) and rel. coordinates for section rect
        self.tag_rect_section = "rect_section"
        self.tag_rect_handle  = "rect_handle"
        self.lw = 6
        self.rel_rect_section = (0.0, 0.0, 1.0, 1.0)

        # number of "handles" for rect_section, normally 3
        self.rect_section_num_x = 3
        self.rect_section_num_y = 3


        # canvas scrollbars
        self.V_I = Scrollbar(self.frame_canvas)
        self.V_I.config(command=self.f.yview)
        self.f.config(yscrollcommand=self.V_I.set)
        self.H_I = Scrollbar(self.frame_canvas, orient=HORIZONTAL)
        self.H_I.config(command=self.f.xview)
        self.f.config(xscrollcommand=self.H_I.set)

        # position of canvas and scrollbars within frame
        tools.place_box_with_scrollbars(self, self.frame_canvas, self.f, self.H_I, self.V_I,
                                        rw=0.01, d_n=0.0, d_e=0.0, d_s=0.0, d_w=0.0)

        # Bind keys to canvas for scrolling
        self.f.bind("<Left>",  lambda event: self.scrollx(-1, "unit"))
        self.f.bind("<Right>", lambda event: self.scrollx( 1, "unit"))
        self.f.bind("<Up>",    lambda event: self.scrolly(-1, "unit"))
        self.f.bind("<Down>",  lambda event: self.scrolly( 1, "unit"))

        if self.thumbnail.getState() == INCLUDE:
            self.Button_exclude.config(text=self.str_exclude)
            self.Label_status.config(text=self.str_included)
        else:
            self.Button_exclude.config(text=self.str_include)
            self.Label_status.config(text=self.str_excluded)

        # Mouse wheel and window close handler.
        self.f.bind("<MouseWheel>", self.mousewheel_handler)
        self.root.protocol("WM_DELETE_WINDOW", self.close_handler)
        # keyboard shortcuts for the crop history (root is this window's Toplevel, bindings die with it)
        self.root.bind("<Control-z>", self.process_undo)
        self.root.bind("<Control-y>", self.process_redo)
        self.root.bind("<KeyRelease>", self._on_root_key_release)
        # Menu bar: save modified image as... / exit
        self.menubar = tk.Menu(self.root)
        self.filemenu = tk.Menu(self.menubar, tearoff=0)
        self.filemenu.add_command(label="Save modified image as...", command=self.save_modified_image_handler)
        self.menuitem_save_as_index = self.filemenu.index("end")
        self.filemenu.entryconfig(self.menuitem_save_as_index, state=tk.DISABLED)
        self.filemenu.add_separator()
        self.filemenu.add_command(label="Exit", command=self.close_handler)
        self.menubar.add_cascade(label="File", menu=self.filemenu)
        self.root.config(menu=self.menubar)
        self.endis_buttons()

        self.root.title(str_title_prefix + file)
        self.show_all_meta = False

        # Register event handlers.
        Globals.eventManager.bind("FileStateChanged", self.on_file_state_changed)
        Globals.eventManager.bind("Closing", self.on_closing)

        self.is_fullscreen = False

        self.zoomfaktor = 1.0
        self.f.focus_set()
        self.image_zoom(self.zoomfaktor)

        mytext = "{:s}\ncreated {:s} size {:.3f}".format(
            thumbnail.getFile(), thumbnail.get_filectime(), thumbnail.get_filesize())
        self.Label_fileinfo.configure(text=mytext)

        # ------------------------------------------------------------------
        # Metadata treeview.
        # ------------------------------------------------------------------
        style = ttk.Style(self.root)
        style.configure("Metadata.Treeview", font=self.text_font)
        style.configure("Metadata.Treeview.Heading", font=self.text_font)

        self.tree_metadata = tools.ScrolledTreeView(self.frame_2, style="Metadata.Treeview")
        self.tree_metadata.place(relx=0.0, rely=0.0, relheight=1.0, relwidth=1.0)
        self.tree_metadata.configure(columns="Col1, Col2, Col3")
        self.tree_metadata.heading("#0", text=HEAD_CATEGORY, anchor="w")
        self.tree_metadata.heading("#1", text=HEAD_KEY, anchor="w")
        self.tree_metadata.heading("#2", text=HEAD_VALUE, anchor="w")
        self.tree_metadata.column("#0", width=120, minwidth=120, stretch=True, anchor="w")
        self.tree_metadata.column("#1", width=180, minwidth=180, stretch=True, anchor="w")
        self.tree_metadata.column("#2", width=240, minwidth=240, stretch=True, anchor="w")
        self.tree_metadata.config(selectmode=tk.BROWSE)

        self._populate_metadata_tree()

        self.width = 0
        self.height = 0
        self.adjust_zoom = 0
        self.timer = tools.RestartableTimer(self.root, 666, self.resize)
        self.root.bind("<Configure>", self.on_configure)
        self.root.after(0, self.resize)

        # --- FULLSCREEN ---
        # State for the fullscreen mode and the auto-hide overlay.
        self._hide_timer_id = None
        self._mouse_watch_id = None
        self._last_mouse_pos = None

    # ------------------------------------------------------------------
    # Progress / zoom callbacks (kept for future use)
    # ------------------------------------------------------------------
    def display_progress(self, progress: int):
        self.scale_progress.set(progress)

    def on_scale_motion(self, event):
        self.preview_engine.show_preview(event, self.scale_progress.winfo_width())

    def activate(self):
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.lift()
        self.root.focus_force()
        # Windows may keep the active owner window in front; briefly force topmost and re-assert afterwards
        try:
            self.root.attributes("-topmost", True)
            self.root.after(100, self._finish_activate)
        except Exception:
            pass

    def _finish_activate(self):
        try:
            if self.root.winfo_exists():
                self.root.attributes("-topmost", False)
                self.root.lift()
                self.root.focus_force()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Resize handling
    # ------------------------------------------------------------------
    def on_configure(self, event):
        x = event.widget
        self.adjust_zoom = 1.0
        if x == self.root:
            if (self.width != event.width or self.height != event.height):
                self.timer.start()

    def resize(self):
        try:
            if not self.root.winfo_exists():
                if hasattr(self, 'timer') and self.timer:
                    try:
                        self.timer.cancel()
                    except Exception:
                        pass
                    self.timer = None
                return
        except Exception:
            return

        self.debug_info_resize("TIMER") if self.debug else True
        old_width = self.width
        old_height = self.height
        self.root.update()
        new_width = self.root.winfo_width()
        new_height = self.root.winfo_height()
        if (old_width != new_width or old_height != new_height):
            self.width = new_width
            self.height = new_height
            if old_width != 0 and old_height != 0 and new_width != 0 and new_height != 0:
                self.adjust_zoom = min(new_width / old_width, new_height / old_height)
            else:
                self.adjust_zoom = 1.0
            self.text_font.configure(size=tools.calc_fontsize(
                self.physical_width, self.physical_height, self.width, self.height, self.debug))
            self.Label_fileinfo.update()
            self.Label_fileinfo.configure(wraplength=int(self.Label_fileinfo.winfo_width() * 0.95))
            try:
                fm = Font(font=self.text_font)
                rowheight = fm.metrics("linespace") + 2
                style = ttk.Style(self.root)
                style.configure("Metadata.Treeview", font=self.text_font, rowheight=rowheight)
                style.configure("Metadata.Treeview.Heading", font=self.text_font)
            except Exception:
                pass
        self.zoomfaktor = self.zoomfaktor * self.adjust_zoom
        self.image_zoom(self.zoomfaktor)

    def debug_info_resize(self, text):
        print("{:s} elapsed start resize".format(text))

    
    
    """ called when canvas is resized, then adjust section rect
    """
    def on_canvas_resize(self, event):
        if self.edit_section:
            self._rect_section(False) # false means only coordinates are adjusted.


    # ------------------------------------------------------------------
    # Fullscreen
    # ------------------------------------------------------------------
    def toggle_fullscreen(self, event=None):
        """Enter or leave fullscreen. Escape always leaves."""
        if self.is_fullscreen:
            self.exit_fullscreen()
            return

        self.is_fullscreen = True

        # Hide the side frames; the canvas fills the whole window.
        self.frame_1_1.place_forget()
        self.frame_1_2.place_forget()
        self.frame_2.place_forget()
        self.frame_canvas.place(relx=0, rely=0, relheight=1.0, relwidth=1.0)
        self.frame_edit.place_forget()
        self.frame_edit_2.place_forget()

        # In fullscreen the canvas must be really borderless and the
        # scrollbars must not eat any space. The user scrolls with the
        # arrow keys (bindings already exist in __init__).
        self._enter_fullscreen_canvas()

        self.root.attributes("-fullscreen", True)
        self.root.bind("<Escape>", self.exit_fullscreen)

        # Show the overlay with the controls and start the mouse watch.
        self._show_controls_overlay()
        self._start_mouse_watch()

        # Redraw the image at the same zoom mode.
        self._reapply_zoom()

    def exit_fullscreen(self, event=None):
        """Leave fullscreen and restore the normal layout."""
        if not self.is_fullscreen:
            return
        self.is_fullscreen = False

        # Stop the timers.
        if self._hide_timer_id:
            self.root.after_cancel(self._hide_timer_id)
            self._hide_timer_id = None
        if self._mouse_watch_id:
            self.root.after_cancel(self._mouse_watch_id)
            self._mouse_watch_id = None

        self.root.attributes("-fullscreen", False)
        self.root.unbind("<Escape>")

        # Restore the canvas layout (border, scrollbar reservation) BEFORE
        # re-placing the frames, so image_zoom works on the normal geometry.
        self._exit_fullscreen_canvas()

        # Detach the overlay frames and put them back in their original position.
        self.frame_1_1.place_forget()
        self.frame_1_2.place_forget()
        self.frame_2.place_forget()
        self.frame_edit.place_forget()
        self.frame_edit_2.place_forget()

        gap = self._gap
        relw_frame_canvas = self._relw_frame_canvas
        relh_frame_canvas = self._relh_frame_canvas
        relw_frame_1 = self._relw_frame_1
        relw_frame_2 = self._relw_frame_2
        relh_1 = self._relh_1
        relh_2_each = self._relh_2_each

        self.frame_canvas.place(relx=gap, rely=gap, relheight=relh_frame_canvas, relwidth=relw_frame_canvas)
        self.frame_1_1.place(relx=relw_frame_canvas + 2 * gap, rely=gap, relheight=relh_1, relwidth=relw_frame_1)
        self.frame_1_2.place(relx=relw_frame_canvas + relw_frame_1 + 3 * gap, rely=gap, relheight=relh_1, relwidth=relw_frame_1)
        self.frame_2.place(relx=relw_frame_canvas + 2 * gap, rely=relh_1 + 3 * gap, relheight=relh_2_each, relwidth=relw_frame_2 - 2 * gap)
        self.frame_edit.place(relx=self._gap, rely=self._relh_frame_canvas + self._gap, relheight=self._relh_frame_edit - 2*self._gap, relwidth=self._relw_frame_canvas)
        self.frame_edit_2.place(relx=relw_frame_canvas + 2 * gap, rely=relh_1 + 3 * gap + relh_2_each + gap, relheight=relh_2_each, relwidth=relw_frame_2 - 2 * gap)
        self.root.config(menu=self.menubar) # restore the menu bar in the normal layout

        self._reapply_zoom()

    def _enter_fullscreen_canvas(self):
        """Fullscreen: canvas fills the whole frame, no border, no scrollbars.

        The user scrolls with the arrow keys (bindings already exist in
        __init__). The normal canvas placement is saved on self so that
        exit_fullscreen can restore it exactly - including the place
        options (anchor etc.) that place_box_with_scrollbars used.
        """
        # remember the normal geometry of the canvas
        self._fs_saved_canvas_place = self.f.place_info()
        # place the canvas over the whole frame_canvas
        self.f.place(relx=0, rely=0, relheight=1.0, relwidth=1.0)
        # no border, no highlight, no ridge
        self.f.configure(borderwidth=0, highlightthickness=0, relief="flat")
        # hide the scrollbars (all scrollbars are managed by place,
        # so place_forget is enough and reliable)
        self.H_I.place_forget()
        self.V_I.place_forget()
        self._fs_scrollbars_hidden = True

    def _exit_fullscreen_canvas(self):
        """Restore the normal canvas geometry (border, scrollbars)."""
        if not getattr(self, "_fs_scrollbars_hidden", False):
            return
        # restore border / highlight / relief
        self.f.configure(borderwidth="2",
                         highlightbackground="#d9d9d9",
                         highlightcolor="black",
                         relief="ridge")
        # restore the normal placement of the canvas
        saved = getattr(self, "_fs_saved_canvas_place", None)
        if saved:
            self.f.place(**saved)
        else:
            # fallback: the geometry used in __init__
            tools.place_box_with_scrollbars(
                self, self.frame_canvas, self.f, self.H_I, self.V_I,
                rw=0.01, d_n=0.0, d_e=0.0, d_s=0.0, d_w=0.0
            )
        self._fs_scrollbars_hidden = False

    def _show_controls_overlay(self):
        """Show the control frames as an overlay on top of the canvas.

        The two button frames (frame_1_1, frame_1_2) are placed side by
        side on the right edge of the canvas, with a small margin so
        the vertical scrollbar of the canvas stays visible.
        """
        # Total width reserved for the two frames together, and the
        # margin to the right edge (room for the canvas scrollbar).
        total_width = 0.30
        scrollbar_margin = 0.02
        overlay_rely = 0.02
        overlay_height = 0.30

        # show the menu bar together with the overlay; it is hidden with the overlay again
        self.root.config(menu=self.menubar)

        left = 1.0 - total_width - scrollbar_margin

        # Two frames side by side, each half of total_width.
        self.frame_1_1.place(in_=self.frame_canvas,
                             relx=left,
                             rely=overlay_rely,
                             relheight=overlay_height,
                             relwidth=total_width / 2)
        self.frame_1_2.place(in_=self.frame_canvas,
                             relx=left + total_width / 2,
                             rely=overlay_rely,
                             relheight=overlay_height,
                             relwidth=total_width / 2)
        edit_bottom = 0.99
        self.frame_edit.place(in_=self.frame_canvas, relx=0.0, rely=edit_bottom - 0.04, relheight=0.04, relwidth=0.35)
        self.frame_edit_2.place(in_=self.frame_canvas, relx=left, rely=edit_bottom - 0.40, relheight=0.40, relwidth=total_width)
        self.frame_1_1.lift()
        self.frame_1_2.lift()
        self.frame_edit.lift()
        self.frame_edit_2.lift()

        # Restart the hide timer.
        if self._hide_timer_id:
            self.root.after_cancel(self._hide_timer_id)
        self._hide_timer_id = self.root.after(2500, self._hide_controls_overlay)

    def _hide_controls_overlay(self):
        """Hide the control frames (leave fullscreen active)."""
        self._hide_timer_id = None
        if self.is_fullscreen:
            self.frame_1_1.place_forget()
            self.frame_1_2.place_forget()
            self.frame_edit.place_forget()
            self.frame_edit_2.place_forget()
            self.root.config(menu="") # hide the menu bar with the overlay

    def _start_mouse_watch(self):
        """Watch the mouse position and show the controls on movement."""
        pos = (self.root.winfo_pointerx(), self.root.winfo_pointery())
        if pos != self._last_mouse_pos:
            self._last_mouse_pos = pos
            self._show_controls_overlay()

        if self.is_fullscreen:
            self._mouse_watch_id = self.root.after(150, self._start_mouse_watch)

    def _reapply_zoom(self):
        """Redraw the image at the current zoom mode after a layout change.

        If the user had 'Fit Canvas' active, we compute the fit factor
        again for the new canvas size. Otherwise we keep the current
        zoom factor.
        """
        self.root.update_idletasks()
        self.f.update_idletasks()
        if getattr(self, "_zoom_mode", "factor") == "fit":
            self.image_zoom(0)
        else:
            self.image_zoom(self.zoomfaktor)

    # ------------------------------------------------------------------
    # Canvas scrolling
    # ------------------------------------------------------------------
    def scrollx(self, amount, unit):
        self.f.xview_scroll(amount, unit)
        return "break"

    def scrolly(self, amount, unit):
        self.f.yview_scroll(amount, unit)
        return "break"

    # ------------------------------------------------------------------
    # Button handlers
    # ------------------------------------------------------------------
    def fit_handler(self):
        self.button_fit()

    def print_handler(self):
        """Print button: fires a PrintRequestEvent.

        For STILL images the original file goes directly to the PrintPreview.
        For RAW images the currently displayed image (embedded JPEG or full
        resolution, depending on raw_mode) is saved as a temporary PNG first.
        That save can take 1-2 seconds for high-resolution images, so a
        modal BusyDialog is shown around it: grab_set() prevents the user
        from clicking into the half-finished FSImage window while the save
        is running.
        """
        if not self.is_raw:
            # STILL: original file goes directly to the PrintPreview.
            filename = self.file
            Globals.eventManager.generate(
                "PrintRequestEvent",
                PrintRequestEvent(filename, self)
            )
            return

        # RAW: current image (embedded or full) as temporary PNG.
        if self.image is None:
            # Image already released (window is closing). Ignore.
            return

        import uuid
        filename = os.path.join(
            Globals.temp_files_path,
            f"print_{uuid.uuid4().hex}.png"
        )
        busy = tools.BusyDialog(
            self.root,
            title="Bild wird für den Druck vorbereitet…"
        )
        try:
            busy.update_progress(0, 1)      # Event-Loop einmal treiben
            self.image.save(filename, format="PNG")
            busy.update_progress(1, 1)      # fertig
        finally:
            busy.close()

        Globals.eventManager.generate(
            "PrintRequestEvent",
            PrintRequestEvent(filename, self)
        )

    def save_modified_image_handler(self, event = None):
        """Save the modified image as a new file (Save modified image as...).

        Returns True when the image was saved, False when canceled or failed.
        RAW images are saved as TIFF because camera RAW cannot be written back.
        All saved files are recorded in self.dict_modified_images (imagetype -> original path -> [saved paths]).
        """
        if self.image is None or not self._is_image_modified():
            return False

        # suggested file name: <stem>_<running number><ext>, e.g. Bild.jpeg -> Bild_001.jpeg
        stem, ext = os.path.splitext(os.path.basename(self.file))
        if self.is_raw:
            ext = ".tif" # camera RAW is read-only, save the processed image as lossless TIFF
        elif not ext:
            ext = ".png"
        number = len(self.dict_modified_images.get(self.file, [])) + 1
        suggested = f"{stem}_{number:03d}{ext}"

        # start in the configured temp files directory (absolute path = datadir + temp_files_subdir)
        initialdir = getattr(Globals, "temp_files_path", None)
        if not initialdir:
            initialdir = os.path.join(getattr(Globals, "datadir", ""), getattr(Globals, "temp_files_subdir", "daten/temp"))
        try:
            os.makedirs(initialdir, exist_ok=True)
        except Exception:
            pass

        filetypes = [(f"{ext.lstrip('.').upper()} files", f"*{ext}"), ("All files", "*.*")]
        path = fd.asksaveasfilename(
            parent = self.root,
            initialdir = initialdir,
            initialfile = suggested,
            defaultextension = ext,
            filetypes = filetypes,
        )
        if not path:
            return False

        busy = tools.BusyDialog(self.root, title="Image is being saved...")
        try:
            busy.update_progress(0, 1)
            if self.is_raw:
                self.image.save(path, format="TIFF")
            else:
                img = self.image
                if os.path.splitext(path)[1].lower() in (".jpg", ".jpeg") and img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                img.save(path)
            busy.update_progress(1, 1)
        except Exception as e:
            messagebox.showerror("Save failed", f"{self.file}\n\n{e}", parent=self.root)
            return False
        finally:
            busy.close()

        saved_path = os.path.abspath(path)
        self.dict_modified_images.setdefault(self.file, []).append(saved_path)
        self.histobj_saved = self._copy_histobj(self._effective_histobj())
        self.endis_buttons()
        Globals.eventManager.generate(
            "ModifiedFileAdded",
            ModifiedFileAddedEvent(self.file, saved_path, self, self.video_file)
        )
        return True

    def on_button_raw(self):
        """Toggle button for RAW images.

        After the window is opened, the embedded JPEG is shown. The first
        click loads the full sensor resolution (postprocess) and displays
        it. Further clicks toggle between embedded and full. The full
        image is loaded only once and cached in image_full. The button
        text shows what the next click will do.

        If loading the full image fails, an info box is shown and the
        state stays unchanged (embedded), so the user can try again.
        """
        if not self.is_raw:
            return

        if self.raw_mode == "embedded":
            if self.image_full is None:
                if not self._load_full_raw():
                    return
            self.image = self.image_full
            self.raw_mode = "full"
            self.Button_raw.config(text="Use embedded")
            self.Label_rawinfo.config(text="RAW using FULL")
        else:
            self.image = self.image_embedded
            self.raw_mode = "embedded"
            self.Button_raw.config(text="raw full")
            self.Label_rawinfo.config(text="RAW using embedded")
        # the base image changed (embedded/full): restart the edit history for the new base
        self.UR.reset()
        self.dict_processid_histobj = {}
        self.image_base = self.image
        self.rel_rect_section = (0.0, 0.0, 1.0, 1.0)
        self.UR.historize_process("open image")
        self.dict_processid_histobj[self.UR.get_processid_akt()] = HistObj() # crop_box None = full base image
        self.histobj_saved = HistObj() # the new base image is unmodified
        self._set_sliders_from_histobj(HistObj()) # reset sliders to neutral values
        self._slider_keyboard_pending = False
        self.endis_buttons()
        # Fit the image to the canvas so the visual difference between
        # embedded and full is immediately visible.
        self._zoom_mode = "fit"
        self.image_zoom(0)

    def fscale_handler(self):
        """Show the current image at 100% (pixel-for-pixel)."""
        self._zoom_mode = "factor"
        self.image_zoom(1)

    def _load_full_raw(self):
        """Load the full sensor resolution via postprocess().

        May take 1-2 seconds. Shows a hint in Label_rawinfo while loading.

        Returns:
            True on success (self.image_full is set)
            False on error (info_box shown, image_full stays None)
        """
        print(f"Loading full image {self.file}")
        import rawpy_loader
        old_text = self.Label_rawinfo.cget("text")
        self.Label_rawinfo.config(text="Loading full RAW...")
        self.root.update_idletasks()
        try:
            self.image_full = rawpy_loader.load_raw_full(self.file)
            return True
        except Exception as e:
            tools.info_box(
                f"RAW could not be loaded:\n{e}",
                "fehler"
            )
            self.Label_rawinfo.config(text=old_text)
            return False

    def on_button_state(self):
        """Toggle INCLUDE / EXCLUDE for this image.

        If an action_event is given (Diatisch: copy / delete), the button does not change the
        state but asks the owner for an action. The owner closes this window, so nothing
        may touch the window after the event has been fired.
        """
        if self.action_event:
            Globals.eventManager.generate(
                self.action_event,
                FSActionEvent(self.file, self)
            )
            return
        if self.thumbnail.getState() == INCLUDE:
            new_state = EXCLUDE
        else:
            new_state = INCLUDE
        Globals.eventManager.generate(
            "FileStateChanged",
            FileStateEvent(self.file, new_state)
        )

    def on_button_all_meta(self):
        """Toggle between selected metadata and all metadata."""
        if not self.show_all_meta:
            all_meta = self._read_all_metadata()
            self._populate_metadata_tree(all_meta)
            self.Button_all_meta.config(text="view selected meta")
            self.show_all_meta = True
        else:
            self._populate_metadata_tree()
            self.Button_all_meta.config(text="view all meta")
            self.show_all_meta = False

    # edit buttons
    """
    draw a rect with 8 "handles" represented by small circles. 
    when clicked into the image find nearest, highlight and let mouse pointer jump to it
    """
    def edit_section_handler(self):
        if not self.edit_section:
            # fit the image first so that the complete section rect and all handles are visible
            # (image_zoom must run while edit_section is still False: it would call _rect_section on a missing rect)
            self._zoom_mode = "fit"
            self.image_zoom(0)
            # draw the recr
            self._rect_section(True)
            self.Button_size.config(text = "Edit section OFF")
            self.edit_section = True
        else:     
            self.Button_size.config(text = "Edit section ON")
            self.f.delete(self.tag_rect_section)
            self.f.delete(self.tag_rect_handle)
            self.drag_handle = None
            self.drag_move = False
            self.drag_offset = (0.0, 0.0)
            self.drag_press_rel_rect = None
            self.edit_section = False

    def apply_section_handler(self, event = None):
        # apply the marked section and/or slider parameters as one history entry
        self._apply_section_crop()

    def show_original_handler(self, event = None):
        # restore the original image (initial state) and store it as a history state
        new_h = HistObj()
        new_h.text = "show original"
        self.UR.historize_process("show original")
        self.dict_processid_histobj[self.UR.get_processid_akt()] = new_h
        self._render_histobj(new_h)

    def _image_bbox(self):
        # canvas bbox of the displayed image; the section rectangle is relative to the image
        bbox = self.f.bbox(self.id) if getattr(self, "id", None) is not None else None
        if not bbox: # fallback: visible canvas
            bbox = (0, 0, self.f.winfo_width(), self.f.winfo_height())
        return bbox

    def _rect_section(self, create:bool):
        ix1, iy1, ix2, iy2 = self._image_bbox()
        iw = ix2 - ix1
        ih = iy2 - iy1
        if iw <= 2 * self.lw or ih <= 2 * self.lw: # image too small for a section rect
            return
        if not create:
            print(f"resize rect_section {iw}, {ih}") if self.debug else True
        x1 = ix1 + self.rel_rect_section[0] * iw + self.lw
        y1 = iy1 + self.rel_rect_section[1] * ih + self.lw
        x2 = ix1 + self.rel_rect_section[2] * iw - self.lw
        y2 = iy1 + self.rel_rect_section[3] * ih - self.lw
        if create: # create rect
            self.f.create_rectangle(x1, y1, x2, y2, fill="", outline="yellow", width=self.lw, tags=self.tag_rect_section)
        else: # rect already exists, new coordinates
            self.f.coords(self.tag_rect_section, x1, y1, x2, y2)   # Tag instead of id

        self.f.delete(self.tag_rect_handle)
        r = 2 * self.lw
        rx = x2 - x1
        ry = y2 - y1
        for i, j in product(range(0,self.rect_section_num_x), range(0, self.rect_section_num_y)):
            factor_x = i / (self.rect_section_num_x - 1)
            factor_y = j / (self.rect_section_num_y - 1)
            print(f"range {factor_x}, {factor_y}") if self.debug else True
            mx = x1 + rx * factor_x
            my = y1 + ry * factor_y
            if mx == x1 or mx == x2 or my == y1 or my == y2: # only on the rect edge not within rect
                # we always create the handles new because we dont want to manage the ids
                self.f.create_oval(mx-r, my-r, mx+r, my+r, fill="", outline="yellow", width=self.lw, tags=self.tag_rect_handle)

    # edge flags (left, right, top, bottom) of the handle under canvas point (cx, cy) or None
    def _handle_at(self, cx, cy):
        coords = self.f.coords(self.tag_rect_section)
        if len(coords) != 4: # no rect
            return None
        x1, y1, x2, y2 = coords
        for handle_id in self.f.find_withtag(self.tag_rect_handle):
            hx1, hy1, hx2, hy2 = self.f.coords(handle_id)
            mx = (hx1 + hx2) / 2
            my = (hy1 + hy2) / 2
            r = (hx2 - hx1) / 2
            if (cx - mx)**2 + (cy - my)**2 <= r**2:
                left   = abs(mx - x1) < 1
                right  = abs(mx - x2) < 1
                top    = abs(my - y1) < 1
                bottom = abs(my - y2) < 1
                return (left, right, top, bottom)
        return None

    # True if the canvas point (cx, cy) lies inside the section rectangle
    def _inside_rect(self, cx, cy):
        coords = self.f.coords(self.tag_rect_section)
        if len(coords) != 4: # no rect
            return False
        x1, y1, x2, y2 = coords
        return x1 <= cx <= x2 and y1 <= cy <= y2

    # show hand cursor over handles and inside the frame (frame can be moved)
    def check_mouse(self, event):
        if self.drag_handle is not None or self.drag_move: # dragging: keep cursor
            return
        x = self.f.canvasx(event.x)
        y = self.f.canvasy(event.y)
        on_handle = self._handle_at(x, y) is not None
        inside = self._inside_rect(x, y)
        self.f.config(cursor="hand2" if (on_handle or inside) else "")

    def on_rect_button_press(self, event):
        if not self.edit_section:
            return
        cx = self.f.canvasx(event.x)
        cy = self.f.canvasy(event.y)
        self.drag_handle = self._handle_at(cx, cy)
        self.drag_move = False
        self.drag_press_rel_rect = None
        if self.drag_handle is None and self._inside_rect(cx, cy):
            # click inside the frame (not on a handle): start moving the whole frame
            coords = self.f.coords(self.tag_rect_section)
            self.drag_move = True
            self.drag_offset = (cx - coords[0], cy - coords[1])
        if self.drag_handle is not None or self.drag_move:
            self.drag_press_rel_rect = self.rel_rect_section

    def on_rect_drag_motion(self, event):
        if self.drag_handle is None and not self.drag_move:
            return
        cx = self.f.canvasx(event.x)
        cy = self.f.canvasy(event.y)
        coords = self.f.coords(self.tag_rect_section)
        if len(coords) != 4:
            return
        x1, y1, x2, y2 = coords
        ix1, iy1, ix2, iy2 = self._image_bbox()
        iw = ix2 - ix1
        ih = iy2 - iy1
        if iw <= 0 or ih <= 0:
            return
        xmin = ix1 + self.lw
        xmax = ix2 - self.lw
        ymin = iy1 + self.lw
        ymax = iy2 - self.lw
        min_size = 2 * self.lw
        if self.drag_move:
            # move the whole frame without changing its size, clamped to the image bounds
            w = x2 - x1
            h = y2 - y1
            nx1 = max(xmin, min(cx - self.drag_offset[0], xmax - w))
            ny1 = max(ymin, min(cy - self.drag_offset[1], ymax - h))
            x1, y1, x2, y2 = nx1, ny1, nx1 + w, ny1 + h
        else:
            left, right, top, bottom = self.drag_handle
            ctrl = bool(event.state & 0x4) # Control pressed: keep the image aspect ratio
            if ctrl:
                aspect = self.image.size[0] / self.image.size[1] if self.image.size[1] > 0 else 1.0
                if (left or right) and (top or bottom): # corner handle: anchor opposite corner
                    ax = x2 if left else x1
                    ay = y2 if top else y1
                    width = max(abs(cx - ax), abs(cy - ay) * aspect, min_size)
                    max_w = (ax - xmin) if left else (xmax - ax)
                    max_h = (ay - ymin) if top else (ymax - ay)
                    if max_w <= 0 or max_h <= 0:
                        return
                    width = min(width, max_w, max_h * aspect)
                    if width < min_size:
                        width = min(min_size, max_w, max_h * aspect)
                    if width <= 0:
                        return
                    height = width / aspect
                    if left:
                        x1 = ax - width
                    else:
                        x2 = ax + width
                    if top:
                        y1 = ay - height
                    else:
                        y2 = ay + height
                elif left or right: # horizontal edge handle: keep vertical center
                    ax = x2 if left else x1
                    width = max(abs(cx - ax), min_size)
                    cy_mid = (y1 + y2) / 2
                    max_w = (ax - xmin) if left else (xmax - ax)
                    max_h = 2 * min(cy_mid - ymin, ymax - cy_mid)
                    if max_w <= 0 or max_h <= 0:
                        return
                    width = min(width, max_w, max_h * aspect)
                    if width < min_size:
                        width = min(min_size, max_w, max_h * aspect)
                    if width <= 0:
                        return
                    height = width / aspect
                    if left:
                        x1 = ax - width
                    else:
                        x2 = ax + width
                    y1 = cy_mid - height / 2
                    y2 = cy_mid + height / 2
                else: # vertical edge handle: keep horizontal center
                    ay = y2 if top else y1
                    height = max(abs(cy - ay), min_size)
                    cx_mid = (x1 + x2) / 2
                    max_h = (ay - ymin) if top else (ymax - ay)
                    max_w = 2 * min(cx_mid - xmin, xmax - cx_mid)
                    if max_h <= 0 or max_w <= 0:
                        return
                    height = min(height, max_h, max_w / aspect)
                    if height < min_size:
                        height = min(min_size, max_h, max_w / aspect)
                    if height <= 0:
                        return
                    width = height * aspect
                    if top:
                        y1 = ay - height
                    else:
                        y2 = ay + height
                    x1 = cx_mid - width / 2
                    x2 = cx_mid + width / 2
            else:
                if left:
                    x1 = max(xmin, min(cx, x2 - min_size))
                if right:
                    x2 = min(xmax, max(cx, x1 + min_size))
                if top:
                    y1 = max(ymin, min(cy, y2 - min_size))
                if bottom:
                    y2 = min(ymax, max(cy, y1 + min_size))
        # store the relative coordinates (inverse of _rect_section) and redraw rect + handles
        self.rel_rect_section = (
            (x1 - ix1 - self.lw) / iw,
            (y1 - iy1 - self.lw) / ih,
            (x2 - ix1 + self.lw) / iw,
            (y2 - iy1 + self.lw) / ih,
        )
        self._rect_section(False)

    def _apply_section_crop(self):
        # apply the marked section (crop, only if edit_section is active) and the slider parameters
        # as ONE history entry; rel_rect_section is relative to the displayed image
        if self.image is None:
            return
        self._slider_keyboard_pending = False
        prev_h = self._current_histobj()
        new_h = self._copy_histobj(prev_h)
        changed = False
        crop_applied = False
        if self.edit_section:
            w, h = self.image.size
            x1 = max(0, int(round(self.rel_rect_section[0] * w)))
            y1 = max(0, int(round(self.rel_rect_section[1] * h)))
            x2 = min(w, int(round(self.rel_rect_section[2] * w)))
            y2 = min(h, int(round(self.rel_rect_section[3] * h)))
            if x2 > x1 and y2 > y1 and not (x1 == 0 and y1 == 0 and x2 == w and y2 == h):
                # absolute crop box relative to image_base (crops are cumulative)
                prev_box = prev_h.crop_box if prev_h is not None else None
                if prev_box is None:
                    new_h.crop_box = (x1, y1, x2, y2)
                else:
                    new_h.crop_box = (prev_box[0] + x1, prev_box[1] + y1, prev_box[0] + x2, prev_box[1] + y2)
                # the section covers the whole cropped image again
                new_h.rel_rect_section = (0.0, 0.0, 1.0, 1.0)
                crop_applied = True
                changed = True
        # slider parameters are always committed (even when edit mode is off)
        for field, value in self._slider_values().items():
            norm = self._normalize_param(field, value)
            if getattr(new_h, field, None) != norm:
                setattr(new_h, field, norm)
                changed = True
        if not changed:
            return # nothing to apply; no empty history entry
        new_h.text = "crop image" if crop_applied else "apply image"
        self.image = self._build_image_from_histobj(new_h)
        self.rel_rect_section = new_h.rel_rect_section
        # show the result fitted to the canvas (image_zoom also redraws the rect/handles)
        self._zoom_mode = "fit"
        self.image_zoom(0)
        self.UR.historize_process(new_h.text)
        self.dict_processid_histobj[self.UR.get_processid_akt()] = new_h
        self._set_sliders_from_histobj(new_h)
        self.endis_buttons()

    def _copy_histobj(self, h):
        # copy all fields of a HistObj so future image parameters are included automatically
        if h is None:
            return HistObj()
        new = HistObj()
        for key, value in vars(h).items():
            setattr(new, key, value)
        return new

    def _slider_values(self):
        # current slider values keyed by HistObj field name (neutral defaults if sliders are not ready yet)
        values = {}
        for var_name, field, default in SLIDER_FIELDS:
            var = getattr(self, "var_" + var_name, None)
            values[field] = default if var is None else var.get()
        return values

    def _normalize_param(self, field, value):
        # neutral slider values are stored as None in the HistObj
        v = int(value)
        for _var_name, f, default in SLIDER_FIELDS:
            if f == field:
                return None if v == default else v
        return v

    def _effective_histobj(self):
        # committed HistObj with the current slider values as live preview overrides
        h = self._copy_histobj(self._current_histobj())
        for field, value in self._slider_values().items():
            setattr(h, field, self._normalize_param(field, value))
        return h

    def _on_slider_command(self, name, value=None):
        # live preview: rebuild the image with the current slider values; history entry only on apply
        if self.image_base is None:
            return
        h = self._effective_histobj()
        self.image = self._build_image_from_histobj(h)
        self._reapply_zoom()
        self.endis_buttons()

    def _on_slider_reset(self, var, default):
        # double click on a slider resets it to its neutral middle value and refreshes the live preview
        var.set(default)
        self._on_slider_command(None, default)
        return "break"

    def _slider_value_at(self, scale, x, y):
        # Python's Scale.get does not expose coordinate lookup; Tk's get x y does
        return int(round(float(scale.tk.call(scale._w, "get", x, y))))

    def _on_slider_press(self, event, scale, var):
        # click on the trough: jump with the thumb to the clicked position (Tk default only steps once)
        scale.focus_set() # clicking a slider selects it for keyboard control
        if scale.identify(event.x, event.y) == "slider":
            return None # thumb clicked: let Tk handle dragging as before
        value = self._slider_value_at(scale, event.x, event.y)
        var.set(value)
        self._on_slider_command(None, value)
        self._active_trough_scale = scale
        return "break"

    def _on_slider_double_click(self, event, scale, var, default):
        if scale.identify(event.x, event.y) == "slider":
            self._on_slider_reset(var, default) # double click on thumb resets to middle
            return "break"
        return self._on_slider_press(event, scale, var) # double click on trough jumps there

    def _historize_slider_change(self):
        # commit the current slider values as one history entry (called when a slider action ends)
        prev_h = self._current_histobj()
        new_h = self._effective_histobj()
        changed = False
        for _var_name, field, _default in SLIDER_FIELDS:
            if getattr(new_h, field, None) != getattr(prev_h, field, None):
                changed = True
                break
        if not changed:
            self.endis_buttons()
            return
        new_h.text = "change image parameters"
        self.UR.historize_process(new_h.text)
        self.dict_processid_histobj[self.UR.get_processid_akt()] = new_h
        self.endis_buttons()

    def _on_slider_release(self, event, scale):
        self._active_trough_scale = None
        self._slider_keyboard_pending = False
        self._historize_slider_change()
        return None

    def _on_slider_key(self, event, scale, var, direction):
        # Ctrl+Up/Down: move the selected slider with live preview; commit on Ctrl release
        if self.image_base is None:
            return "break"
        step = 1
        low = int(round(float(scale.cget("to"))))
        high = int(round(float(scale.cget("from"))))
        low, high = min(low, high), max(low, high)
        current = var.get()
        value = max(low, min(high, current + direction * step))
        if value != current:
            var.set(value)
            self._on_slider_command(None, value)
            self._slider_keyboard_pending = True
        return "break"

    def _commit_pending_slider_keys(self):
        # fallback commit if the Ctrl key release was missed (e.g. focus change)
        if getattr(self, "_slider_keyboard_pending", False):
            self._slider_keyboard_pending = False
            self._historize_slider_change()

    def _on_root_key_release(self, event):
        if event.keysym.startswith("Control"):
            self._commit_pending_slider_keys()

    def _on_slider_focus_out(self, event, scale):
        self._commit_pending_slider_keys()

    def _on_slider_drag(self, event, scale, var):
        # keep following the mouse after a trough click (Tk itself only drags from the thumb)
        if getattr(self, "_active_trough_scale", None) is not scale:
            return None
        value = self._slider_value_at(scale, event.x, event.y)
        var.set(value)
        self._on_slider_command(None, value)
        return "break"

    def _build_image_from_histobj(self, h):
        # build the displayed image from image_base: crop first, then brightness/contrast/white balance/saturation
        img = self.image_base.copy()
        if h.crop_box is not None:
            img = img.crop(h.crop_box)
        brightness = getattr(h, "brightness", None)
        contrast = getattr(h, "contrast", None)
        white_balance = getattr(h, "white_balance", None)
        saturation = getattr(h, "saturation", None)
        if any(v is not None for v in (brightness, contrast, white_balance, saturation)):
            if img.mode != "RGB":
                img = img.convert("RGB")
        if brightness is not None:
            img = ImageEnhance.Brightness(img).enhance(1.0 + brightness / 100.0)
        if contrast is not None:
            img = ImageEnhance.Contrast(img).enhance(1.0 + contrast / 100.0)
        if white_balance is not None:
            # positive = warmer (more red, less blue), negative = cooler
            shift = white_balance / 100.0
            r, g, b = img.split()
            r = r.point([min(255, int(i * (1.0 + 0.3 * shift))) for i in range(256)])
            b = b.point([min(255, int(i * (1.0 - 0.3 * shift))) for i in range(256)])
            img = Image.merge("RGB", (r, g, b))
        if saturation is not None:
            img = ImageEnhance.Color(img).enhance(saturation / 100.0)
        return img

    def _set_sliders_from_histobj(self, h):
        # sync slider variables to a HistObj (None = neutral default); no-op before sliders exist
        for var_name, field, default in SLIDER_FIELDS:
            var = getattr(self, "var_" + var_name, None)
            if var is None:
                continue
            value = getattr(h, field, None)
            var.set(default if value is None else int(value))

    def _render_histobj(self, h):
        """Build self.image from image_base according to the HistObj (crop and image parameters)."""
        if self.image_base is None or h is None:
            return
        self._slider_keyboard_pending = False
        self.image = self._build_image_from_histobj(h)
        # restore the section frame geometry stored in the snapshot (set before image_zoom redraws it)
        self.rel_rect_section = getattr(h, "rel_rect_section", (0.0, 0.0, 1.0, 1.0))
        self._set_sliders_from_histobj(h)
        self._zoom_mode = "fit"
        self.image_zoom(0)
        self.endis_buttons()

    def _apply_process_id(self, process_id):
        """Restore the image state of a history process id."""
        h = self.dict_processid_histobj.get(process_id)
        self._render_histobj(h)

    def process_undo(self, event = None):
        self._commit_pending_slider_keys()
        rc, p_now, p_before = self.UR.process_undo()
        if not rc:
            return "break"
        self._apply_process_id(p_now)
        return "break"

    def process_redo(self, event = None):
        self._commit_pending_slider_keys()
        rc, p_now, p_before = self.UR.process_redo()
        if not rc:
            return "break"
        self._apply_process_id(p_now)
        return "break"

    def _current_histobj(self):
        # the HistObj of the currently active process id
        return self.dict_processid_histobj.get(self.UR.get_processid_akt())

    def _is_image_modified(self):
        """True if the current image state differs from the last saved/original state."""
        cur = self._effective_histobj()
        saved = getattr(self, "histobj_saved", None)
        if cur is None or saved is None:
            return False
        # compare only fields that change the image content (frame geometry and text are not saved)
        skip = ("rel_rect_section", "text")
        for key in set(vars(cur)) | set(vars(saved)):
            if key in skip:
                continue
            if getattr(cur, key, None) != getattr(saved, key, None):
                return True
        return False

    def endis_buttons(self):
        """Enable / disable undo and redo buttons (and the save menu item) depending on state."""
        rc_undo, rc_redo = self.UR.endis_buttons()
        if hasattr(self, "Button_undo"):
            self.Button_undo.config(state=tk.NORMAL if rc_undo else tk.DISABLED)
        if hasattr(self, "Button_redo"):
            self.Button_redo.config(state=tk.NORMAL if rc_redo else tk.DISABLED)
        if hasattr(self, "filemenu") and hasattr(self, "menuitem_save_as_index"):
            self.filemenu.entryconfig(
                self.menuitem_save_as_index,
                state=tk.NORMAL if self._is_image_modified() else tk.DISABLED,
            )

    def _historize_section_change(self, text):
        # one history entry per frame drag (mouse press .. release) if the frame geometry changed
        prev_h = self.dict_processid_histobj.get(self.UR.get_processid_akt())
        new_h = self._copy_histobj(prev_h)
        new_h.rel_rect_section = self.rel_rect_section
        new_h.text = text
        self.UR.historize_process(text)
        self.dict_processid_histobj[self.UR.get_processid_akt()] = new_h
        self.endis_buttons()

    def on_rect_button_release(self, event):
        if self.drag_handle is None and not self.drag_move:
            return
        was_move = self.drag_move
        self.drag_handle = None
        self.drag_move = False
        self.f.config(cursor="")
        # historize the frame change (move or resize); image is cropped only by the apply section button
        if self.drag_press_rel_rect is not None and self.rel_rect_section != self.drag_press_rel_rect:
            self._historize_section_change("move section" if was_move else "resize section")
        self.drag_press_rel_rect = None
            


    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def on_closing(self, event):
        """Parent window is closing; close ourselves if we are the caller."""
        print(f"FSImage closing: {event.obj} {self.caller}") if self.debug else True
        if event.obj is self.caller:
            self.close_handler()

    def on_file_state_changed(self, event):
        """React to FileStateChanged for our own file."""
        if self.file == event.filename:
            print(f"FSIMAGE received state changed event, file: {self.file} event-file: {event.filename} state: {self.thumbnail.getState()} new state: {event.state}") if self.debug else True
            if event.state == INCLUDE:
                self.Button_exclude.config(text=self.str_exclude)
                self.Label_status.config(text=self.str_included)
            else:
                self.Button_exclude.config(text=self.str_include)
                self.Label_status.config(text=self.str_excluded)
            self.thumbnail.setState(event.state)

    def close_handler(self):
        """Unbind events, fire ClosingEvent, destroy the window."""
        # ask about unsaved image changes before closing (yes = save, no = discard, cancel = keep open)
        if self._is_image_modified():
            answer = messagebox.askyesnocancel(
                "Unsaved changes",
                f"{self.file}\n\nThe image has unsaved changes. Save them before closing?",
                parent=self.root,
            )
            if answer is None: # cancel: keep the window open
                return
            if answer is True: # save before closing
                if not self.save_modified_image_handler():
                    return
        # Cancel fullscreen timers so nothing fires after destroy.
        if self._hide_timer_id:
            try:
                self.root.after_cancel(self._hide_timer_id)
            except Exception:
                pass
            self._hide_timer_id = None
        if self._mouse_watch_id:
            try:
                self.root.after_cancel(self._mouse_watch_id)
            except Exception:
                pass
            self._mouse_watch_id = None

        Globals.eventManager.unbind("FileStateChanged", self.on_file_state_changed)
        Globals.eventManager.unbind("Closing", self.on_closing)
        Globals.eventManager.generate(
            "Closing",
            ClosingEvent(self.file, self)
        )
        self._close_images()
        self.root.destroy()

    def _close_images(self):
        """Close all images held in memory (idempotent)."""
        for attr in ("image_embedded", "image_full"):
            img = getattr(self, attr, None)
            if img is not None:
                try:
                    img.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.image = None
        self.image_base = None
        self.dict_processid_histobj = {}

    # ------------------------------------------------------------------
    # Mouse wheel zoom
    # ------------------------------------------------------------------
    def mousewheel_handler(self, event):
        zoomincrement = (event.delta / 120) / 100
        if zoomincrement > 0:
            if self.zoomfaktor + zoomincrement <= 1:
                newzoomfaktor = self.zoomfaktor + zoomincrement
            else:
                newzoomfaktor = 1.0
        else:
            if self.zoomfaktor + zoomincrement >= .1:
                newzoomfaktor = self.zoomfaktor + zoomincrement
            else:
                newzoomfaktor = .1
        self.zoomfaktor = newzoomfaktor
        self._zoom_mode = "factor"
        self.image_zoom(self.zoomfaktor)

    def button_fit(self):
        """Fit the image to the canvas (zoom factor computed automatically)."""
        self._zoom_mode = "fit"
        self.image_zoom(0)

    def image_zoom(self, zoomfaktor):
        """Show self.image on the canvas with the given zoom factor.

        zoomfaktor == 0 means: compute the factor so the image fits the canvas.
        zoomfaktor == 1 means: 100% (pixel-for-pixel).

        The canvas and scrollbars are placed by tools.place_box_with_scrollbars,
        which is the single place where this layout is computed. In fullscreen
        both scrollbars are hidden regardless of the image size - the user
        scrolls with the arrow keys.
        """
        image_width_orig, image_height_orig = self.image.size
        self.f.update()
        canvas_width = self.f.winfo_width()
        canvas_height = self.f.winfo_height()
        if zoomfaktor == 0:
            faktor = min(canvas_height / image_height_orig, canvas_width / image_width_orig)
            self.zoomfaktor = faktor
            print("... calculate faktor for Image to fit in Canvas") if self.debug else True
        else:
            faktor = zoomfaktor
            self.zoomfaktor = faktor

        newsize = (int(image_width_orig * faktor), int(image_height_orig * faktor))
        r_img = self.image.resize(newsize, Image.Resampling.NEAREST)
        self.pimg = ImageTk.PhotoImage(r_img, master = self.f)
        self.f.delete('images')
        self.id = self.f.create_image(0, 0, anchor='nw', image=self.pimg, tags='images')
        self.f.tag_raise("rect")
        self.f.tag_raise("text")
        self.f.tag_raise(self.tag_rect_section)
        self.f.tag_raise(self.tag_rect_handle)
        if self.edit_section: # displayed image size changed (zoom/fit): keep the section rect relative to it
            self._rect_section(False)
        self.f.update()

        if self.is_fullscreen:
            # Fullscreen: no scrollbars at all, the canvas fills the frame.
            self.f.place(relx=0, rely=0, relheight=1.0, relwidth=1.0)
            self.H_I.place_forget()
            self.V_I.place_forget()
        else:
            # Non-fullscreen: single source of truth for the layout.
            need_h = newsize[0] > canvas_width
            need_v = newsize[1] > canvas_height
            tools.place_box_with_scrollbars(
                self, self.frame_canvas, self.f, self.H_I, self.V_I,
                rw=0.01, d_n=0.0, d_e=0.0, d_s=0.0, d_w=0.0,
                show_h=need_h, show_v=need_v
            )

        self.f.config(scrollregion=self.f.bbox("all"))

    # ------------------------------------------------------------------
    # Metadata read all
    # ------------------------------------------------------------------
    def _read_all_metadata(self):
        """Read ALL available metadata.

        For JPEG/PNG/TIFF: img.info, PNG text chunks, EXIF.
        For RAW: combined data from load_raw_metadata (curated) and
        load_raw_all_exif (all EXIF tags from the embedded JPEG).
        Returns: {category: {key: value, ...}, ...}
        """
        # --- RAW ---
        if self.is_raw:
            import rawpy_loader
            result = rawpy_loader.load_raw_metadata(self.file)
            extra = rawpy_loader.load_raw_all_exif(self.file)
            for cat, entries in extra.items():
                result.setdefault(cat, {}).update(entries)
            return result

        # --- STILL ---
        from PIL import ExifTags
        TAGS = ExifTags.TAGS
        GPSTAGS = ExifTags.GPSTAGS
        result = {}

        def _stringify(v):
            from PIL.TiffImagePlugin import IFDRational
            if isinstance(v, bytes):
                try:
                    s = v.decode("ascii")
                    if s.isprintable():
                        return s
                except Exception:
                    pass
                if len(v) <= 16:
                    return v.hex(" ")
                return f"(binary, {len(v)} bytes)"
            if isinstance(v, (tuple, list)):
                return ", ".join(_stringify(x) for x in v)
            if isinstance(v, dict):
                return "{" + ", ".join(f"{k}={_stringify(x)}" for k, x in v.items()) + "}"
            if isinstance(v, IFDRational):
                try:
                    if v.denominator == 1:
                        return str(v.numerator)
                    return f"{v.numerator}/{v.denominator}"
                except Exception:
                    return str(v)
            return str(v)

        try:
            with Image.open(self.file) as img:
                info = {}
                for k, v in (img.info or {}).items():
                    if k == "exif":
                        continue
                    info[k] = _stringify(v)
                if info:
                    result["Info"] = info

                png_text = getattr(img, "text", None)
                if png_text:
                    result["Text"] = {k: _stringify(v) for k, v in png_text.items()}

                exif = img.getexif()
                if exif:
                    main = {}
                    for tag_id, value in exif.items():
                        tag_name = TAGS.get(tag_id, str(tag_id))
                        if tag_name in ("ExifOffset", "GPSInfo", "InteropOffset"):
                            try:
                                sub = exif.get_ifd(tag_id)
                            except Exception:
                                sub = {}
                            if tag_name == "GPSInfo":
                                result["GPS"] = {
                                    GPSTAGS.get(k, str(k)): _stringify(v)
                                    for k, v in sub.items()
                                }
                            else:
                                cat = "Exif" if tag_name == "ExifOffset" else "Interop"
                                result[cat] = {
                                    TAGS.get(k, str(k)): _stringify(v)
                                    for k, v in sub.items()
                                }
                        else:
                            main[tag_name] = _stringify(value)
                    if main:
                        result["EXIF"] = main
        except Exception as e:
            print(f"Error reading metadata: {e}") if self.debug else True
        return result
        
    # ------------------------------------------------------------------
    # Metadata treeview content
    # ------------------------------------------------------------------
    def _populate_metadata_tree(self, metadata=None):
        """Fill the treeview with metadata.

        metadata=None -> thumbnail.metadata.
        metadata=dict -> use this structure instead.
        """
        tree = self.tree_metadata
        for item in tree.get_children(""):
            tree.delete(item)
        if metadata is None:
            metadata = self.thumbnail.metadata
        if not metadata:
            tree.insert("", "end", text="", values=("", NO_METADATA_TEXT))
            return
        prev_cat = None
        for category, entries in metadata.items():
            if not entries:
                continue
            cat_text = "" if category == prev_cat else str(category)
            prev_cat = category
            first_in_cat = True
            for key, value in entries.items():
                tree.insert("", "end",
                            text=cat_text if first_in_cat else "",
                            values=(str(key), str(value)))
                first_in_cat = False

    def __del__(self):
        self.a = 1
        #print("*** Deleting FSImage object. File is " + str(self.file))