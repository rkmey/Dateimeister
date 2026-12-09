#! /usr/bin/env python3
#  -*- coding: utf-8 -*-
"""Camera-Eintraege automatisch aus lb_messages anlegen (Mixin fuer Dateimeister_support).

Der User waehlt in lb_messages eine oder mehrere Zeilen "suffix XYZ ... not in camera ..., type is T, process_type is P"
und startet das Anlegen per Doppelklick, Return oder Kontextmenue. Pro Suffix gilt:
  - Gibt es bei der aktuellen Kamera einen Typ, dessen Name dem process_type entspricht -> Suffix + process_image dort anlegen.
  - Sonst Typ mit dem Namen des process_type anlegen, subdir = process_type.
  - Hat ein vorhandener Typ noch kein subdir, wird es auf den process_type gesetzt (sonst fragt der Camera-Dialog danach).

Undo / Redo: Eigene Historie (Undo_Redo_Registry) mit XML-Snapshots, getrennt von der Thumbnail-Historie des
Hauptfensters. Grund: generate() setzt self.UR zurueck, und nach einer Aenderung der Camera-Eintraege muss neu
generiert werden. Die Registry-Historie ueberlebt Generate. Bedienung: Ctrl-Z / Ctrl-Y mit Fokus in lb_messages
oder Kontextmenue (rechte Maustaste) von lb_messages.
"""
import os
import re
import shutil
import filecmp
import time
from time import strftime
from collections import Counter

from tkinter import messagebox, Menu
from tkinter.constants import END, EXTENDED

import dateimeister_config_xml as DX
import Undo_Redo as UR
from tools import Globals
from i18n import _   # translation function, see i18n.py


