"""The Tkinter window: search, browse, preview, and copy anything back."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import messagebox, ttk

from .images import human_size
from .storage import IMAGE, TEXT, Entry
from .strings import relative_time, translator

FONT = ("Segoe UI", 10)
MONO = ("Consolas", 10)


class MainWindow(tk.Tk):
    """Owns no threads: everything that arrives from outside comes through app.post()."""

    def __init__(self, store, settings, on_copy, on_quit=None, on_toggle_pause=None):
        super().__init__()
        self.store = store
        self.settings = settings
        self.on_copy = on_copy
        self.on_quit = on_quit
        self.on_toggle_pause = on_toggle_pause
        self.t = translator(settings.language)
        self.rtl = settings.language == "ar"

        self._entries: list[Entry] = []
        self._photos: dict[str, object] = {}
        self._preview_photo = None
        self._search_job = None
        self._flash_job = None
        self.paused = False

        self.title(self.t("app_title"))
        self.geometry("1020x640")
        self.minsize(780, 460)
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self._build()
        self._bind_keys()
        self.refresh()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        style = ttk.Style(self)
        for theme in ("vista", "clam"):
            try:
                style.theme_use(theme)
                break
            except tk.TclError:
                continue
        style.configure("Treeview", font=FONT, rowheight=27)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        anchor = "e" if self.rtl else "w"

        top = ttk.Frame(self, padding=(10, 10, 10, 6))
        top.pack(fill="x")
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(top, textvariable=self.search_var, font=FONT,
                                      justify="right" if self.rtl else "left")
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", self._on_search_typed)

        self.filter_var = tk.StringVar(value=self.t("filter_all"))
        self.filter_box = ttk.Combobox(
            top, textvariable=self.filter_var, state="readonly", width=12, font=FONT,
            values=[self.t("filter_all"), self.t("filter_text"),
                    self.t("filter_image"), self.t("filter_pinned")],
        )
        self.filter_box.pack(side="left", padx=(8, 0))
        self.filter_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        panes = ttk.PanedWindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        list_frame = ttk.Frame(panes)
        columns = ("kind", "preview", "source", "when")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        for key, width, stretch, col_anchor in (
            ("kind", 60, False, "center"),
            ("preview", 420, True, anchor),
            ("source", 150, False, anchor),
            ("when", 110, False, "center"),
        ):
            self.tree.heading(key, text=self.t(f"col_{key}"))
            self.tree.column(key, width=width, stretch=stretch, anchor=col_anchor)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.tag_configure("pinned", foreground="#b06000")
        panes.add(list_frame, weight=3)

        preview_frame = ttk.LabelFrame(panes, text=self.t("preview_title"), padding=8)
        self.preview_info = ttk.Label(preview_frame, text=self.t("preview_empty"),
                                      font=FONT, anchor=anchor)
        self.preview_info.pack(fill="x", pady=(0, 6))
        self.preview_text = tk.Text(preview_frame, wrap="word", font=MONO, height=10,
                                    relief="flat", background="#fbfbfb", state="disabled")
        self.preview_text.pack(fill="both", expand=True)
        self.preview_image = ttk.Label(preview_frame, anchor="center")
        panes.add(preview_frame, weight=2)

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        self.copy_btn = ttk.Button(bottom, text=self.t("btn_copy"), command=self.copy_selected)
        self.pin_btn = ttk.Button(bottom, text=self.t("btn_pin"), command=self.toggle_pin)
        self.delete_btn = ttk.Button(bottom, text=self.t("btn_delete"), command=self.delete_selected)
        self.clear_btn = ttk.Button(bottom, text=self.t("btn_clear"), command=self.clear_history)
        self.pause_btn = ttk.Button(bottom, text=self.t("tray_pause"), command=self._toggle_pause)
        for button in (self.copy_btn, self.pin_btn, self.delete_btn, self.clear_btn, self.pause_btn):
            button.pack(side="left", padx=(0, 6))
        ttk.Button(bottom, text=self.t("btn_hide"), command=self.hide).pack(side="left")
        self.status = ttk.Label(bottom, text="", font=("Segoe UI", 9), anchor="e")
        self.status.pack(side="right", fill="x", expand=True)

    def _bind_keys(self) -> None:
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._render_preview())
        self.tree.bind("<Double-1>", lambda _e: self.copy_selected(hide_after=True))
        self.tree.bind("<Return>", lambda _e: self.copy_selected(hide_after=True))
        self.tree.bind("<Delete>", lambda _e: self.delete_selected())
        self.bind("<Escape>", lambda _e: self.hide())
        self.bind("<Control-f>", lambda _e: self.search_entry.focus_set())
        self.bind("<Control-p>", lambda _e: self.toggle_pin())
        self.search_entry.bind("<Down>", lambda _e: self._focus_list())
        self.search_entry.bind("<Return>", lambda _e: self.copy_selected(hide_after=True))

    # ----------------------------------------------------------------- filters
    def _filter_args(self) -> tuple[str | None, bool]:
        choice = self.filter_var.get()
        if choice == self.t("filter_text"):
            return TEXT, False
        if choice == self.t("filter_image"):
            return IMAGE, False
        if choice == self.t("filter_pinned"):
            return None, True
        return None, False

    def _on_search_typed(self, *_args) -> None:
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(180, self.refresh)   # debounce while typing

    # ----------------------------------------------------------------- refresh
    def refresh(self) -> None:
        self._search_job = None
        kind, pinned_only = self._filter_args()
        previous = self.current_entry_id()
        self._entries = self.store.search(
            query=self.search_var.get(), kind=kind, pinned_only=pinned_only, limit=500
        )
        self.tree.delete(*self.tree.get_children())
        now = time.time()
        for entry in self._entries:
            label = self.t("kind_image") if entry.is_image else self.t("kind_text")
            preview = entry.preview
            if entry.is_image:
                preview = f"{entry.width}x{entry.height}"
            if entry.pinned:
                label = f"* {label}"
            self.tree.insert(
                "", "end", iid=str(entry.id),
                values=(label, preview, entry.source or "", relative_time(entry.used_at, now, self.t)),
                tags=("pinned",) if entry.pinned else (),
            )
        ids = self.tree.get_children()
        if previous is not None and str(previous) in ids:
            self.tree.selection_set(str(previous))
        elif ids:
            self.tree.selection_set(ids[0])
        else:
            self._render_preview()
        self._update_status()

    def _update_status(self) -> None:
        stats = self.store.stats()
        text = self.t(
            "status", total=stats["total"], texts=stats["texts"], images=stats["images"],
            size=human_size(stats["db_bytes"] + stats["image_bytes"]),
        )
        state = self.t("paused") if self.paused else self.t("running")
        if self.settings.hotkey:
            state += " · " + self.t("hotkey_hint", key=self.settings.hotkey)
        self.status.configure(text=f"{text}   |   {state}")

    def _flash(self, message: str) -> None:
        self.status.configure(text=message)
        if self._flash_job:
            self.after_cancel(self._flash_job)
        self._flash_job = self.after(1600, self._update_status)

    # ----------------------------------------------------------------- preview
    def current_entry_id(self) -> int | None:
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def current_entry(self) -> Entry | None:
        entry_id = self.current_entry_id()
        return self.store.get(entry_id) if entry_id is not None else None

    def _focus_list(self) -> None:
        children = self.tree.get_children()
        if children:
            self.tree.focus_set()
            if not self.tree.selection():
                self.tree.selection_set(children[0])

    def _render_preview(self) -> None:
        entry = self.current_entry()
        self.preview_image.pack_forget()
        if entry is None:
            self.preview_info.configure(text=self.t("preview_empty"))
            self._set_preview_text("")
            self.preview_text.pack(fill="both", expand=True)
            self.pin_btn.configure(text=self.t("btn_pin"))
            return

        self.pin_btn.configure(text=self.t("btn_unpin") if entry.pinned else self.t("btn_pin"))
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry.created_at))
        details = [when, self.t("copies", n=entry.copies)]
        if entry.source:
            details.append(entry.source)

        if entry.is_image:
            self.preview_info.configure(text=" · ".join(
                [self.t("image_info", w=entry.width, h=entry.height,
                        size=human_size(entry.size_bytes))] + details))
            self.preview_text.pack_forget()
            photo = self._load_photo(entry)
            self.preview_image.configure(image=photo, text="" if photo else "?")
            self.preview_image.image = photo
            self.preview_image.pack(fill="both", expand=True)
        else:
            self.preview_info.configure(text=" · ".join(
                [human_size(entry.size_bytes)] + details))
            self._set_preview_text(entry.body)
            self.preview_text.pack(fill="both", expand=True)

    def _set_preview_text(self, text: str) -> None:
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        if text:
            self.preview_text.insert("1.0", text)
        self.preview_text.configure(state="disabled")

    def _load_photo(self, entry: Entry):
        """Thumbnail first; fall back to the full image, then to nothing."""
        cached = self._photos.get(entry.content_hash)
        if cached is not None:
            return cached
        for path in (self.store.thumb_path(entry), self.store.image_path(entry)):
            if path is None or not path.exists():
                continue
            photo = None
            try:
                from PIL import Image, ImageTk
                with Image.open(path) as image:
                    image.load()
                    copy = image.copy()
                copy.thumbnail((self.settings.thumbnail_size, self.settings.thumbnail_size))
                photo = ImageTk.PhotoImage(copy)
            except Exception:
                try:
                    photo = tk.PhotoImage(file=str(path))   # Tk 8.6 reads PNG natively
                except Exception:
                    photo = None
            if photo is not None:
                self._photos[entry.content_hash] = photo
                return photo
        return None

    # ----------------------------------------------------------------- actions
    def copy_selected(self, hide_after: bool = False) -> None:
        entry = self.current_entry()
        if entry is None:
            return
        if self.on_copy(entry):
            self.store.touch(entry.id)
            self._flash(self.t("copied"))
            if hide_after:
                self.hide()

    def toggle_pin(self) -> None:
        entry = self.current_entry()
        if entry is None:
            return
        self.store.set_pinned(entry.id, not entry.pinned)
        self.refresh()

    def delete_selected(self) -> None:
        entry = self.current_entry()
        if entry is None:
            return
        children = list(self.tree.get_children())
        index = children.index(str(entry.id)) if str(entry.id) in children else 0
        self.store.delete(entry.id)
        self._photos.pop(entry.content_hash, None)
        self.refresh()
        remaining = self.tree.get_children()
        if remaining:
            self.tree.selection_set(remaining[min(index, len(remaining) - 1)])
        self._flash(self.t("deleted"))

    def clear_history(self) -> None:
        if not messagebox.askyesno(self.t("confirm_clear_title"), self.t("confirm_clear"),
                                   parent=self):
            return
        removed = self.store.clear(keep_pinned=True)
        self._photos.clear()
        self.refresh()
        self._flash(self.t("cleared", n=removed))

    # --------------------------------------------------------------- lifecycle
    def show(self) -> None:
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))
        self.refresh()
        try:
            self.focus_force()
        except tk.TclError:
            pass
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def hide(self) -> None:
        self.withdraw()

    def is_visible(self) -> bool:
        return self.state() != "withdrawn"

    def toggle_visibility(self) -> None:
        self.hide() if self.is_visible() else self.show()

    def notify_new_entry(self) -> None:
        """A capture happened; only redraw when the user can actually see the list."""
        if self.is_visible():
            self.refresh()

    def _toggle_pause(self) -> None:
        if self.on_toggle_pause:
            self.set_paused(self.on_toggle_pause())

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.pause_btn.configure(text=self.t("tray_resume") if paused else self.t("tray_pause"))
        self._update_status()
