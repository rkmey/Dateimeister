# display and process duplicates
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
import argparse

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

import xml.etree.ElementTree as ET
    
from PIL import Image, ImageTk
from datetime import datetime, timezone

import dateimeister_config_xml as DX
import dateimeister_video as DV
import Diatisch as DIAT
import dateimeister_generator as DG
import Undo_Redo as UR
import Dateimeister_FSimage as FS
import Dateimeister_FSVideo as FV
import Dateimeister_Duplicates as DD

import Tooltip as TT

import tools
from tools import Globals, INCLUDE, EXCLUDE, FileStateEvent, ClosingEvent, PrintRequestEvent
from tools import MyThumbnail

from enum import Enum

INCLUDE = 1
EXCLUDE = 2

class MyDuplicates:

    # The class "constructor" - It's actually an initializer 
    def __init__(self, caller: object = None, debug: bool = False):
        # Creates a toplevel widget.
        self.root = tk.Toplevel()
        
        self.text_font = Font(family="Helvetica", size=6)
        self.timer = tools.RestartableTimer(self.root, 666, self.resize)  # ms
        # self.root.after(0, self.resize) # force window height / width to work and call initial resize for fonts
        self.thisduplicate = None

        self.physical_width  = self.root.winfo_screenwidth()
        self.physical_height = self.root.winfo_screenheight()
        width,height=Globals.screen_width,Globals.screen_height
        v_dim=str(width)+'x'+str(height)
        self.root.geometry(v_dim)
        self.root.resizable(True, True)
        self.root.title("Dateimeister")
        title = self.root.title()
        self.root.title(title + " for " + Globals.imagetype)
        self.root.minsize(120, 100)
        self.root.maxsize(4000, 4000)
        self.root.configure(background=tools._bgcolor)
        self.root.configure(highlightbackground="#d9d9d9")
        self.root.configure(highlightcolor="black")
        self.player = None
        self.caller = caller
        self.debug = debug
        self.tt_file = None # file from tooltip, the easiest way to get fir for image which we want to exclude / includ
        
        self.thumbnails_duplicates = {}
        self.dict_thumbnails_duplicates = {}
        # register at thumbnail, so it can call us for reacting to state
        # Create secondary (or popup) window.
        self.root.protocol("WM_DELETE_WINDOW", self.close_handler)

        self.width  = 0 # for resize
        self.height = 0 # for resize

        self.Button_dupl = tk.Button(self.root)
        self.Button_dupl.place(relx=0.63, rely=0.195, relheight=.04, relwidth=.08)
        self.Button_dupl.configure(font = self.text_font, text='''Select Duplicate''')
        self.Button_dupl.config(command = self.dupl_handler)

        # Frame_canvas, canvas and horizontal scrollbar
        self.frame_canvas = tk.Frame(self.root)
        # adjust only the values in the three lines following
        rely = .5                   # relative vertical start of frame within parent
        rel_dist_bottom = .01       # relative distance between bottom of frame from bottom of parent 
        relheight_sb = 0.03         # relative height of horizontal scrollbar
        
        relheight = 1 - rely - rel_dist_bottom 
        self.frame_canvas.place(relx=0.005, rely=rely, relheight=relheight, relwidth=0.995)
        self.frame_canvas.configure(relief='flat', background = tools._bgcolor)
        self.frame_canvas.configure(background=tools._bgcolor_dbg) if self.debug else True # uncomment for same colour as window (default) or depend on debug
        self.frame_canvas.update()

        self.f = tk.Canvas(self.frame_canvas, bg="yellow")
        self.f.place(relx=0.01, rely=0.0, relheight=1 - relheight_sb, relwidth=.98)
        self.f.delete('all')
        self.f.update()

        # horizontal scrollbar for cancas
        self.H_I = Scrollbar(self.frame_canvas, orient = HORIZONTAL, command = self.xview)
        self.f.config(xscrollcommand=self.H_I.set)
        self.H_I.place(relx=0.01, rely=1, relheight= 1 - self.f.winfo_height() /  self.f.master.winfo_height(), relwidth=.98, anchor = tk.SW)

        # Bind keys to canvas for scrolling
        self.f.bind("<Left>",  lambda event: self.xview("scroll", -1, "units"))
        self.f.bind("<Right>", lambda event: self.xview("scroll",  1, "units"))
        self.f.bind("<Double-Button-1>", self.canvas_show)
        self.f.focus_set()
        
        # Frame for listbox duplicates
        self.frame_lb_duplicates = tk.Frame(self.root)
        self.frame_lb_duplicates.place(relx=0.01, rely=0.01, relheight=0.4, relwidth=0.6)
        self.frame_lb_duplicates.configure(relief='flat', highlightbackground="black", highlightthickness=1, background = tools._bgcolor)
        self.frame_lb_duplicates.configure(background=tools._bgcolor_dbg) if self.debug else True # uncomment for same colour as window (default) or depend on debug
        self.frame_lb_duplicates.update()

        # Listbox duplicates
        self.lb_duplicates = tk.Listbox(self.frame_lb_duplicates)
        self.lb_duplicates.configure(background="white")
        self.lb_duplicates.configure(disabledforeground="#a3a3a3")
        self.lb_duplicates.configure(font=self.text_font)
        self.lb_duplicates.configure(foreground="black")
        self.lb_duplicates.configure(highlightbackground="#d9d9d9")
        self.lb_duplicates.configure(highlightcolor="black")
        self.lb_duplicates.configure(selectbackground="#d9d9d9")
        self.lb_duplicates.configure(selectforeground="black")
        self.lb_duplicates.configure(selectmode='single')
        self.lb_duplicates.configure(exportselection=False)
        self.lb_duplicates_tooltip = TT.ToolTip(self.lb_duplicates, 'available cameras')
        self.lb_duplicates.update()

        #Scrollbars for listbox camera
        # Scrollbars
        HC = Scrollbar(self.frame_lb_duplicates, orient= HORIZONTAL, command = self.lb_duplicates.xview)
        VC = Scrollbar(self.frame_lb_duplicates, orient= VERTICAL,   command = self.lb_duplicates.yview)
        self.lb_duplicates.config(xscrollcommand = HC.set)
        self.lb_duplicates.config(yscrollcommand = VC.set)
        # place listbox and scrollbars
        d_n = .005 # distance from north
        d_s = .005
        tools.place_box_with_scrollbars(self, self.frame_lb_duplicates, self.lb_duplicates, HC, VC, .005, d_n, .005, d_s, .005)
        
        self.lb_duplicates.bind('<Double-1>', self.lb_double)

        for key in Globals.dict_duplicates[Globals.imagetype]:
            self.lb_duplicates.insert(END, key)
        self.lb_duplicates.select_set(0)

        # Create the context menu
        self.context_menu = tk.Menu(self.f, tearoff=0)
        self.context_menu.add_command(label="Exclude", command=self.canvas_image_exclude)    
        self.context_menu.add_command(label="Show"   , command=self.canvas_image_show)    
        self.context_menu.add_command(label="Restart", command=self.canvas_video_restart)    
        self.context_menu.add_command(label="Print"  , command=self.print_handler) 

        self.f.bind("<Button-3>", self.show_context_menu)    
        self.f.bind('<Motion>', self.tooltip_imagefile)    
        self.f.bind('+', lambda event: self.delay_decr(event))
        self.f.bind('-', lambda event: self.delay_incr(event))
        self.f.bind('0', lambda event: self.delay_deflt(event))
        
        self.timestamp = datetime.now()
        self.tooltiptext = ""
        self.tt = TT.ToolTip(self.f, "no images available", delay=0, follow = True)
        
        self.dict_file_image = {}
        self.dict_thumbnail_player = {}
        self.caller.button_duplicates.config(state = DISABLED) # Duplicates Window must not exist more than once

        # automatic font fit for all text widgets (central helper: tools.FontFitter)
        self.font_fitter = tools.FontFitter(
            self.text_font,
            class_params={
                "Label": {
                    "pad_x": 2,
                    "min_size": 9
                },
                "Button": {
                    "pad_x": 2,
                    "min_size": 7
                }
            }
        )
        self.font_fitter.exclude.update({self.lb_duplicates}) # exclude widgets from automatic resize
        
        self.root.bind("<Configure>", self.on_configure) # we want to know if size changes

        # force window height / width to work and call initial resize for fonts
        self.root.update_idletasks()
        self.resize()

        # 20260915 for better maintenace we convert the whole mechanism from callbacks to events, register event handler
        Globals.eventManager.bind("FileStateChanged", self.on_file_state_changed)
        Globals.eventManager.bind("Closing", self.on_closing) # if a window or a process like generate closes
        self.canvas_width_visible = 0
        self.active_video_player = None

    # 20260915: event handler for closing event
    def on_closing(self, event): #if a FS exists in dict_file_image delete entry
        if event.filename in self.dict_file_image:
            if self.dict_file_image[event.filename] is event.obj: # has been created by us, not by someone else
                del self.dict_file_image[event.filename]

    # the event handler for our file_state_changed event
    def on_file_state_changed(self, event):
        """Reagiere auf FileStateChanged nur, wenn das betroffene File
        gerade als Duplikat in diesem Fenster angezeigt wird."""
        duplicates = self.dict_thumbnails_duplicates.get(Globals.imagetype, {})
        if event.filename in duplicates:
            t = duplicates[event.filename]
            print(
                f"MyDuplicates received state changed event, file: {t.getFile()} "
                f"event-file: {event.filename} state: {t.getState()} new state: {event.state}"
            ) if self.debug else True
            t.setState(event.state)        
 
    def canvas_image_exclude(self): # calls canvas_exclude with self.event
        print("Context menu exlude")
        self.canvas_exclude(self.event)

    # 20260915 for better maintenace we convert the whole mechanism from callbacks to events
    def canvas_exclude(self, event):
        self.f.focus_set()

        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            #print("State is: " + str(thumbnail.getState()))
            if thumbnail.getState() == INCLUDE:
                new_state = EXCLUDE
            else: # toggle to not exclude, delete Item
                new_state = INCLUDE
            Globals.eventManager.generate(
                "FileStateChanged",
                FileStateEvent(thumbnail.getFile(), new_state)
            )

    def print_handler(self):
        """Kontext-Menue 'Print' in Duplicates: feuert einen PrintRequestEvent.

        - VIDEO: das MyFSVideo-Fenster wird geoeffnet; der Nutzer pausiert
          dort auf dem gewuenschten Frame und drueckt dort den Print-Button.
        - RAW: eine temporaere PNG-Datei aus dem eingebetteten JPEG der
          RAW-Datei erzeugen und diese an den PrintPreview uebergeben.
          Wenn kein eingebettetes JPEG vorhanden ist, wird postprocess()
          benutzt (langsam, aber liefert volle Sensor-Auflaesung).
        - STILL: Originaldatei geht direkt an den PrintPreview.

        Die eigentliche Drucklogik (PrintPreview-Verwaltung, Printer-Auswahl)
        liegt ausschliesslich in Dateimeister_support.
        """
        t = self.get_thumbnail(self.event)
        if t is None or t.is_broken():
            return

        if t.is_video():
            self.display_image(t)
            return

        if t.is_raw():
            import uuid
            import rawpy_loader
            pimg_pil = rawpy_loader.load_raw_embedded(t.getFile())
            if pimg_pil is None:
                tools.info_box(
                    f"RAW konnte nicht geladen werden: {t.getFile()}",
                    "fehler"
                )
                return
            filename = os.path.join(
                Globals.temp_files_path,
                f"print_{uuid.uuid4().hex}.png"
            )
            pimg_pil.save(filename, format="PNG")
        else:
            # STILL: Originaldatei geht direkt an den PrintPreview.
            filename = t.getFile()

        Globals.eventManager.generate(
            "PrintRequestEvent",
            PrintRequestEvent(filename, self)
        )


    def canvas_image_show(self):
        print("Context menu show")
        self.canvas_show(self.event)

    def canvas_show(self, event):
        self.f.focus_set()

        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            item_id = thumbnail.getId()
            self.display_image(thumbnail)

    def display_image(self, thumbnail):
        if thumbnail.is_broken(): # defekte Datei: keine Detailansicht
            print("Datei nicht lesbar, keine Detailansicht: " + thumbnail.getFile())
            return
        file = thumbnail.getShowfile()
        if file == "none":
            # No preview available (e.g. RAW without an accompanying JPEG).
            # On double click the detail view should open with the
            # original file.
            file = thumbnail.getFile()
        # Reuse an existing detail window if one is already open for this file.        # wenn das Bild schon in einem Fenster angezeigt wird, dann verwenden wir dieses
        if file in self.dict_file_image:
            print ("FSImage exists for file: " + file) if self.debug else True
            fs_image = self.dict_file_image[file]
            fs_image.activate()
        else: # ein neues Objekt anlegen und in dict_file_image eintragen
            if file != 'none':
                print ("FSImage does not exist for file: " + file) if self.debug else True
                if thumbnail.is_video():
                    self.stop_all_players() # we dont want noise from players in Main Window
                    fs_image = FV.MyFSVideo(
                        file = file, 
                        thumbnail = thumbnail, 
                        caller = self,
                        str_title_prefix = "",
                        str_include = "Include",
                        str_exclude = "Exclude",
                        str_included = "Included",
                        str_excluded = "Excluded",
                        temp_dir = Globals.temp_files_path,
                        num_thumbnails = Globals.num_video_thumbnails, 
                        mpv_path = Globals.mpv_path, 
                        ffprobe_path = Globals.ffprobe_path,
                        debug = self.debug
                    )
                    
                else: # STILL
                    d = getattr(self.caller, "dict_modified_images", None)
                    h = None
                    if isinstance(d, dict):
                        h = d.setdefault(Globals.imagetype, {})
                    fs_image = FS.MyFSImage(
                        file = file, 
                        thumbnail = thumbnail, 
                        caller = self,
                        str_title_prefix = "Dateimeister: ", 
                        str_include = "Include",
                        str_exclude = "Exclude",
                        str_included = "Included",
                        str_excluded = "Excluded",
                        dict_modified_images = h,
                        debug = self.debug
                    )

                self.dict_file_image[file] = fs_image

    def display_duplicate(self, target_file):
        self.caller.stop_all_players() # should not continue running
        self.release_players()
        self.f.delete('all')
        self.thumbnails_duplicates[Globals.imagetype] = []
        self.dict_thumbnails_duplicates[Globals.imagetype] = {}
        list_duplicate_sourcefiles = Globals.dict_duplicates[Globals.imagetype][target_file]
        self.lastposition = 0
        self.num_images = 0
        # distance from border for text-boxes
        dist_text  = 10
        # distance from border for image-frame
        dist_frame = 20
        height_scrollbar = self.H_I.winfo_height()

        for source_file in list_duplicate_sourcefiles:
            thumbnail = Globals.dict_thumbnails[Globals.imagetype][source_file]
            showfile = thumbnail.getShowfile()
            state = thumbnail.getState() # we want to use the current state and copy it to the duplicate-thumbnail
            self.canvas_width_visible = self.f.winfo_width() # Fensterbreite
            if showfile != 'none':
                canvas_height = self.f.winfo_height() - self.H_I.winfo_height()
                canvas_width  = self.f.winfo_width()
                player = None

                if thumbnail.is_video():
                    # Video: Player besorgen (neu oder vorhanden)
                    if (thumbnail not in self.dict_thumbnail_player): #we need a new one
                        print("try to create new videoplayer...")
                        player = DV.VideoPlayer(self.root, thumbnail.getFile(), self.f, canvas_width, canvas_height)
                        self.dict_thumbnail_player[thumbnail] = player
                    else:
                        player = self.dict_thumbnail_player[thumbnail]
                    image_width, image_height, pimg = player.get_photo()
                elif thumbnail.is_raw():
                    # RAW: eingebettetes JPEG laden, auf Canvas-Hoehe skalieren.
                    # Kein Image.open, weil das bei NEF/RAF/etc. fehlschlaegt.
                    import rawpy_loader
                    img = rawpy_loader.load_raw_embedded(thumbnail.getFile())
                    if img is None:
                        print("RAW not displayable in duplicates: " + thumbnail.getFile()) if self.debug else True
                        image_height = canvas_height
                        image_width  = int(canvas_height * 4 / 3)
                        pimg = None
                    else:
                        image_width_orig, image_height_orig = img.size
                        faktor = canvas_height / image_height_orig
                        newsize = (int(image_width_orig * faktor), int(image_height_orig * faktor))
                        img = img.resize(newsize, Image.Resampling.LANCZOS)
                        image_width, image_height = img.size
                        pimg = ImageTk.PhotoImage(img, master = self.f)
                else:
                    # STILL (JPEG/PNG): Originaldatei laden
                    img  = Image.open(showfile)
                    image_width_orig, image_height_orig = img.size
                    faktor = canvas_height / image_height_orig
                    newsize = (int(image_width_orig * faktor), int(image_height_orig * faktor))
                    img = img.resize(newsize, Image.Resampling.LANCZOS)
                    image_width, image_height = img.size
                    pimg = ImageTk.PhotoImage(img, master = self.f)

                # --- DEBUG ---
                print(f"DEBUG display_duplicate: process_type={thumbnail.get_process_type()}, showfile={showfile}") if self.debug else True
                if not thumbnail.is_video():
                    print(f"DEBUG:   orig={image_width_orig}x{image_height_orig}, "
                          f"canvas_height={canvas_height}, faktor={faktor:.4f}, "
                          f"newsize={newsize}") if self.debug else True
                print(f"DEBUG:   image_width={image_width}, image_height={image_height}, "
                      f"pimg={'None' if pimg is None else 'ok'}") if self.debug else True
                # --- ENDE DEBUG ---

                if pimg is not None:
                    id = self.f.create_image(self.lastposition, 0, anchor='nw', image=pimg, tags='images')
                else:
                    # Fallback: blaues Rechteck, wenn das Bild nicht geladen werden konnte
                    id = self.f.create_rectangle(self.lastposition, 0, self.lastposition + image_width, canvas_height, fill="blue", tags='images')

                text_id = self.f.create_text(self.lastposition + dist_text, dist_text, text="EXCLUDE", fill="red", font=('Helvetica 10 bold'), anchor=tk.NW, tag="text")
                rect_id = self.f.create_rectangle(self.f.bbox(text_id), outline="blue", fill="white", tag='rect')
                # the frame for selected image, consisting of 4 lines because there is no opaque rectangle in tkinter
                north_west = (self.lastposition + dist_frame, dist_frame)
                north_east = (self.lastposition + image_width - dist_frame, dist_frame)
                south_west = (self.lastposition + dist_frame, image_height - dist_frame)
                south_east = (self.lastposition + image_width - dist_frame, image_height - dist_frame)
                line_north = self.f.create_line(north_west, north_east, dash=(1, 1), fill="red", tags="imageframe")
                line_east  = self.f.create_line(north_east, south_east, dash=(1, 1), fill="red", tags="imageframe")
                line_south = self.f.create_line(south_west, south_east, dash=(1, 1), fill="red", tags="imageframe")
                line_west  = self.f.create_line(north_west, south_west, dash=(1, 1), fill="red", tags="imageframe")
                frameids = (line_north, line_east, line_south, line_west)

                self.f.tag_raise("rect")
                self.f.tag_raise("text")
                self.f.tag_raise("line")
                if player is not None:
                    player.setId(id)
                    player.resize()

                # we must also create a thumbnail_list for duplicate images, or the garbage collector will delete images
                mts = os.stat(thumbnail.getFile()).st_mtime

                myimage = MyThumbnail(
                    image=pimg,
                    pmain=self.caller,
                    start=self.lastposition,
                    end=self.lastposition + image_width,
                    file=thumbnail.getFile(),
                    mts=mts,
                    showfile=showfile,
                    id=id,
                    text_id=text_id,
                    rect_id=rect_id,
                    frameids=frameids,
                    lineno=0,
                    player=player,
                    duplicate='j',
                    canvas=self.f,
                    targetfile=None,
                    process_type=thumbnail.get_process_type(),
                    parent=thumbnail,
                )

                myimage.set_broken(thumbnail.is_broken()) # from "parent"
                self.thumbnails_duplicates[Globals.imagetype].append(myimage)
                myimage.setState(state)
                self.dict_thumbnails_duplicates[Globals.imagetype][thumbnail.getFile()] = myimage
                self.lastposition += image_width + Globals.gap
            else: # wir haben kein Bild, ein Rechteck einfügen
                canvas_height = self.f.winfo_height() - self.H_I.winfo_height()
                canvas_width  = self.f.winfo_width()
                image_height = canvas_height
                image_width  = int(canvas_height * 4 / 3)
                id = self.f.create_rectangle(self.lastposition, 0, self.lastposition + image_width, canvas_height, fill="blue", tags='images')
                text_id = self.f.create_text(self.lastposition, 0, text="EXCLUDE", fill="red", font=('Helvetica 10 bold'), anchor=tk.NW, tag="text")
                rect_id = self.f.create_rectangle(self.f.bbox(text_id), outline="blue", fill="white")
                north_west = (self.lastposition + dist_frame, dist_frame)
                north_east = (self.lastposition + image_width - dist_frame, dist_frame)
                south_west = (self.lastposition + dist_frame, image_height - dist_frame)
                south_east = (self.lastposition + image_width - dist_frame, image_height - dist_frame)
                line_north = self.f.create_line(north_west, north_east, dash=(1, 1), fill="red", tags="imageframe")
                line_east  = self.f.create_line(north_east, south_east, dash=(1, 1), fill="red", tags="imageframe")
                line_south = self.f.create_line(south_west, south_east, dash=(1, 1), fill="red", tags="imageframe")
                line_west  = self.f.create_line(north_west, south_west, dash=(1, 1), fill="red", tags="imageframe")
                frameids = (line_north, line_east, line_south, line_west)
                self.f.tag_raise("text")
                mts = os.stat(thumbnail.getFile()).st_mtime

                myimage = MyThumbnail(
                    image=0,
                    pmain=self.caller,
                    start=self.lastposition,
                    end=self.lastposition + image_width,
                    file=thumbnail.getFile(),
                    mts=mts,
                    showfile=showfile,
                    id=id,
                    text_id=text_id,
                    rect_id=rect_id,
                    frameids=frameids,
                    lineno=0,
                    player=None,
                    duplicate='j',
                    canvas=self.f,
                    targetfile=None,
                    process_type=thumbnail.get_process_type(),
                    parent=thumbnail,
                )

                myimage.set_broken(thumbnail.is_broken()) # from "parent"
                self.thumbnails_duplicates[Globals.imagetype].append(myimage)
                self.dict_thumbnails_duplicates[Globals.imagetype][thumbnail.getFile()] = myimage
                self.lastposition += image_width + Globals.gap
            self.num_images += 1

        self.lastposition -= Globals.gap
        if len(self.thumbnails_duplicates[Globals.imagetype]) > 0:
            thumbnail = self.thumbnails_duplicates[Globals.imagetype][-1]
            rect_len = self.canvas_width_visible - (thumbnail.getEnd() - thumbnail.getStart() + Globals.gap)
            self.f.create_rectangle(self.lastposition, 0, self.lastposition + rect_len, canvas_height, fill="yellow")
            self.f.config(scrollregion=self.f.bbox('all'))
            self.canvas_width_images = self.f.bbox('images')[2]
            self.canvas_width_all    = self.f.bbox('all')[2]

        self.f.xview('moveto', 0)
        self.f.focus_set()

    def canvas_video_restart(self):
        print("Context menu restart")
        self.f.focus_set()

        canvas_x = self.f.canvasx(self.event.x)
        canvas_y = self.f.canvasy(self.event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            player = thumbnail.getPlayer()
            if player is not None: # this is a video
                player.restart()

    def show_context_menu(self, event):
        # das Event müssen wir speichern, da die eigenlichen Funktionen die x und y benötigen
        self.event = event
        # falls wir keine anzeigbare Datei haben, müssen wir show-Item disablen
        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            if thumbnail.getImage() == 0:
                print(" No Image availabl for " + thumbnail.getFile())
                self.context_menu.entryconfig(1, state="disabled")
            else:
                self.context_menu.entryconfig(1, state="normal")
            if thumbnail.getState() == INCLUDE:
                self.context_menu.entryconfig(0, label = "Exclude " + thumbnail.getFile())
            else:
                self.context_menu.entryconfig(0, label = "Include " + thumbnail.getFile())
            self.context_menu.entryconfig(1, label = "Show " + thumbnail.getFile())
            self.context_menu.post(event.x_root, event.y_root)
    
    def tooltip_imagefile(self, event):
        tsnow = datetime.now()
        tdiff = abs(tsnow - self.timestamp)
        milliseconds = tdiff.days * 86400 * 1000 + tdiff.seconds * 1000 + tdiff.microseconds / 1000
        if  milliseconds > 200:
            #print("Timer has finished, milliseconds is: ", milliseconds) if self.debug else True
            self.timestamp = tsnow
        else:
            return
        # Tooltip
        #x, y = canvas.winfo_pointerxy()
        text = "no image available"
        # canvas is drawn before the thumbnails are created, so check existence and length
        if Globals.imagetype in self.thumbnails_duplicates and len(self.thumbnails_duplicates[Globals.imagetype]) > 0:
            canvas_x = self.f.canvasx(event.x)
            canvas_y = self.f.canvasy(event.y)
            thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
            if thumbnail is not None:
                text = "{:s}\n created {:s} size {:.3f}".format(thumbnail.getFile(), thumbnail.get_filectime(), thumbnail.get_filesize())
                #print("Image clicked: " + text)
            if text != self.tooltiptext:
                self.tt.update(text)
                self.tooltiptext = text
                self.stop_all_players()
                # if file is video, play video
                if thumbnail is not None:
                    self.tt_file = thumbnail.getFile()
                    player = thumbnail.getPlayer()
                    if player is not None: # this is a video
                        player.pstart()
                        fps   = player.getFPS()
                        player.setDelay(int(1000 / fps))
                        fc    = player.getFrameCount()
                        delay = player.getDelay()
                        frames_per_second = 1000 / delay
                        duration_in_seconds = fc / frames_per_second
                        #print ("FPS is: ", fps, " Total Num of Frames is: ", fc, " Delay is: ", delay, " calc duration is: " + str(duration_in_seconds))
                        self.context_menu.entryconfig(2, state="normal")
                        self.context_menu.entryconfig(3, label="Print from video detail")
                    else:
                        self.context_menu.entryconfig(2, state="disabled")
                        self.context_menu.entryconfig(3, label="Print")
                        
    def delay_decr(self, event): # speed +
        self.f.focus_set()
        delta = -5
        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            player = thumbnail.getPlayer()
            if player is not None: # a video
                delay = player.getDelay()
                if delay + delta > 5:
                    player.setDelay(delay + delta)

    def delay_incr(self, event): # speed -
        self.f.focus_set()
        delta = 5
        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            player = thumbnail.getPlayer()
            if player is not None: # a video
                delay = player.getDelay()
                if delay + delta < 200:
                    player.setDelay(delay + delta)

    def delay_deflt(self, event): # speed normal
        self.f.focus_set()
        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        if thumbnail is not None:
            player = thumbnail.getPlayer()
            if player is not None: # a video
                delay = player.getDelay()
                player.setDelay(int(1000 / player.getFPS()))
                
    def lb_double(self, event):
        cs = self.lb_duplicates.curselection()
        self.thisduplicate = self.lb_duplicates.get(cs)
        #print("Duplicate selected: " + self.thisduplicate)
        self.display_duplicate(self.thisduplicate)
    
    def scrollx(self, amount, unit):
        #print("scroll command: " + str(amount) + ' ' + unit)
        self.f.xview_scroll(amount, unit)
        return "break"
     
    def dupl_handler(self):
        cs = self.lb_duplicates.curselection()
        self.thisduplicate = self.lb_duplicates.get(cs)
        #print("Duplicate selected: " + self.thisduplicate)
        self.stop_all_players()
        self.display_duplicate(self.thisduplicate)

    def close_handler(self): #calles when window is closing
        self.stop_all_players() # unregister to avoid calls after duplicate has been destroyed
        self.release_players()
        Globals.eventManager.unbind("FileStateChanged", self.on_file_state_changed)
        Globals.eventManager.unbind("Closing", self.on_closing)
        Globals.eventManager.generate(
            "Closing",
            ClosingEvent(None, self) # file, self, see tools, file = None means this is no FS
        )
        self.caller.button_duplicates.config(state = NORMAL)
        self.caller.win_duplicates = None
        self.root.destroy()
        
    def stop_all_players(self):
        # stop all video players
        self.caller.button_duplicates.config(state = DISABLED)
        if Globals.imagetype in self.thumbnails_duplicates:
            for t in self.thumbnails_duplicates[Globals.imagetype]: # stop all running players
                thisplayer = t.getPlayer()
                if thisplayer is not None:
                    if thisplayer.getRun(): # running
                        thisplayer.pstop()
                        #print ("Stop player for: " + t.getFile())
    
    def release_players(self, keys=None):
        """pstop + destroy all Players in keys (None = all)."""
        for key in (list(Globals.thumbnails.keys()) if keys is None else keys):
            for t in Globals.thumbnails.get(key, []):
                p = t.getPlayer()
                if p is not None:
                    try:
                        p.pstop()
                        p.destroy()
                    except Exception:
                        pass
                    t.setPlayer(None)
        self.active_video_player = None

    def on_configure(self, event):
        x = event.widget
        if x == self.root:
            if (self.width != event.width or self.height != event.height):
                if self.player: # Video we have to pause the player
                    self.caller.stop_all_players() # should not continue running 
                self.timer.start()

    def resize(self):
        # display debug info for resize, this is very difficult to debug
        self.debug_info_resize("TIMER") if self.debug else True
        old_width  = self.width
        old_height = self.height
        # we use the new dimension of the frame for calculating fontsize needed
        self.root.update_idletasks()
        new_width  = self.root.winfo_width()
        new_height = self.root.winfo_height()
        if (old_width != new_width or old_height != new_height):
            # store new values
            self.width  = new_width
            self.height = new_height
            self.text_font.configure(size=tools.calc_fontsize(self.physical_width, self.physical_height, self.width, self.height, self.debug))
            self.font_fitter.fit(self.root)            
            if self.thisduplicate:
                self.display_duplicate(self.thisduplicate)

    def debug_info_resize(self, text):
        print("{:s} elapsed start resize".format(text))

    def xview(self, *args):
        print (*args)
        s1 = 0.0
        s2 = 1.0
        scrolldelta = 0
        width_scrollbar = self.H_I.winfo_width()
        #print ("Scroll Canvas totale Breite(Images): " + str(self.canvas_width_images) + " totale Breite(All): " + str(self.canvas_width_all) \
        #    + " visible: " + str(self.canvas_width_visible) + " Scrollbarwidth: " + str(width_scrollbar) + " BBOX: " + str(self.f.bbox('all')))
        slider_width = int((self.canvas_width_visible / self.canvas_width_all) * width_scrollbar)
        # aktuelle Scroll-Position des Canvas
        canvas_x = self.f.canvasx(0)
        canvas_y = self.f.canvasy(0)
        # aktuelle position der Scrollbar
        scrollposition = self.H_I.get()[0]
        
        #print("scroll_position_H_I: " + str(canvas_x) + " scroll_position Scrollbar: " + str(scrollposition))
        # wenn wir die Pfeiltasten betätigen, wollen wir auf den Anfang des nächsten (vorherigen) Bildes scrollen.
        # wenn das aktuelle Bild nur teilweise zusehen ist, scrollen wir bei Linkstaste auf den Bildbeginn
        if len(args) == 3 and args[2] == "units":
            # den scrollbetrag auf die Größe des Bildes am linken Rand setzen
            thumbnail, index = self.get_thumbnail_by_position(canvas_x + 11, canvas_y)
            if thumbnail is not None:
                if int(args[1]) > 0:
                    scrolldelta = (thumbnail.getEnd() - canvas_x + Globals.gap)
                else:
                    if canvas_x - thumbnail.getStart() > 10: # Bild links abgeschnitten, an den Anfang scrollen
                        scrolldelta = (thumbnail.getStart() - canvas_x) # ist dann negativ, was wir ja wollen
                        #print("Bild links abgeschnitten, weil canvas_x = " + str(canvas_x) + " und Bildstart = " + str(thumbnail.getStart()))
                    else: #Bild ist vollständig zu sehen, also zurück zum nächsten
                        if index > 0: # es gibt einen Vorgänger
                            scrolldelta = (self.thumbnails_duplicates[Globals.imagetype][index - 1].getStart()) - canvas_x
                            #print("Vorgänger ist: " + Globals.thumbnails[Globals.imagetype][index - 1].getFile() + " Start: " + str(Globals.thumbnails[Globals.imagetype][index - 1].getStart())\
                            #    + " canvas_x is: " + str(canvas_x) + " scrolldelta is: " + str(scrolldelta))
                
                new_canvas_x = canvas_x + scrolldelta
                # nach links scrollen machr keinen Sinn, wenn wir schon ganz links stehen, analog rechts
                if (int(args[1]) < 0 and canvas_x <= 0) or (int(args[1]) > 0 and new_canvas_x >= self.canvas_width_images):
                   return
                s2 = new_canvas_x / self.canvas_width_all
                s1 = (new_canvas_x - slider_width) / self.canvas_width_all
                print ("new Scroll posiion in canvas  is: " + str(new_canvas_x) + " S1, S2 = " + str(s1) + "," + str(s2) + " slider-widt: " + str(slider_width))
            self.H_I.set(s1, s2)
            self.f.xview('moveto', s2)
        else:
            #if (1 == 0):
                #return
            self.f.xview(*args)

    def get_thumbnail(self, event):
        """Liefert das Thumbnail an der Mausposition oder None."""
        canvas_x = self.f.canvasx(event.x)
        canvas_y = self.f.canvasy(event.y)
        thumbnail, index = self.get_thumbnail_by_position(canvas_x, canvas_y)
        return thumbnail

    def get_thumbnail_by_position(self, canvas_x, canvas_y):
        index = -1
        found = False
        # The dict may not contain an entry for Globals.imagetype yet (e.g.
        # before the first display_duplicate call). Return (None, None) in
        # that case instead of raising a KeyError.
        thumbs = self.thumbnails_duplicates.get(Globals.imagetype, [])
        for thumbnail in thumbs:
            start = thumbnail.getStart()
            end   = thumbnail.getEnd()
            if (canvas_x >= start and canvas_x <= end):
                index = thumbs.index(thumbnail)
                found = True
                break
        if not found:
            thumbnail = None
            index = None
        return (thumbnail, index)    
    
    def __del__(self):
        self.a = 1
        print("*** Deleting MyDuplicates-Objekt. Imagetype is " + str(Globals.imagetype))

