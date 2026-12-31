#! /usr/bin/env python3
#  -*- coding: utf-8 -*-

# Message Output from generated scripts
import re
import locale
import ctypes
import time
import operator
import copy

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
from datetime import datetime, timezone

class ScrollableCanvas(tk.Canvas):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.bind("<Configure>", self.on_configure)
        self.select_ctr = 0

    def on_configure(self, event):
        self.configure(scrollregion=self.bbox("all"))
        #print ("<Configure> called")

class MyProcesslistWindow:
    line_width = 5
    line_color = "red"
   # The class "constructor" - It's actually an initializer 
    def __init__(self, caller_close_function, caller_display_function, dict_processlist, debug, debug_p):
        self.root = tk.Toplevel()
        self.pf_close   = caller_close_function
        self.pf_display = caller_display_function
        self.initialized = False
        
        self.root.protocol("WM_DELETE_WINDOW", self.close_handler)

        screen_width  = int(self.root.winfo_screenwidth() * 0.7)
        screen_height = int(self.root.winfo_screenheight() * 0.5)
        print("Bildschirm ist " + str(screen_width) + " x " + str(screen_height))
        width,height=screen_width,screen_height
        v_dim=str(width)+'x'+str(height)
        self.root.geometry(v_dim)
        self.root.resizable(True, True)

        self.dict_processlist = dict_processlist
        self.debug   = debug
        self.debug_p = debug_p
        self.procstep_selected = None
        self.dict_text_processid = {}
        self.list_process_list = []
        self.list_process_undo = []

        # resizable font
        self.text_font = Font(family="Helvetica", size=6)
        self.width  = 0
        self.height = 0
        self.frame_labels_height = 0.04 # needed for calculation of font size
        self.label_height = 0.7 # needed for calculation of font size
        self.frame_labels_canvas_height = 0.04
        self.frame_canvas_height = 0.5 # neeeded for calculation of frames for proc (subtracted) and canvas (relative height)

        self.Frame_labels = tk.Frame(self.root)
        self.Frame_labels.place(relx=.01, rely=0.00, relheight=self.frame_labels_height, relwidth=0.98)
        self.Frame_labels.configure(relief='flat')
        self.Frame_labels.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug

        self.Label_hist_ctr = tk.Label(self.Frame_labels)
        self.Label_hist_ctr.place(relx=0.0, rely=0.0, relheight=self.label_height, relwidth=0.25)
        self.Label_hist_ctr.configure(anchor=tk.NW)
        self.Label_hist_ctr.configure(font=self.text_font)
        self.Label_hist_ctr_text = "Num Hist: {:d}"
        st = self.Label_hist_ctr_text.format(0)
        self.Label_hist_ctr.configure(text = st)

        self.Label_list_ctr = tk.Label(self.Frame_labels)
        self.Label_list_ctr.place(relx=0.34, rely=0.0, relheight=self.label_height, relwidth=0.25)
        self.Label_list_ctr.configure(anchor=tk.NW)
        self.Label_list_ctr.configure(font=self.text_font)
        self.Label_list_ctr_text = "Num List: {:d}"
        st = self.Label_list_ctr_text.format(0)
        self.Label_list_ctr.configure(text = st)

        self.Label_undo_ctr = tk.Label(self.Frame_labels)
        self.Label_undo_ctr.place(relx=0.68, rely=0.0, relheight=self.label_height, relwidth=0.25)
        self.Label_undo_ctr.configure(anchor=tk.NW)
        self.Label_undo_ctr.configure(font=self.text_font)
        self.Label_undo_ctr_text = "Num Undo: {:d}"
        st = self.Label_undo_ctr_text.format(0)
        self.Label_undo_ctr.configure(text = st)

        # Frame for process_hist
        self.Frame_process_hist = tk.Frame(self.root)
        self.Frame_process_hist.place(relx=.01, rely= self.frame_labels_height + .01, relheight= 1 - self.frame_labels_height - self.frame_canvas_height, relwidth=0.32)
        self.Frame_process_hist.configure(relief='flat')
        self.Frame_process_hist.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug

        # Apply button centered directly above the hist listbox
        self.button_apply_relheight = 0.08
        self.button_apply = tk.Button(self.Frame_process_hist, text="Apply", command=self.apply_selected_process)
        self.button_apply.place(relx=0.25, rely=0.0, relheight=self.button_apply_relheight, relwidth=0.5)

        # listbox for process_hist
        self.listbox_process_hist_rely = .10
        self.listbox_process_hist_relheight = .80
        self.listbox_process_hist_relwidth  = .9
        self.listbox_process_hist_var = tk.StringVar()
        self.listbox_process_hist = tk.Listbox(self.Frame_process_hist)
        self.listbox_process_hist.place(relx=.0, rely=self.listbox_process_hist_rely, relheight= self.listbox_process_hist_relheight, relwidth=self.listbox_process_hist_relwidth)
        self.listbox_process_hist.configure(font=self.text_font)
        self.listbox_process_hist.configure(selectmode='single')
        self.listbox_process_hist.configure(listvariable=self.listbox_process_hist_var)

        # Scrollbars for process_hist
        self.Frame_process_hist.update()
        w = self.Frame_process_hist.winfo_width()
        h = self.Frame_process_hist.winfo_height()
        f = 4000 / w # for 4k screen appr. 1
        b = f * w / 50000
        r = w / h
        print("frame width / height = {:d}, {:d}".format(w, h)) if self.debug else True
        self.vi_process_hist = tk.Scrollbar(self.Frame_process_hist, orient= VERTICAL)
        self.vi_process_hist.place(relx = self.listbox_process_hist_relwidth, rely = self.listbox_process_hist_rely, relheight = self.listbox_process_hist_relheight, relwidth = min(max(b, 0.005 * f), .03), anchor = tk.NW)
        self.vi_process_hist.config(command = self.listbox_process_hist.yview)
        self.listbox_process_hist.config(yscrollcommand = self.vi_process_hist.set)
        self.hi_process_hist = tk.Scrollbar(self.Frame_process_hist, orient= HORIZONTAL)
        self.hi_process_hist.place(relx = 0, rely = self.listbox_process_hist_rely + self.listbox_process_hist_relheight, relheight = min(max(b * r, 0.005 * f * r), .03 * r), relwidth = self.listbox_process_hist_relwidth, anchor = tk.NW)
        self.hi_process_hist.config(command = self.listbox_process_hist.xview)
        self.listbox_process_hist.config(xscrollcommand = self.hi_process_hist.set)
        self.listbox_process_hist.bind('<Double-1>', self.listbox_process_hist_double)
        self.listbox_process_hist.bind('<ButtonPress-1>', self.listbox_process_hist_button_press_1)
        self.listbox_process_hist.bind("<<ListboxSelect>>", self.listbox_process_hist_selection_changed)
        self.listbox_process_hist.bind("<Down>", self.listbox_process_hist_arrow_down)
        self.listbox_process_hist.bind("<Up>", self.listbox_process_hist_arrow_up)
        self.listbox_process_hist_selection = 0

        # Frame for process_list
        self.Frame_process_list = tk.Frame(self.root)
        self.Frame_process_list.place(relx=.34, rely= self.frame_labels_height + .01, relheight= 1 - self.frame_labels_height - self.frame_canvas_height, relwidth=0.32)
        self.Frame_process_list.configure(relief='flat')
        self.Frame_process_list.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug

        # listbox for process_list
        self.listbox_process_list_relheight = .9
        self.listbox_process_list_relwidth  = .9
        self.listbox_process_list_var = tk.StringVar()
        self.listbox_process_list = tk.Listbox(self.Frame_process_list)
        self.listbox_process_list.place(relx=.0, rely=0, relheight= self.listbox_process_list_relheight, relwidth=self.listbox_process_list_relwidth)
        self.listbox_process_list.configure(font=self.text_font)
        self.listbox_process_list.configure(selectmode='single')
        self.listbox_process_list.configure(listvariable=self.listbox_process_list_var)

        # Scrollbars for process_list
        self.Frame_process_list.update()
        w = self.Frame_process_list.winfo_width()
        h = self.Frame_process_list.winfo_height()
        f = 4000 / w # for 4k screen appr. 1
        b = f * w / 50000
        r = w / h
        print("frame width / height = {:d}, {:d}".format(w, h)) if self.debug else True
        self.vi_process_list = tk.Scrollbar(self.Frame_process_list, orient= VERTICAL)
        self.vi_process_list.place(relx = self.listbox_process_list_relwidth, rely = 0, relheight = self.listbox_process_list_relheight, relwidth = min(max(b, 0.005 * f), .03), anchor = tk.NW)
        self.vi_process_list.config(command = self.listbox_process_list.yview)
        self.listbox_process_list.config(yscrollcommand = self.vi_process_list.set)
        self.hi_process_list = tk.Scrollbar(self.Frame_process_list, orient= HORIZONTAL)
        self.hi_process_list.place(relx = 0, rely = self.listbox_process_list_relheight, relheight = min(max(b * r, 0.005 * f * r), .03 * r), relwidth = self.listbox_process_list_relwidth, anchor = tk.NW)
        self.hi_process_list.config(command = self.listbox_process_list.xview)
        self.listbox_process_list.config(xscrollcommand = self.hi_process_list.set)
        self.listbox_process_list.bind('<Double-1>', self.listbox_process_list_double)

        # Frame for process_undo
        self.Frame_process_undo = tk.Frame(self.root)
        self.Frame_process_undo.place(relx=.67, rely= self.frame_labels_height + .01, relheight= 1 - self.frame_labels_height - self.frame_canvas_height, relwidth=0.32)
        self.Frame_process_undo.configure(relief='flat')
        self.Frame_process_undo.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug

        # listbox for process_undo
        self.listbox_process_undo_relheight = .9
        self.listbox_process_undo_relwidth  = .9
        self.listbox_process_undo_var = tk.StringVar()
        self.listbox_process_undo = tk.Listbox(self.Frame_process_undo)
        self.listbox_process_undo.place(relx=.0, rely=0, relheight= self.listbox_process_undo_relheight, relwidth=self.listbox_process_undo_relwidth)
        self.listbox_process_undo.configure(font=self.text_font)
        self.listbox_process_undo.configure(selectmode='single')
        self.listbox_process_undo.configure(listvariable=self.listbox_process_undo_var)

        # Scrollbars for process_undo
        self.Frame_process_undo.update()
        w = self.Frame_process_undo.winfo_width()
        h = self.Frame_process_undo.winfo_height()
        f = 4000 / w # for 4k screen appr. 1
        b = f * w / 50000
        r = w / h
        print("frame width / height = {:d}, {:d}".format(w, h)) if self.debug else True
        self.vi_process_undo = tk.Scrollbar(self.Frame_process_undo, orient= VERTICAL)
        self.vi_process_undo.place(relx = self.listbox_process_undo_relwidth, rely = 0, relheight = self.listbox_process_undo_relheight, relwidth = min(max(b, 0.005 * f), .03), anchor = tk.NW)
        self.vi_process_undo.config(command = self.listbox_process_undo.yview)
        self.listbox_process_undo.config(yscrollcommand = self.vi_process_undo.set)
        self.hi_process_undo = tk.Scrollbar(self.Frame_process_undo, orient= HORIZONTAL)
        self.hi_process_undo.place(relx = 0, rely = self.listbox_process_undo_relheight, relheight = min(max(b * r, 0.005 * f * r), .03 * r), relwidth = self.listbox_process_undo_relwidth, anchor = tk.NW)
        self.hi_process_undo.config(command = self.listbox_process_undo.xview)
        self.listbox_process_undo.config(xscrollcommand = self.hi_process_undo.set)
        self.listbox_process_undo.bind('<Double-1>', self.listbox_process_undo_double)

        # Frame for canvas labels
        self.Frame_labels_canvas = tk.Frame(self.root)
        self.Frame_labels_canvas.place(relx=.01, rely=1 - self.frame_canvas_height + .01, relheight=self.frame_labels_canvas_height, relwidth=0.98)
        self.Frame_labels_canvas.configure(relief='flat')
        self.Frame_labels_canvas.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug

        self.Label_source_ctr = tk.Label(self.Frame_labels_canvas)
        self.Label_source_ctr.place(relx=0.0, rely=0.0, relheight=self.label_height, relwidth=0.3)
        self.Label_source_ctr.configure(anchor=tk.NW)
        self.Label_source_ctr.configure(font=self.text_font)
        self.Label_source_ctr.configure(text='Num Images Source: 0')

        self.Label_target_ctr = tk.Label(self.Frame_labels_canvas)
        self.Label_target_ctr.place(relx=.5, rely=0.0, relheight=self.label_height, relwidth=0.3)
        self.Label_target_ctr.configure(anchor=tk.NW)
        self.Label_target_ctr.configure(font=self.text_font)
        self.Label_target_ctr.configure(text='Num Images Target: 0')

        # Frame for source canvas
        self.Frame_source = tk.Frame(self.root)
        self.Frame_source.place(relx=.01, rely= 1 - self.frame_canvas_height + self.frame_labels_canvas_height + .01, relheight= self.frame_canvas_height - .08, relwidth=0.48)
        self.Frame_source.configure(relief='flat')
        self.Frame_source.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug
        
        # canvas source with scrollbars
        self.source_canvas = ScrollableCanvas(self.Frame_source, bg="yellow")
        self.source_canvas.place(relx=0.0, rely=0.0, relheight=.98, relwidth=.98)

        self.V_source = tk.Scrollbar(self.Frame_source, orient = tk.VERTICAL)
        self.V_source.config(command=self.source_canvas.yview)
        self.source_canvas.config(yscrollcommand=self.V_source.set)
        self.V_source.place(relx = 1, rely = 0,     relheight = 0.98, relwidth = 0.02, anchor = tk.NE)        

        self.H_source = tk.Scrollbar(self.Frame_source, orient = tk.HORIZONTAL)
        self.H_source.config(command=self.source_canvas.xview)
        self.source_canvas.config(xscrollcommand=self.H_source.set)
        self.H_source.place(relx = 0, rely = 1, relheight = 0.04, relwidth = 0.98, anchor = tk.SW)

        self.source_canvas.bind("<Left>",  lambda event: self.source_canvas.xview(tk.SCROLL, -1, "unit"))
        self.source_canvas.bind("<Right>", lambda event: self.source_canvas.xview(tk.SCROLL,  1, "unit"))
        self.source_canvas.bind("<Up>",    lambda event: self.source_canvas.yview(tk.SCROLL, -1, "unit"))
        self.source_canvas.bind("<Down>",  lambda event: self.source_canvas.yview(tk.SCROLL,  1, "unit"))

        # Frame for target canvas
        self.Frame_target = tk.Frame(self.root)
        self.Frame_target.place(relx=.5, rely= 1 - self.frame_canvas_height + self.frame_labels_canvas_height + .01, relheight= self.frame_canvas_height - .08, relwidth=0.48)
        self.Frame_target.configure(relief='flat')
        self.Frame_target.configure(background="#d9d9d9") if self.debug else True # uncomment for same colour as window (default) or depend on debug
        
        # canvas target with scrollbars
        self.target_canvas = ScrollableCanvas(self.Frame_target, bg="yellow")
        self.target_canvas.place(relx=0.0, rely=0.0, relheight=.98, relwidth=.98)

        self.V_target = tk.Scrollbar(self.Frame_target, orient = tk.VERTICAL)
        self.V_target.config(command=self.target_canvas.yview)
        self.target_canvas.config(yscrollcommand=self.V_target.set)
        self.V_target.place(relx = 1, rely = 0,     relheight = 0.98, relwidth = 0.02, anchor = tk.NE)        

        self.H_target = tk.Scrollbar(self.Frame_target, orient = tk.HORIZONTAL)
        self.H_target.config(command=self.target_canvas.xview)
        self.target_canvas.config(xscrollcommand=self.H_target.set)
        self.H_target.place(relx = 0, rely = 1, relheight = 0.04, relwidth = 0.98, anchor = tk.SW)

        self.target_canvas.bind("<Left>",  lambda event: self.target_canvas.xview(tk.SCROLL, -1, "unit"))
        self.target_canvas.bind("<Right>", lambda event: self.target_canvas.xview(tk.SCROLL,  1, "unit"))
        self.target_canvas.bind("<Up>",    lambda event: self.target_canvas.yview(tk.SCROLL, -1, "unit"))
        self.target_canvas.bind("<Down>",  lambda event: self.target_canvas.yview(tk.SCROLL,  1, "unit"))


        self.dist_frame = 20 # distance of dotted select frame from border in Pixels
        self.m, self.n = 10, 5
        self.row_height  = 200
        self.processid_displayed = None
        self.list_source_images = []
        self.dict_source_images = {}
        self.list_target_images = []
        self.dict_target_images = {}

        self.timestamp1 = datetime.now() 
        self.root.bind("<Configure>", self.on_configure) # we want to know if size changes
        self.initialized = True

    def on_configure(self, event):
        if not self.initialized:
            return
        try:
            if event.widget is not self.root or not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        x = str(event.widget)
        #print(" x is: " + str(x))
        if x == ".!toplevel" and self.initialized: # . is toplevel window
            try:
                if (self.width != event.width):
                    self.width = event.width
                    #print(f"The width of Toplevel is {self.width}") if self.debug else True
                if (self.height != event.height):
                    self.height = event.height
                    self.Label_hist_ctr.update()
                    l_height = self.Label_hist_ctr.winfo_height()
                    fontsize_use = int(.8 * min(12.0, l_height * .75))
                    print(f"The height of Toplevel is {self.height}, label height is {l_height} set fontsize to {fontsize_use}") if self.debug else True
                    self.text_font.configure(size=fontsize_use)                
                    # configure scrollbars
                    self.Frame_process_hist.update()
                    # the following parameters are the same for all listboxes in processlist window
                    w = self.Frame_process_hist.winfo_width()
                    h = self.Frame_process_hist.winfo_height()
                    f = 4000 / w # for 4k screen appr. 1
                    b = f * w / 50000
                    r = w / h
                    print("frame width / height = {:d}, {:d}".format(w, h)) if self.debug else True
                    self.vi_process_hist.place(relx = self.listbox_process_hist_relwidth, rely = self.listbox_process_hist_rely, relheight = self.listbox_process_hist_relheight, relwidth = min(max(b, 0.005 * f), .02), anchor = tk.NW)
                    self.hi_process_hist.place(relx = 0, rely = self.listbox_process_hist_rely + self.listbox_process_hist_relheight, relheight = min(max(b * r, 0.005* f * r), .02 * r), relwidth = self.listbox_process_hist_relwidth, anchor = tk.NW)
                    self.vi_process_list.place(relx = self.listbox_process_hist_relwidth, rely = 0, relheight = self.listbox_process_list_relheight, relwidth = min(max(b, 0.005 * f), .02), anchor = tk.NW)
                    self.hi_process_list.place(relx = 0, rely = self.listbox_process_list_relheight, relheight = min(max(b * r, 0.005* f * r), .02 * r), relwidth = self.listbox_process_hist_relwidth, anchor = tk.NW)
                    self.vi_process_undo.place(relx = self.listbox_process_hist_relwidth, rely = 0, relheight = self.listbox_process_undo_relheight, relwidth = min(max(b, 0.005 * f), .02), anchor = tk.NW)
                    self.hi_process_undo.place(relx = 0, rely = self.listbox_process_undo_relheight, relheight = min(max(b * r, 0.005* f * r), .02 * r), relwidth = self.listbox_process_hist_relwidth, anchor = tk.NW)
            except tk.TclError:
                return
       

    def update_listbox_process_hist(self, dict_p):
        # fill listbox_process_hist, we use the dict of historized processids directly
        self.listbox_process_hist.delete(0, 'end')
        ii = 0
        self.dict_text_processid = {}
        for tkey in dict_p:
            tvalue = dict_p[tkey]
            tline = "{:03d} {:s}".format(tkey, tvalue.text)
            self.listbox_process_hist.insert(END, tline)
            ii += 1
            self.dict_text_processid[tline] = tkey
        self.Label_hist_ctr.configure(text = self.Label_hist_ctr_text.format(ii))

    def update_listbox_process_list(self, dict_p, list_p):
        # fill listbox_process_list, we have a list of processids which we use as key in callers dict_processid_histobj
        self.list_process_list = list(list_p)
        self.listbox_process_list.delete(0, 'end')
        ii = 0
        for tkey in list_p:
            tvalue = dict_p[tkey]
            tline = "{:03d} {:s}".format(tkey, tvalue.text)
            self.listbox_process_list.insert(END, tline)
            ii += 1
        self.Label_list_ctr.configure(text = self.Label_list_ctr_text.format(ii))

    def update_listbox_process_undo(self, dict_p, list_p):
        # fill listbox_process_undo, we have a list of processids which we use as key in callers dict_processid_histobj
        self.list_process_undo = list(list_p)
        self.listbox_process_undo.delete(0, 'end')
        ii = 0
        for tkey in list_p:
            tvalue = dict_p[tkey]
            tline = "{:03d} {:s}".format(tkey, tvalue.text)
            self.listbox_process_undo.insert(END, tline)
            ii += 1
        self.Label_undo_ctr.configure(text = self.Label_undo_ctr_text.format(ii))

    def _call_pf_display(self, process_id, infotext):
        # notify the caller (Diatisch) so it can jump to the selected history state
        if process_id is None or not self.pf_display:
            return
        self.pf_display(process_id, infotext)

    def _display_process_id(self, process_id, infotext, notify_caller=False):
        # update the local preview; only notify the caller (main window) when requested (double click / apply)
        if process_id is None:
            return
        if process_id != self.processid_displayed:
            self.apply_process_id(process_id, self.processid_displayed)
            self.processid_displayed = process_id
        if notify_caller:
            self._call_pf_display(process_id, infotext)

    def apply_selected_process(self):
        # Apply button: transfer the currently previewed hist state to the main window
        process_id = self.processid_displayed
        if process_id is None:
            process_id = self.dict_text_processid.get(self.procstep_selected)
        if process_id is None:
            messagebox.showwarning("Warning", "Listbox process_hist: nothing selected", parent = self.Frame_process_hist)
            return
        self._call_pf_display(process_id, "apply button")

    def listbox_process_hist_double(self, event = None):
        selected_indices = self.listbox_process_hist.curselection()
        if not selected_indices:
            self.procstep_selected = None
            messagebox.showwarning("Warning", "Listbox process_hist: nothing selected", parent = self.Frame_process_hist)
        else:
            procstep = ",".join([self.listbox_process_hist.get(i) for i in selected_indices]) # because listbox has single selection
            self.listbox_process_hist_selection = selected_indices[0]
            #print("*** double click procstep selected is: " + procstep) if self.debug_p else True
            self.procstep_selected = procstep
            self._display_process_id(self.dict_text_processid.get(procstep), "double click", notify_caller=True)

    def listbox_process_hist_button_press_1(self, event = None):
        # called when left button was pressed
        selected_indices = self.listbox_process_hist.curselection()
        if selected_indices:
            procstep = ",".join([self.listbox_process_hist.get(i) for i in selected_indices]) # because listbox has single selection
            self.listbox_process_hist_selection = selected_indices[0]
            #print("*** left button pressed, procstep selected is: " + procstep) if self.debug_p else True
            self.procstep_selected = procstep
            #self.pf_display(self.dict_text_processid[procstep], "left click")
    
    def listbox_process_hist_arrow_down(self, event = None):
        if self.listbox_process_hist_selection < self.listbox_process_hist.size()-1:
            self.listbox_process_hist.select_clear(self.listbox_process_hist_selection)
            self.listbox_process_hist_selection += 1
            self.listbox_process_hist.select_set(self.listbox_process_hist_selection)
            procstep = self.listbox_process_hist.get(self.listbox_process_hist_selection)
            #print("procstep selected is: " + procstep) if self.debug else True
            self.procstep_selected = procstep
            self._display_process_id(self.dict_text_processid.get(procstep), "selection changed by arrow down")

    def listbox_process_hist_arrow_up(self, event = None):
        if self.listbox_process_hist_selection > 0:
            self.listbox_process_hist.select_clear(self.listbox_process_hist_selection)
            self.listbox_process_hist_selection -= 1
            self.listbox_process_hist.select_set(self.listbox_process_hist_selection)    
            procstep = self.listbox_process_hist.get(self.listbox_process_hist_selection)
            #print("procstep selected is: " + procstep) if self.debug else True
            self.procstep_selected = procstep
            self._display_process_id(self.dict_text_processid.get(procstep), "selection changed by arrow up")
        
    def listbox_process_hist_selection_changed(self, event = None):
        # as double click always generates single click (from selection of entry) we want to react only if there was no double click
        # single click event comes first, double click next. 
        tsnow = datetime.now()
        tdiff = abs(tsnow - self.timestamp1)
        milliseconds = tdiff.days * 86400 * 1000 + tdiff.seconds * 1000 + tdiff.microseconds / 1000
        if  milliseconds < 500: # this is a double click
            print("*** double click, diff is: ", str(milliseconds)) if self.debug_p else True
        else:
            print("*** single click, diff is: ", str(milliseconds)) if self.debug_p else True
        
        self.timestamp1 = tsnow    
            
        selected_indices = event.widget.curselection()
        if selected_indices:
            procstep = ",".join([self.listbox_process_hist.get(i) for i in selected_indices]) # because listbox has single selection
            self.listbox_process_hist_selection = selected_indices[0]
            print("procstep selected is: " + procstep) if self.debug else True
            self.procstep_selected = procstep # process text
            processid = self.dict_text_processid[self.procstep_selected] # get process_id from text
            self._display_process_id(processid, "selection changed")

    def apply_process_id(self, process_id, processid_predecessor):
        print("apply process_id, id to apply is: ", str(process_id), " processid was: ", str(processid_predecessor)) if self.debug_p else True
        
        h = self.dict_processlist[process_id]
        list_obj_source = h.list_source_images
        list_obj_target = h.list_target_images
        source_new = False
        target_new = False
        str_hashsum_source_filenames_predecessor = ""
        str_hashsum_target_filenames_predecessor = ""
        str_hashsum_source_selection_predecessor = ""
        str_hashsum_target_selection_predecessor = ""
        if processid_predecessor:
            str_hashsum_source_filenames_predecessor = self.dict_processlist[processid_predecessor].str_hashsum_source_filenames
            str_hashsum_target_filenames_predecessor = self.dict_processlist[processid_predecessor].str_hashsum_target_filenames
            str_hashsum_source_selection_predecessor = self.dict_processlist[processid_predecessor].str_hashsum_source_selection
            str_hashsum_target_selection_predecessor = self.dict_processlist[processid_predecessor].str_hashsum_target_selection
        if not processid_predecessor or h.str_hashsum_source_filenames != str_hashsum_source_filenames_predecessor:
            source_new = True
        if not processid_predecessor or h.str_hashsum_target_filenames != str_hashsum_target_filenames_predecessor:
            target_new = True
        if source_new:
            # rebuild list of source images (copies so select/unselect never mutate histobj snapshots)
            self.list_source_images = []
            self.dict_source_images = {}
            for i in list_obj_source:
                self.list_source_images.append(copy.copy(i))
            self.dict_source_images = self.display_image_objects(self.list_source_images, self.source_canvas, self.Label_source_ctr, h.idx_akt)
 
        if target_new:
            # rebuild list of target images (copies so select/unselect never mutate histobj snapshots)
            self.list_target_images = []
            self.dict_target_images = {}
            for i in list_obj_target:
                self.list_target_images.append(copy.copy(i))
            self.dict_target_images = self.display_image_objects(self.list_target_images, self.target_canvas, self.Label_target_ctr, h.idx_akt)

        # apply selection if canvas has changed or hashsums for selection are not equal
        if source_new or h.str_hashsum_source_selection != str_hashsum_source_selection_predecessor:
            # list_obj and self.list_source_images have same structure, so we can use an index to access the elements of self.list_source_images
            ii = 0
            for i in list_obj_source:
                # print("* H SOURCE Filename / select_ctr / selected / tag: ", i.filename, ' / ' , i.selected, ' / ', str(i.is_selected()), ' / ', i.tag) if self.debug else True
                if i.is_selected():
                    self.list_source_images[ii].select(self.source_canvas, i.get_ctr())
                else:
                    self.list_source_images[ii].unselect(self.source_canvas)
                ii += 1
        if target_new or h.str_hashsum_target_selection != str_hashsum_target_selection_predecessor:
            # list_obj and self.list_target_images have same structure, so we can use an index to access the elements of self.list_source_images
            ii = 0
            for i in list_obj_target:
                #print("* H TARGET Filename / select_ctr / selected / tag: ", i.filename, ' / ' , i.selected, ' / ', str(i.is_selected()), ' / ', i.tag) if self.debug else True
                if i.is_selected():
                    self.list_target_images[ii].select(self.target_canvas, i.get_ctr())
                else:
                    self.list_target_images[ii].unselect(self.target_canvas)
                ii += 1

    def listbox_process_list_double(self, event = None):
        selected_indices = self.listbox_process_list.curselection()
        if not selected_indices:
            self.procstep_selected = None
            messagebox.showwarning("Warning", "Listbox process_list: nothing selected", parent = self.Frame_process_list)
        else:
            procstep = ",".join([self.listbox_process_list.get(i) for i in selected_indices]) # because listbox has single selection
            print("procstep selected is: " + procstep) if self.debug else True
            self.procstep_selected = procstep
            idx = selected_indices[0]
            process_id = self.list_process_list[idx] if 0 <= idx < len(self.list_process_list) else None
            self._display_process_id(process_id, "double click process_list", notify_caller=True)

    def listbox_process_undo_double(self, event = None):
        selected_indices = self.listbox_process_undo.curselection()
        if not selected_indices:
            self.procstep_selected = None
            messagebox.showwarning("Warning", "Listbox process_undo: nothing selected", parent = self.Frame_process_undo)
        else:
            procstep = ",".join([self.listbox_process_undo.get(i) for i in selected_indices]) # because listbox has single selection
            print("procstep selected is: " + procstep) if self.debug else True
            self.procstep_selected = procstep
            idx = selected_indices[0]
            process_id = self.list_process_undo[idx] if 0 <= idx < len(self.list_process_undo) else None
            self._display_process_id(process_id, "double click process_undo", notify_caller=True)

    def display_image_objects(self, list_obj, canvas, label_ctr, index): # display list of images on canvas, use already converted photos in objects, better performance
        # we have to retrieve images from historized process, index is supplied by caller
        xpos = 0
        ypos = 0
        row  = 0
        col  = 0
        ctr  = 0
        canvas.delete("all")
        for i in list_obj:
            filename = i.get_filename()
            #print("try to show image: " , filename) if self.debug else True
            photo = i.get_image_from_index(index)
            img_id = canvas.create_image(xpos, ypos, anchor='nw', image = photo, tags = 'images')
            display_width, display_height = photo.width(), photo.height()
            # draw rect consisting of 4 dotted lines because create rectagle does not support dotted lines
            north_west = (xpos + self.dist_frame, ypos + self.dist_frame)
            north_east = (xpos + display_width - self.dist_frame, ypos + self.dist_frame)
            south_west = (xpos + self.dist_frame, ypos + display_height - self.dist_frame)
            south_east = (xpos + display_width - self.dist_frame, ypos + display_height - self.dist_frame)
            line_north = canvas.create_line(north_west, north_east, dash=(1, 1), fill = MyProcesslistWindow.line_color, width = MyProcesslistWindow.line_width, tags=i.get_tag())
            line_east  = canvas.create_line(north_east, south_east, dash=(1, 1), fill = MyProcesslistWindow.line_color, width = MyProcesslistWindow.line_width, tags=i.get_tag())
            line_south = canvas.create_line(south_west, south_east, dash=(1, 1), fill = MyProcesslistWindow.line_color, width = MyProcesslistWindow.line_width, tags=i.get_tag())
            line_west  = canvas.create_line(north_west, south_west, dash=(1, 1), fill = MyProcesslistWindow.line_color, width = MyProcesslistWindow.line_width, tags=i.get_tag())
            #print("   Insert into dict key: ", str(img_id), " filename: " , obj.get_filename()) if self.debug else True
            ctr += 1
            xpos += display_width
            col += 1
            if col >= self.n:
                col = 0
                row += 1
                xpos = 0
                ypos += self.row_height
        canvas.update()
        canvas.configure(scrollregion=canvas.bbox("all"))
        labeltext = label_ctr.cget('text')
        labeltext = re.sub(r"\d+$", f"{str(ctr)}", labeltext)
        label_ctr.config(text = labeltext)

    def close_handler(self): #calles when window is closing:
        self.initialized = False
        self.root.destroy()
        if self.pf_close:
            self.pf_close()

    def __del__(self):
        self.a = 1

