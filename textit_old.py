"""
TextIT! - turn video/audio files into .srt subtitle files, fully offline.

Double-click the app (or run without --cli) for the window version.
Drop videos/folders onto the window, or onto TextIT.exe, to add them.
Command line:  python textit.py --cli <files or folders> [options]
"""
import argparse
import os
import queue
import sys
import threading
import time
from pathlib import Path

APP_NAME = "TextIT"
# Two speeds: (label, English model, any-language model, download size, beam size, note)
SPEEDS = [
    ("Quick", "base.en", "base", "145 MB", 1, "Fastest. Good for clear audio."),
    ("Accurate", "small.en", "small", "480 MB", 5, "Most accurate, but takes noticeably longer."),
]
MODELS = [m for x in SPEEDS for m in (x[1], x[2])]
DEFAULT_MODEL = "small.en"
BEAM = {m: x[4] for x in SPEEDS for m in (x[1], x[2])}
MEDIA_EXTS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".3gp",
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
}

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- helpers
def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(name: str) -> Path:
    """Files bundled inside the .exe (PyInstaller puts them in sys._MEIPASS)."""
    return Path(getattr(sys, "_MEIPASS", app_dir())) / name


def user_models_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
    return Path(base) / "TextIT" / "models"


def find_model(name: str):
    for d in (app_dir() / "models" / name, user_models_dir() / name):
        if (d / "model.bin").exists():
            return d
    return None


def default_model() -> str:
    return DEFAULT_MODEL


def collect_files(paths, recursive=True):
    """Expand files and folders into a de-duplicated list of media files."""
    out, seen = [], set()
    for p in paths:
        p = Path(p)
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            cands = sorted(f for f in it if f.is_file() and f.suffix.lower() in MEDIA_EXTS)
        elif p.is_file():
            cands = [p]  # explicitly chosen: try it whatever the extension
        else:
            cands = []
        for f in cands:
            key = str(f.resolve()).lower()
            if key not in seen:
                seen.add(key)
                out.append(f)
    return out


def srt_path(src: Path, out_dir=None) -> Path:
    return (Path(out_dir) / (src.stem + ".srt")) if out_dir else src.with_suffix(".srt")


def txt_path(src: Path, out_dir=None) -> Path:
    return srt_path(src, out_dir).with_suffix(".transcript.txt")


def fmt_clock(seconds: float) -> str:
    s = int(max(seconds, 0))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_transcript(title, segs, gap=2.0, max_chars=700):
    """Join subtitle lines into readable paragraphs; a pause or a long run starts a new one."""
    paras, cur, start, last_end = [], [], 0.0, 0.0
    for st, en, text in segs:
        if cur and (st - last_end > gap or sum(len(t) for t in cur) > max_chars):
            paras.append((start, " ".join(cur)))
            cur = []
        if not cur:
            start = st
        cur.append(text)
        last_end = en
    if cur:
        paras.append((start, " ".join(cur)))
    body = "\n\n".join(f"[{fmt_clock(t)}] {p}" for t, p in paras)
    return f"{title}\n\n{body}\n"