# CameraAutoCreateMixin adds camera auto-create functionality to
# Dateimeister_support.
#
# The mixin does not create a separate object. All mixin methods run
# on the same instance as Dateimeister_support.
#
# Think of the mixin as a provider of additional methods.
# Therefore:
#   self in the mixin == self in Dateimeister_support
#
# Both can access and modify the same attributes.
class CameraAutoCreateMixin:

    # ------------------------------------------------------------------ setup
    def camauto_init(self):
        """Einmal aufrufen, nachdem self.lb_messages erzeugt wurde."""
        self.UR_reg = UR.Undo_Redo_Registry(self.debug_p)
        self.reg_snapshots = {}      # {processid: Pfad der XML-Kopie}
        self.reg_text = {}           # {processid: Beschreibung, fuer Meldungen}
        self.lb_messages_suffix = {} # {Listbox-Index: (suffix, typname, process_type)} nur fuer echte Image-Zeilen

        self.lb_messages.configure(selectmode=EXTENDED, exportselection=False)
        self.lb_messages.bind('<Double-1>', self.camauto_add_selected)
        self.lb_messages.bind('<Return>', self.camauto_add_selected)
        self.lb_messages.bind('<Control-z>', self.camauto_undo)
        self.lb_messages.bind('<Control-y>', self.camauto_redo)
        self.lb_messages.bind('<Button-3>', self.camauto_context_menu)

        self.camauto_menu = Menu(self.lb_messages, tearoff=0)
        self.camauto_menu.add_command(label=_("Add to camera"), command=self.camauto_add_selected)
        self.camauto_menu.add_command(label=_("Undo auto-create"), command=self.camauto_undo)
        self.camauto_menu.add_command(label=_("Redo auto-create"), command=self.camauto_redo)

    def camauto_register_message(self, suffix, typname, process_type):
        """generate() ruft das direkt nach lb_messages.insert() fuer jede Image-Zeile auf."""
        self.lb_messages_suffix[self.lb_messages.size() - 1] = (suffix, typname, process_type)

    def camauto_context_menu(self, event):
        # Zeile unter dem Mauszeiger mitselektieren, wenn sie noch nicht selektiert ist
        idx = self.lb_messages.nearest(event.y)
        if idx >= 0 and idx not in self.lb_messages.curselection():
            self.lb_messages.selection_clear(0, END)
            self.lb_messages.selection_set(idx)
        can_undo, can_redo = self.UR_reg.endis_buttons()
        self.camauto_menu.entryconfig(0, state="normal" if self.lb_messages.curselection() else "disabled")
        self.camauto_menu.entryconfig(1, state="normal" if can_undo else "disabled")
        self.camauto_menu.entryconfig(2, state="normal" if can_redo else "disabled")
        self.camauto_menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------------ planning
    def camauto_camera_key(self):
        """Kameraname so, wie er in dict_cameras / xml steht (Gross/Klein tolerant)."""
        name = self.o_camera.get().strip()
        for key in self.dict_cameras:
            if key.upper() == name.upper():
                return key
        return name

    def camauto_plan(self, camera_key, entries):
        """Reine Planung, aendert nichts. entries: [(suffix, typname, process_type)].
        Rueckgabe: (plan, skipped); plan = [dict(ctype, new_type, set_subdir, suffix, process, subdir)]."""
        cam = self.dict_cameras.get(camera_key, {})
        types_upper = {t.upper(): t for t in cam}
        existing = self.get_camera_suffixes(camera=camera_key)
        try:
            raw = DX.get_cameras_types_suffixes(Globals.config_files_xml)
            for sufs in raw.get(camera_key.upper(), {}).values():
                existing.update(s.strip().upper() for s in sufs if s.strip())
        except Exception:
            pass    # XML nicht lesbar: dict_cameras bleibt die Basis
        subdirs = {k.upper(): v for k, v in self.dict_subdirs.items()}
        existing_subdirs = {}   # {lower case: {spelling: how often}} - current camera only
        for v in self.dict_subdirs.values():
            v = (v or "").strip()
            if v:
                existing_subdirs.setdefault(v.lower(), Counter())[v] += 1
        def subdir_for(pt):
            # subdirs are stored as entered, so the xml holds 'raw', 'Raw', 'RAW' ... If the folder already exists
            # (case insensitive) at this camera, its spelling is used - never a second spelling. Otherwise lower case.
            spellings = existing_subdirs.get(pt.lower())
            return spellings.most_common(1)[0][0] if spellings else pt.lower()
        plan, skipped = [], []
        seen = set()
        created_types = set()
        
        
        for suffix, _typname, process in entries:
            suffix = suffix.strip().upper()
            pt = process.strip().upper()
            if not suffix or suffix in existing:
                skipped.append(suffix)
                continue
            if suffix in seen:
                continue        # Duplikat in der Auswahl: nur einmal planen
            seen.add(suffix)        
            new_type = pt not in types_upper and pt not in created_types
            ctype = types_upper.get(pt, pt)
            set_subdir = new_type or (pt in types_upper and not subdirs.get(pt))
            if new_type:
                created_types.add(pt)
            plan.append(dict(ctype=ctype, new_type=new_type, set_subdir=set_subdir, suffix=suffix, process=pt,
                             subdir=subdir_for(pt)))
        return plan, skipped

    # ------------------------------------------------------------------ action
    def camauto_add_selected(self, event=None):
        sel = self.lb_messages.curselection()
        if not sel:
            return "break"
        entries = [self.lb_messages_suffix[i] for i in sel if i in self.lb_messages_suffix]
        if not entries:
            messagebox.showinfo(_("Add to camera"),
                                _("The selected lines are not recognized image files, nothing can be added."),
                                parent=self.root)
            return "break"
        camera_key = self.camauto_camera_key()
        if not camera_key or camera_key not in self.dict_cameras:
            messagebox.showerror(_("Add to camera"), _("No camera selected."), parent=self.root)
            return "break"
        plan, skipped = self.camauto_plan(camera_key, entries)
        if not plan:
            messagebox.showinfo(_("Add to camera"), _("Nothing to add, the suffixes already exist for camera {camera}.").format(camera=camera_key),
                                parent=self.root)
            return "break"

        xml = Globals.config_files_xml
        types_before = set(self.dict_cameras.get(camera_key, {}))
        self._reg_snapshot_before()
        ts = strftime("%Y%m%d-%H:%M:%S", time.localtime())
        errors = []
        for p in plan:
            DX.new_camera_type_suffix(xml, camera_key, p["ctype"], p["suffix"], ts)
            if DX.new_process_image_camera(xml, camera_key, p["ctype"], p["suffix"], p["process"]) == 2:
                errors.append(_("process_type for {suffix}").format(suffix=p["suffix"]))
            if p["set_subdir"]:
                if DX.new_subdir_camera(xml, camera_key, p["ctype"], p["subdir"]) == 2:
                    errors.append(_("subdir for {type}").format(type=p["ctype"]))

        text = "auto-create camera " + camera_key + ": " + ", ".join(p["suffix"] for p in plan)
        self._reg_historize(text)

        self._reg_refresh(camera_key, types_before)

        # Information an den User (dem Hinweis auf den Camera-Dialog)
        lines = []
        for p in plan:
            if p["new_type"]:
                lines.append(_("new type {type} (subdir {subdir})").format(type=p["ctype"], subdir=p["subdir"]))
        for p in plan:
            lines.append(_("suffix {suffix} -> type {type}, process_type {process_type}").format(suffix=p["suffix"], type=p["ctype"], process_type=p["process"]))
        for p in plan:
            if p["set_subdir"] and not p["new_type"]:
                lines.append(_("subdir of type {type} was empty, set to {subdir}").format(type=p["ctype"], subdir=p["subdir"]))
        # Typzeilen nur einmal
        lines = list(dict.fromkeys(lines))
        if skipped:
            lines.append(_("skipped (already defined): {suffixes}").format(suffixes=", ".join(skipped)))
        if errors:
            lines.append(_("PROBLEMS: {problems}").format(problems="; ".join(errors)))
        messagebox.showinfo(_("Camera entries created"),
                            _("Camera {camera}:\n\n{lines}\n\n"
                              "You can review / change this in {menu}\n"
                              "Undo: Ctrl-Z in the message list or right mouse button.").format(
                                camera=camera_key, lines="\n".join(lines),
                                menu=_("Tools") + " > " + _("Edit Cameras...")),   # same words as in the menu
                            parent=self.root)
        return "break"

    # ------------------------------------------------------------------ undo / redo
    def camauto_undo(self, event=None):
        while True:
            rc, p_now, p_undone = self.UR_reg.process_undo()
            if not rc:
                messagebox.showinfo(_("UNDO"), _("no auto-created camera entries which can be undone"),
                                    parent=self.root)
                return "break"
            if self.reg_text.get(p_undone, "").startswith("state before"):
                continue        # Marker: kein eigener Undo-Schritt
            self._reg_apply(p_now, "undone: " + self.reg_text.get(p_undone, ""))
            return "break"

    def camauto_redo(self, event=None):
        rc, p_now, _p_pred = self.UR_reg.process_redo()
        if not rc:
            messagebox.showinfo(_("REDO"), _("no auto-created camera entries which can be redone"), parent=self.root)
            return "break"
        self._reg_apply(p_now, "redone: " + self.reg_text.get(p_now, ""))
        return "break"

    # ------------------------------------------------------------------ history helpers
    def _reg_snapshot_path(self, pid):
        # eigener Infix "_reg", damit die Snapshots des Camera-Dialogs (_10, _20 ...) nie ueberschrieben werden
        return re.sub(r'\.([^\.]+)$', rf'_reg{pid}.\1', Globals.config_files_xml)

    def _reg_historize(self, text):
        self.UR_reg.historize_process(text)
        pid = self.UR_reg.get_processid_akt()
        path = self._reg_snapshot_path(pid)
        shutil.copy(Globals.config_files_xml, path)
        self.reg_snapshots[pid] = path
        self.reg_text[pid] = text

    def _reg_snapshot_before(self):
        """Zustand VOR der Aenderung sichern. Nur noetig, wenn es noch keinen Snapshot gibt oder die xml
        inzwischen anders ist (z.B. Aenderung im Camera-Dialog) - sonst wuerde Undo diese Aenderung verwerfen."""
        last = self.reg_snapshots.get(self.UR_reg.get_processid_akt())
        if last is None or not os.path.isfile(last) or not filecmp.cmp(Globals.config_files_xml, last, shallow=False):
            self._reg_historize("state before auto-create")

    def _reg_apply(self, pid, info):
        path = self.reg_snapshots.get(pid)
        if not path or not os.path.isfile(path):
            messagebox.showerror(_("UNDO / REDO"), _("snapshot for process {pid} not found").format(pid=pid), parent=self.root)
            return
        camera_key = self.camauto_camera_key()
        types_before = set(self.dict_cameras.get(camera_key, {}))
        shutil.copy(path, Globals.config_files_xml)
        self._reg_refresh(camera_key, types_before)
        print("registry " + info) if self.debug else True

    def _reg_refresh(self, camera_key, types_before):
        """Nach jeder Aenderung der Registry: Dicts neu lesen, offenen Camera-Dialog aktualisieren, neu generieren."""
        self.dict_cameras, self.dict_subdirs, self.dict_process_image = self.get_camera_xml(camera=camera_key)
        if set(self.dict_cameras.get(camera_key, {})) != types_before:
            # Typ dazugekommen / weggefallen: generate() liest die Typen aus lb_gen, also dort neu aufbauen
            self._fill_lb_gen_for_camera(camera_key)
        w = getattr(self, "win_camera", None)
        try:
            if w is not None and w.root.winfo_exists():
                w.treeview_from_xml(w.xmlfile)
        except Exception:
            pass
        Globals.generated = False   # frischer Scan, sonst greift die "schon generiert"-Abkuerzung
        self.generate()