def fmt_ts(seconds: float) -> str:
    ms = int(round(max(seconds, 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_dur(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m}m {s}s" if h else f"{m}m {s}s"


def fmt_left(seconds: float) -> str:
    if seconds < 60:
        return "less than a minute"
    m = int(round(seconds / 60))
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60} min"


def shorten(text: str, n: int, keep="middle") -> str:
    if len(text) <= n:
        return text
    if keep == "end":
        return "..." + text[-(n - 3):]
    half = (n - 3) // 2
    return text[:half] + "..." + text[-(n - 3 - half):]


# ---------------------------------------------------------------- engine
class Transcriber:
    def __init__(self, model_name, emit, stop):
        self.model_name = model_name
        self.emit, self.stop = emit, stop
        self.model = None

    def load(self):
        from faster_whisper import WhisperModel, download_model

        path = find_model(self.model_name)
        if path is None:
            target = user_models_dir() / self.model_name
            self.emit("status", f"Downloading the '{self.model_name}' model. This happens once.")
            self.emit("log", f"Downloading model '{self.model_name}' to {target}")
            path = download_model(self.model_name, output_dir=str(target))
        self.emit("status", "Getting ready...")
        self.model = WhisperModel(str(path), device="cpu", compute_type="int8",
                                  cpu_threads=os.cpu_count() or 4)

    def transcribe_file(self, src: Path, srt_dst, txt_dst):
        english = self.model_name.endswith(".en")
        segments, info = self.model.transcribe(str(src), language="en" if english else None,
                                               vad_filter=True, beam_size=BEAM.get(self.model_name, 5))
        if not english:
            self.emit("log", f"  Detected language: {info.language} ({info.language_probability:.0%})")
        duration = info.duration or 0
        segs = []
        for seg in segments:
            if self.stop.is_set():
                raise Cancelled()
            text = seg.text.strip()
            if text:
                segs.append((seg.start, seg.end, text))
            if duration:
                self.emit("progress", min(seg.end / duration, 1.0))

        if srt_dst:
            _write(srt_dst, "".join(f"{n}\n{fmt_ts(a)} --> {fmt_ts(b)}\n{t}\n\n"
                                    for n, (a, b, t) in enumerate(segs, 1)))
        if txt_dst:
            _write(txt_dst, build_transcript(src.name, segs))
        return len(segs)


def _write(dst: Path, text: str):
    """Write via a temporary file so a cancelled or failed run never leaves half a file."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink()


def run_jobs(files, model_name, out_dir, overwrite, transcript, emit, stop):
    """Events: log, status, file (i,total,name), progress p, result (i,state,detail), done summary."""
    ok = skipped = failed = 0
    try:
        tr = Transcriber(model_name, emit, stop)
        tr.load()
    except Exception as e:
        emit("log", f"Could not load the model: {e}")
        emit("done", "Could not load the speech model. See the details below.")
        return 0, 0, len(files)

    total = len(files)
    for i, src in enumerate(files, 1):
        if stop.is_set():
            break
        srt = srt_path(src, out_dir)
        txt = txt_path(src, out_dir) if transcript else None
        srt_dst = srt if (overwrite or not srt.exists()) else None
        txt_dst = txt if (txt and (overwrite or not txt.exists())) else None
        if not srt_dst and not txt_dst:
            emit("log", f"[{i}/{total}] Skipped, already done: {src.name}")
            emit("result", (i, "skipped", str(srt)))
            skipped += 1
            continue
        emit("file", (i, total, src.name))
        t0 = time.time()
        try:
            n = tr.transcribe_file(src, srt_dst, txt_dst)
            emit("progress", 1.0)
            saved = ", ".join(str(d) for d in (srt_dst, txt_dst) if d)
            emit("log", f"[{i}/{total}] Saved {saved}  ({n} lines, {fmt_dur(time.time() - t0)})")
            emit("result", (i, "done", str(srt_dst or txt_dst)))
            ok += 1
        except Cancelled:
            emit("log", f"[{i}/{total}] Stopped: {src.name}")
            emit("result", (i, "stopped", ""))
            break
        except Exception as e:
            emit("log", f"[{i}/{total}] Failed: {src.name}: {e}")
            emit("result", (i, "failed", str(e)))
            failed += 1

    parts = [f"{ok} created"]
    if skipped:
        parts.append(f"{skipped} skipped")
    if failed:
        parts.append(f"{failed} failed")
    summary = ("Stopped. " if stop.is_set() else "Finished. ") + ", ".join(parts) + "."
    emit("done", summary)
    return ok, skipped, failed


# ---------------------------------------------------------------- CLI
def run_cli(args):
    files = collect_files(args.paths, recursive=not args.no_recursive)
    if not files:
        print("No video or audio files found.")
        return 1
    stop = threading.Event()

    def emit(kind, data=None):
        if kind in ("log", "status", "done"):
            print("\r" + str(data) + " " * 10)
        elif kind == "file":
            print(f"[{data[0]}/{data[1]}] Transcribing {data[2]} ...")
        elif kind == "progress":
            print(f"\r  {data:6.1%}", end="", flush=True)

    print(f"Found {len(files)} file(s).")
    try:
        x = next(x for x in SPEEDS if x[0].lower() == args.speed)
        model = x[2] if args.other_language else x[1]
        _, _, failed = run_jobs(files, model, args.output_dir, args.overwrite,
                                not args.no_transcript, emit, stop)
    except KeyboardInterrupt:
        stop.set()
        print("\nCancelled.")
        return 1
    return 1 if failed else 0


# ---------------------------------------------------------------- GUI
COLORS = {
    "bg": "#000000",        # window
    "panel": "#121214",     # cards
    "raised": "#1C1C20",    # rows, inputs
    "line": "#2B2B31",      # borders
    "select": "#3A3A42",    # selected option
    "text": "#F5F5F7",
    "muted": "#8E8E99",
    "accent": "#8B5CF6",    # purple, used sparingly
    "accent_hover": "#A78BFA",
    "on_accent": "#FFFFFF",
    "ok": "#5CD192",
    "bad": "#FF6B6B",
}


def run_gui(initial_paths):
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox
    import customtkinter as ctk

    C = COLORS
    ctk.set_appearance_mode("dark")

    class App(ctk.CTk):
        def __init__(self, paths):
            super().__init__(fg_color=C["bg"])
            self.title("")  # the name is shown inside the window, next to the logo
            self.geometry("980x780")
            self.minsize(840, 740)
            self.after(250, self._set_icon)  # CustomTkinter sets its own icon first

            # drag and drop (optional: the app works without it)
            self.dnd_ok = False
            try:
                from tkinterdnd2 import TkinterDnD, DND_FILES
                TkinterDnD.require(self)
                self._dnd_type = DND_FILES
                self.dnd_ok = True
            except Exception:
                pass

            fams = set(tkfont.families(self))
            pick = lambda *names: next((n for n in names if n in fams), None)
            body = pick("Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans") or "TkDefaultFont"
            disp = pick("Segoe UI Variable Display", "Segoe UI", "Inter", "DejaVu Sans") or body
            mono = pick("Cascadia Mono", "Consolas", "DejaVu Sans Mono") or "TkFixedFont"
            F = lambda size, weight="normal", fam=None: ctk.CTkFont(family=fam or body, size=size, weight=weight)
            self.F = F
            self.f_title = F(28, "bold", disp)
            self.f_drop = F(19, "bold", disp)
            self.f_h = F(15, "bold", disp)
            self.f_body = F(13)
            self.f_name = F(13, "bold")
            self.f_small = F(12)
            self.f_btn = F(13, "bold")
            self.f_mono = ctk.CTkFont(family=mono, size=11)

            self.files, self.rows = [], []
            self.events = queue.Queue()
            self.stop_event = threading.Event()
            self.running = False
            self.out_dir = None
            self.last_output = None
            self.file_started = 0.0
            self.details_open = False
            self.had_failure = False

            wrap = ctk.CTkFrame(self, fg_color="transparent")
            wrap.pack(fill="both", expand=True, padx=30, pady=(24, 22))
            self._build_header(wrap)
            self._build_dropzone(wrap)
            self._build_footer(wrap)     # packed at the bottom first,
            self._build_body(wrap)       # so queue + settings get the space in between

            if self.dnd_ok:
                self._register_drop(self)
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            self.add_paths(paths)
            self.after(80, self._poll)

        # ------------------------------------------------ building blocks
        def _set_icon(self):
            try:
                self.iconbitmap(str(resource_path("textit.ico")))
            except Exception:
                pass

        def _logo(self, size):
            try:
                from PIL import Image
                img = Image.open(resource_path("textit.ico"))
                return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
            except Exception:
                return None

        def _button(self, parent, text, cmd, width=130, height=38):
            return ctk.CTkButton(parent, text=text, command=cmd, width=width, height=height,
                                 corner_radius=10, fg_color=C["raised"], hover_color=C["line"],
                                 border_width=1, border_color=C["line"], text_color=C["text"],
                                 text_color_disabled=C["muted"], font=self.f_btn)

        def _link(self, parent, text, cmd):
            lbl = ctk.CTkLabel(parent, text=text, font=self.f_small, text_color=C["muted"], height=24)
            lbl.enabled = True
            lbl.bind("<Button-1>", lambda e: cmd() if lbl.enabled else None)
            lbl.bind("<Enter>", lambda e: lbl.configure(text_color=C["text"]) if lbl.enabled else None)
            lbl.bind("<Leave>", lambda e: lbl.configure(text_color=C["muted"] if lbl.enabled else C["line"]))
            try:
                lbl.configure(cursor="hand2")
            except Exception:
                pass
            return lbl

        def _enable_link(self, lbl, on):
            lbl.enabled = on
            lbl.configure(text_color=C["muted"] if on else C["line"])

        def _switch(self, parent, text):
            return ctk.CTkSwitch(parent, text=text, font=self.f_small, text_color=C["muted"],
                                 fg_color=C["line"], progress_color=C["accent"],
                                 button_color=C["text"], button_hover_color="#FFFFFF",
                                 switch_width=38, switch_height=20)

        def _segmented(self, parent, values, cmd):
            return ctk.CTkSegmentedButton(parent, values=values, command=cmd, font=self.f_small, height=34,
                                          corner_radius=10, fg_color=C["raised"],
                                          unselected_color=C["raised"], unselected_hover_color=C["line"],
                                          selected_color=C["select"], selected_hover_color=C["select"],
                                          text_color=C["text"], text_color_disabled=C["muted"])

        def _card(self, parent):
            return ctk.CTkFrame(parent, fg_color=C["panel"], corner_radius=18,
                                border_width=1, border_color=C["line"])

        def _build_header(self, parent):
            head = ctk.CTkFrame(parent, fg_color="transparent")
            head.pack(fill="x", pady=(0, 18))
            logo = self._logo(46)
            if logo:
                ctk.CTkLabel(head, image=logo, text="").pack(side="left", padx=(0, 14))
            txt = ctk.CTkFrame(head, fg_color="transparent")
            txt.pack(side="left")
            ctk.CTkLabel(txt, text=APP_NAME, font=self.f_title, text_color=C["text"], height=30).pack(anchor="w")
            ctk.CTkLabel(txt, text="Turns videos into subtitles and transcripts, right on this computer.",
                         font=self.f_body, text_color=C["muted"], height=20).pack(anchor="w")

        def _build_dropzone(self, parent):
            self.drop = self._card(parent)
            self.drop.pack(fill="x")
            self.drop.grid_columnconfigure(0, weight=1)
            left = ctk.CTkFrame(self.drop, fg_color="transparent")
            left.grid(row=0, column=0, sticky="w", padx=(28, 16), pady=(20, 18))
            title = "Drop videos or folders here" if self.dnd_ok else "Add the videos you want subtitles for"
            ctk.CTkLabel(left, text=title, font=self.f_drop, text_color=C["text"], height=26).pack(anchor="w")
            # the subtitle bar from the icon, the one bright mark in the layout
            ctk.CTkFrame(left, width=140, height=6, corner_radius=3, fg_color=C["accent"]).pack(anchor="w", pady=(8, 14))
            self.sw_sub = self._switch(left, "Look inside subfolders too")
            self.sw_sub.select()
            self.sw_sub.pack(anchor="w")
            btns = ctk.CTkFrame(self.drop, fg_color="transparent")
            btns.grid(row=0, column=1, sticky="e", padx=(0, 28))
            self.btn_files = self._button(btns, "Add videos", self.pick_files)
            self.btn_files.pack(side="left", padx=(0, 10))
            self.btn_folder = self._button(btns, "Add folder", self.pick_folder)
            self.btn_folder.pack(side="left")

        def _build_body(self, parent):
            body = ctk.CTkFrame(parent, fg_color="transparent")
            body.pack(fill="both", expand=True, pady=(20, 0))
            body.grid_columnconfigure(0, weight=1)
            body.grid_columnconfigure(1, weight=0, minsize=300)
            body.grid_rowconfigure(1, weight=1)
            self.body = body

            # queue (left)
            qhead = ctk.CTkFrame(body, fg_color="transparent")
            qhead.grid(row=0, column=0, sticky="ew", pady=(0, 8))
            ctk.CTkLabel(qhead, text="Queue", font=self.f_h, text_color=C["text"]).pack(side="left")
            self.lbl_count = ctk.CTkLabel(qhead, text="", font=self.f_small, text_color=C["muted"])
            self.lbl_count.pack(side="left", padx=10)
            self.btn_clear = self._link(qhead, "Clear all", self.clear)
            self.list = ctk.CTkScrollableFrame(body, fg_color=C["panel"], corner_radius=18,
                                               border_width=1, border_color=C["line"],
                                               scrollbar_button_color="#26262C",
                                               scrollbar_button_hover_color=C["muted"])
            self.list.grid(row=1, column=0, sticky="nsew")
            self.empty = ctk.CTkLabel(self.list, text="Nothing queued yet. Videos you add will appear here.",
                                      font=self.f_body, text_color=C["muted"])
            self.empty.pack(pady=40)

            # settings (right)
            ctk.CTkLabel(body, text="Settings", font=self.f_h, text_color=C["text"]).grid(
                row=0, column=1, sticky="w", padx=(16, 0), pady=(0, 8))
            box = self._card(body)
            box.grid(row=1, column=1, rowspan=2, sticky="nsew", padx=(16, 0))
            lab = dict(font=self.f_small, text_color=C["muted"], anchor="w", height=20)
            pad = dict(anchor="w", padx=20)

            ctk.CTkLabel(box, text="Speed", **lab).pack(pady=(16, 4), **pad)
            self.seg_speed = self._segmented(box, [x[0] for x in SPEEDS], self._speed_changed)
            self.seg_speed.set(next(x[0] for x in SPEEDS if x[1] == default_model()))
            self.seg_speed.pack(**pad)
            self.lbl_hint = ctk.CTkLabel(box, text="", font=self.f_small, text_color=C["muted"],
                                         anchor="w", justify="left", wraplength=256)
            self.lbl_hint.pack(pady=(6, 0), **pad)
            self.sw_lang = self._switch(box, "Recording isn't in English")
            self.sw_lang.configure(command=self._speed_changed)
            self.sw_lang.pack(pady=(14, 0), **pad)
            self.lbl_lang = ctk.CTkLabel(box, text="", font=self.f_small, text_color=C["muted"],
                                         anchor="w", justify="left", wraplength=256)
            self.lang_anchor = ctk.CTkFrame(box, fg_color="transparent", height=1)
            self.lang_anchor.pack(fill="x")
            self._speed_changed()

            ctk.CTkLabel(box, text="Save to", **lab).pack(pady=(16, 4), **pad)
            self.seg_save = self._segmented(box, ["Next to videos", "In one folder"], self._save_changed)
            self.seg_save.set("Next to videos")
            self.seg_save.pack(**pad)
            self.out_row = ctk.CTkFrame(box, fg_color="transparent")
            self.lbl_out = ctk.CTkLabel(self.out_row, text="", font=self.f_small, text_color=C["muted"], height=24)
            self.lbl_out.pack(side="left")
            self.btn_change = self._link(self.out_row, "Change", self.pick_out_dir)
            self.btn_change.pack(side="left", padx=(8, 0))
            self.out_anchor = ctk.CTkFrame(box, fg_color="transparent", height=1)
            self.out_anchor.pack(fill="x")

            self.sw_txt = self._switch(box, "Also save a text transcript")
            self.sw_txt.select()
            self.sw_txt.pack(pady=(16, 0), **pad)
            self.sw_over = self._switch(box, "Replace files that already exist")
            self.sw_over.pack(pady=(12, 18), **pad)

            self.details = ctk.CTkTextbox(body, height=130, fg_color=C["panel"], border_width=1,
                                          border_color=C["line"], corner_radius=12, text_color=C["muted"],
                                          font=self.f_mono, wrap="word", state="disabled")

        def _build_footer(self, parent):
            foot = ctk.CTkFrame(parent, fg_color="transparent")
            foot.pack(side="bottom", fill="x", pady=(18, 0))
            self.bar = ctk.CTkProgressBar(foot, height=6, corner_radius=3, fg_color=C["raised"],
                                          progress_color=C["accent"])
            self.bar.set(0)
            row = ctk.CTkFrame(foot, fg_color="transparent")
            row.pack(fill="x")
            self.foot_row = row
            self.btn_start = ctk.CTkButton(row, text="Start", command=self.start_or_stop, width=160, height=48,
                                           corner_radius=12, fg_color=C["accent"], hover_color=C["accent_hover"],
                                           text_color=C["on_accent"], text_color_disabled="#C4B5FD",
                                           font=self.F(15, "bold"))
            self.btn_start.pack(side="right")
            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True)
            self.lbl_status = ctk.CTkLabel(left, text="Add videos to get started.", font=self.f_body,
                                           text_color=C["text"], anchor="w", height=22)
            self.lbl_status.pack(anchor="w")
            sub = ctk.CTkFrame(left, fg_color="transparent")
            sub.pack(anchor="w", pady=(2, 0))
            self.lbl_eta = ctk.CTkLabel(sub, text="", font=self.f_small, text_color=C["muted"], height=24)
            self.btn_open = self._link(sub, "Show files in folder", self.open_output)
            self.btn_details = self._link(sub, "Show details", self.toggle_details)
            self.btn_details.pack(side="left")

        # ------------------------------------------------ queue
        def _register_drop(self, widget):
            try:
                widget.drop_target_register(self._dnd_type)
                widget.dnd_bind("<<DropEnter>>", self._drop_enter)
                widget.dnd_bind("<<DropLeave>>", self._drop_leave)
                widget.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass
            for child in widget.winfo_children():
                self._register_drop(child)

        def _drop_enter(self, e):
            self.drop.configure(border_color=C["accent"])
            return e.action

        def _drop_leave(self, e):
            self.drop.configure(border_color=C["line"])
            return e.action

        def _on_drop(self, e):
            self.drop.configure(border_color=C["line"])
            if self.running:
                self.lbl_status.configure(text="Wait for the current run to finish before adding more.")
            else:
                self.add_paths(self.tk.splitlist(e.data))
            return e.action

        def pick_files(self):
            pattern = " ".join("*" + x for x in sorted(MEDIA_EXTS))
            self.add_paths(filedialog.askopenfilenames(
                title="Choose videos", filetypes=[("Videos and audio", pattern), ("All files", "*.*")]))

        def pick_folder(self):
            d = filedialog.askdirectory(title="Choose a folder with videos")
            if d:
                self.add_paths([d])

        def add_paths(self, paths):
            if not paths:
                return
            known = {str(p.resolve()).lower() for p in self.files}
            found = collect_files(paths, recursive=self.sw_sub.get() == 1)
            new = [f for f in found if str(f.resolve()).lower() not in known]
            for f in new:
                self.files.append(f)
                self._add_row(f)
            if not found:
                self.lbl_status.configure(text="No videos found there.")
            elif not new:
                self.lbl_status.configure(text="Those videos are already in the queue.")
            else:
                n = len(self.files)
                self.lbl_status.configure(text=f"{n} video{'' if n == 1 else 's'} ready. Press Start to begin.")
            self._refresh_count()

        def _add_row(self, path):
            self.empty.pack_forget()
            row = ctk.CTkFrame(self.list, fg_color=C["raised"], corner_radius=12)
            row.pack(fill="x", padx=8, pady=4)
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text=shorten(path.name, 46), font=self.f_name, text_color=C["text"],
                         anchor="w", height=20).grid(row=0, column=0, sticky="ew", padx=(16, 8), pady=(10, 0))
            ctk.CTkLabel(row, text=shorten(str(path.parent), 56, keep="end"), font=self.f_small,
                         text_color=C["muted"], anchor="w", height=18).grid(row=1, column=0, sticky="ew",
                                                                            padx=(16, 8), pady=(0, 10))
            status = ctk.CTkLabel(row, text="Ready", font=self.f_small, text_color=C["muted"], width=130, anchor="e")
            status.grid(row=0, column=1, rowspan=2, padx=(4, 4))
            rm = ctk.CTkButton(row, text="\u2715", width=32, height=32, corner_radius=8, fg_color="transparent",
                               hover_color=C["line"], text_color=C["muted"], text_color_disabled=C["raised"],
                               font=self.f_body, command=lambda p=path: self.remove(p))
            rm.grid(row=0, column=2, rowspan=2, padx=(0, 10))
            entry = {"path": path, "frame": row, "status": status, "rm": rm, "state": "ready"}
            self.rows.append(entry)
            if self.dnd_ok:
                self._register_drop(row)

        def _set_row(self, i, state, text=None):
            if not (0 <= i < len(self.rows)):
                return
            colors = {"ready": C["muted"], "waiting": C["muted"], "working": C["accent"], "done": C["ok"],
                      "skipped": C["muted"], "failed": C["bad"], "stopped": C["muted"]}
            labels = {"ready": "Ready", "waiting": "Waiting", "working": "Transcribing", "done": "Done",
                      "skipped": "Already done", "failed": "Failed", "stopped": "Stopped"}
            r = self.rows[i]
            r["state"] = state
            r["status"].configure(text=text or labels[state], text_color=colors[state])

        def remove(self, path):
            if self.running:
                return
            for i, r in enumerate(self.rows):
                if r["path"] == path:
                    r["frame"].destroy()
                    del self.rows[i]
                    del self.files[i]
                    break
            self._refresh_count()

        def clear(self):
            if self.running:
                return
            for r in self.rows:
                r["frame"].destroy()
            self.rows.clear()
            self.files.clear()
            self._refresh_count()
            self.lbl_status.configure(text="Add videos to get started.")

        def _refresh_count(self):
            n = len(self.files)
            self.lbl_count.configure(text="" if n == 0 else f"{n} video" + ("" if n == 1 else "s"))
            if n:
                self.btn_clear.pack(side="right")
            else:
                self.btn_clear.pack_forget()
                self.empty.pack(pady=40)

        # ------------------------------------------------ settings
        def _speed(self):
            return next(x for x in SPEEDS if x[0] == self.seg_speed.get())

        def _model_id(self):
            x = self._speed()
            return x[2] if self.sw_lang.get() == 1 else x[1]

        def _speed_changed(self, _=None):
            label, english, other, size, _, note = self._speed()
            download = f" Downloads {size} the first time, so you need internet once."
            self.lbl_hint.configure(text=note + ("" if find_model(english) else download))
            if self.sw_lang.get() == 1:
                self.lbl_lang.configure(text="The language is detected automatically."
                                        + ("" if find_model(other) else download))
                self.lbl_lang.pack(anchor="w", padx=20, pady=(6, 0), before=self.lang_anchor)
            else:
                self.lbl_lang.pack_forget()

        def pick_out_dir(self):
            d = filedialog.askdirectory(title="Where should the subtitles be saved?")
            if d:
                self.out_dir = str(Path(d))
                self.lbl_out.configure(text=shorten(self.out_dir, 28, keep="end"))
                return True
            return False

        def _save_changed(self, value):
            if value == "In one folder":
                if not self.out_dir and not self.pick_out_dir():
                    self.seg_save.set("Next to videos")
                    return
                self.out_row.pack(anchor="w", padx=20, pady=(6, 0), before=self.out_anchor)
            else:
                self.out_row.pack_forget()

        # ------------------------------------------------ run
        def start_or_stop(self):
            if self.running:
                self.stop_event.set()
                self.btn_start.configure(state="disabled", text="Stopping")
                self.lbl_status.configure(text="Stopping after the current line...")
                return
            if not self.files:
                self.lbl_status.configure(text="Add at least one video first.")
                return
            out_dir = self.out_dir if self.seg_save.get() == "In one folder" else None
            for i in range(len(self.rows)):
                self._set_row(i, "waiting")
            self.last_output = None
            self.had_failure = False
            self.btn_open.pack_forget()
            self.lbl_eta.pack_forget()
            self.bar.set(0)
            self.bar.pack(fill="x", pady=(0, 14), before=self.foot_row)
            self.stop_event.clear()
            self._set_running(True)
            self.log(f"Starting {len(self.files)} video(s). Speed: {self.seg_speed.get()}, "
                     f"{'any language' if self.sw_lang.get() == 1 else 'English'} ({self._model_id()})")
            threading.Thread(target=run_jobs, daemon=True,
                             args=(list(self.files), self._model_id(), out_dir,
                                   self.sw_over.get() == 1, self.sw_txt.get() == 1,
                                   self.emit, self.stop_event)).start()

        def _set_running(self, on):
            self.running = on
            state = "disabled" if on else "normal"
            for w in (self.btn_files, self.btn_folder, self.sw_sub, self.seg_speed, self.sw_lang,
                      self.seg_save, self.sw_txt, self.sw_over):
                w.configure(state=state)
            for link in (self.btn_clear, self.btn_change):
                self._enable_link(link, not on)
            for r in self.rows:
                r["rm"].configure(state=state)
            if on:
                self.btn_start.configure(text="Stop", fg_color=C["raised"], hover_color=C["line"],
                                         text_color=C["text"], border_width=1, border_color=C["line"])
            else:
                self.btn_start.configure(state="normal", text="Start", fg_color=C["accent"],
                                         hover_color=C["accent_hover"], text_color=C["on_accent"],
                                         border_width=0)

        def emit(self, kind, data=None):  # called from the worker thread
            self.events.put((kind, data))

        def _poll(self):
            try:
                while True:
                    kind, data = self.events.get_nowait()
                    self._handle(kind, data)
            except queue.Empty:
                pass
            self.after(80, self._poll)

        def _handle(self, kind, data):
            if kind == "log":
                self.log(data)
            elif kind == "status":
                self.lbl_status.configure(text=data)
                if self.bar.cget("mode") != "indeterminate":
                    self.bar.configure(mode="indeterminate")
                    self.bar.start()
            elif kind == "file":
                i, total, name = data
                if self.bar.cget("mode") == "indeterminate":
                    self.bar.stop()
                    self.bar.configure(mode="determinate")
                self.bar.set(0)
                self.file_started = time.time()
                self._set_row(i - 1, "working")
                self.lbl_status.configure(text=f"Transcribing {i} of {total}: {shorten(name, 48)}")
                self.lbl_eta.configure(text="Working out how long this will take...")
                self.lbl_eta.pack(side="left", padx=(0, 10), before=self.btn_details)
            elif kind == "progress":
                self.bar.set(data)
                cur = next((k for k, r in enumerate(self.rows) if r["state"] == "working"), None)
                if cur is not None:
                    self._set_row(cur, "working", f"Transcribing {data:.0%}")
                elapsed = time.time() - self.file_started
                if 0.03 < data < 1 and elapsed > 5:
                    self.lbl_eta.configure(text=f"About {fmt_left(elapsed * (1 - data) / data)} left on this video")
            elif kind == "result":
                i, state, detail = data
                self._set_row(i - 1, state)
                if state == "done":
                    self.last_output = detail
                elif state == "failed":
                    self.had_failure = True
            elif kind == "done":
                if self.bar.cget("mode") == "indeterminate":
                    self.bar.stop()
                    self.bar.configure(mode="determinate")
                    self.bar.set(0)
                for i, r in enumerate(self.rows):
                    if r["state"] in ("waiting", "working"):
                        self._set_row(i, "ready")
                self.log(data)
                self.lbl_status.configure(text=data)
                self.lbl_eta.pack_forget()
                self.bar.pack_forget()
                self._set_running(False)
                if self.last_output:
                    self.btn_open.pack(side="left", padx=(0, 16), before=self.btn_details)
                if self.had_failure or "Could not load" in data:
                    self.toggle_details(force=True)

        def log(self, msg):
            self.details.configure(state="normal")
            self.details.insert("end", msg + "\n")
            self.details.see("end")
            self.details.configure(state="disabled")

        def toggle_details(self, force=None):
            show = (not self.details_open) if force is None else force
            if show and not self.details_open:
                self.details.grid(row=2, column=0, sticky="ew", pady=(10, 0))
            elif not show and self.details_open:
                self.details.grid_forget()
            self.details_open = show
            self.btn_details.configure(text="Hide details" if show else "Show details")

        def open_output(self):
            if not self.last_output:
                return
            folder = str(Path(self.last_output).parent)
            try:
                if sys.platform == "win32":
                    import subprocess
                    subprocess.Popen(["explorer", "/select,", self.last_output])
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", folder])
            except Exception:
                pass

        def _on_close(self):
            if self.running and not messagebox.askyesno(APP_NAME, "Subtitles are still being made. Stop and close?"):
                return
            self.stop_event.set()
            self.destroy()

    App(initial_paths).mainloop()


# ---------------------------------------------------------------- main
def main():
    # A windowed .exe has no console; give libraries somewhere harmless to print.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    p = argparse.ArgumentParser(description="Create .srt subtitles from video/audio files.")
    p.add_argument("paths", nargs="*", help="Files and/or folders")
    p.add_argument("--cli", action="store_true", help="Run in the terminal instead of opening the window")
    p.add_argument("--speed", choices=["quick", "accurate"], default="accurate",
                   help="quick = fastest, accurate = most accurate but slower (default)")
    p.add_argument("--other-language", action="store_true",
                   help="Recording is not in English (language is detected automatically)")
    p.add_argument("--output-dir", help="Put all .srt files here (default: next to each video)")
    p.add_argument("--no-recursive", action="store_true", help="Don't look inside subfolders")
    p.add_argument("--overwrite", action="store_true", help="Replace existing subtitles and transcripts")
    p.add_argument("--no-transcript", action="store_true", help="Only save .srt subtitles, no .transcript.txt")
    args = p.parse_args()

    if args.cli:
        sys.exit(run_cli(args))
    run_gui(args.paths)


if __name__ == "__main__":
    main()
