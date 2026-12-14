###############################################################################
# REDDIT DATA PULL - DESKTOP APP
#
# A small window app students run on their own computer. It is packaged with
# PyInstaller into a Mac .app / Windows .exe that carries its own Python, so
# students never install Python or see a terminal (see README.md).
#
# The pulling itself is src/tools/reddit_pull.py, the SAME engine the
# classroom app's reddit_worker.py uses, so fixes there apply to both.
#
# Layout: form -> [Pull] runs the pull on a background thread -> progress bar
# and a short log update from a queue the window polls -> when done, a Save
# dialog writes the CSV (same columns as the classroom app).
#   [Cancel] stops a running pull and discards its results; the form keeps
#            what was typed, so a typo can be fixed and pulled again.
#   [Clear]  resets every field to its default and clears the results
#            (asks first if they weren't saved). Only when no pull is running.
#
# To run from source (for testing):  python reddit_desktop/reddit_desktop_app.py
###############################################################################

import os
import queue
import subprocess
import sys
import threading
from datetime import date, timedelta

import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

# When run from source, find the shared engine in src/tools. In the packaged
# app, PyInstaller has already bundled reddit_pull (built with --paths src/tools).
_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE_DIR = os.path.join(_HERE, "..", "src", "tools")
if os.path.isdir(_ENGINE_DIR) and _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)

import reddit_pull  # noqa: E402  (src/tools/reddit_pull.py)
import desktop_helpers as h  # noqa: E402

APP_TITLE = "Reddit Data Pull"
POLL_MS = 100


def _documents_dir():
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return docs if os.path.isdir(docs) else os.path.expanduser("~")


def _reveal_in_folder(path):
    """Show the saved file in Finder / File Explorer. Best effort only."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        elif sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except OSError:
        pass


class RedditPullApp:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.token = None
        self.run_id = 0  # bumped by each Pull, Cancel and Clear; stale thread events are ignored
        self.worker = None
        self.records = []
        self.settings = None
        self.last_saved = None

        root.title(APP_TITLE)
        root.minsize(560, 600)
        self._build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(POLL_MS, self._poll)

    # ------------------------------------------------------------------ UI

    def _build(self):
        pad = {"padx": 14, "pady": 4}
        frm = ttk.Frame(self.root, padding=(6, 10))
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)

        base = tkfont.nametofont("TkDefaultFont")
        title_font = base.copy()
        title_font.configure(size=max(base.cget("size") + 8, 18), weight="bold")
        self._title_font = title_font  # keep a reference so Tk doesn't drop it
        title = ttk.Label(frm, text=APP_TITLE, font=title_font)
        title.grid(row=0, column=0, columnspan=3, sticky="w", **pad)
        ttk.Label(
            frm, foreground="gray",
            text="Collect Reddit posts and comments by subreddit, keyword, and date range.",
        ).grid(row=1, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 10))

        r = 2
        self.subs_var = tk.StringVar(value="baseball")
        self.kw_var = tk.StringVar(value="food")
        r = self._field(frm, r, "Subreddits", self.subs_var, "Comma-separated, without r/   e.g. baseball, mlb")
        r = self._field(frm, r, "Keywords", self.kw_var, "Comma-separated; each is its own search. Leave blank for everything.")

        ttk.Label(frm, text="Content").grid(row=r, column=0, sticky="w", **pad)
        box = ttk.Frame(frm)
        box.grid(row=r, column=1, sticky="w", **pad)
        self.posts_var = tk.BooleanVar(value=True)
        self.comments_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(box, text="Posts", variable=self.posts_var).pack(side="left")
        ttk.Checkbutton(box, text="Comments", variable=self.comments_var).pack(side="left", padx=(14, 0))
        r += 1

        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        r = self._field(frm, r, "Start date", self.start_var, "YYYY-MM-DD", width=14)
        r = self._field(frm, r, "End date", self.end_var, "Optional. Blank = up to today.", width=14)

        ttk.Label(frm, text="Max records").grid(row=r, column=0, sticky="w", **pad)
        self.target_var = tk.StringVar()
        self._apply_defaults()
        spin = ttk.Spinbox(frm, from_=10, to=h.MAX_RECORDS_PER_SEARCH, increment=10,
                           textvariable=self.target_var, width=8)
        spin.grid(row=r, column=1, sticky="w", **pad)
        r += 1
        ttk.Label(frm, foreground="gray", text=f"Per search (each content type × subreddit × keyword). Up to {h.MAX_RECORDS_PER_SEARCH}.") \
            .grid(row=r, column=1, columnspan=2, sticky="w", padx=14, pady=(0, 8))
        r += 1

        btns = ttk.Frame(frm)
        btns.grid(row=r, column=0, columnspan=3, sticky="w", padx=14, pady=(8, 4))
        self.pull_btn = ttk.Button(btns, text="Pull Reddit data", command=self._start)
        self.pull_btn.pack(side="left")
        self.cancel_btn = ttk.Button(btns, text="Cancel", command=self._cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=(8, 0))
        self.clear_btn = ttk.Button(btns, text="Clear", command=self._clear)
        self.clear_btn.pack(side="left", padx=(8, 0))
        self.save_btn = ttk.Button(btns, text="Save CSV…", command=self._save, state="disabled")
        self.save_btn.pack(side="left", padx=(8, 0))
        r += 1

        self.progress = ttk.Progressbar(frm, mode="determinate", maximum=1.0)
        self.progress.grid(row=r, column=0, columnspan=3, sticky="ew", padx=14, pady=(8, 2))
        r += 1
        self.status_var = tk.StringVar(value="Ready.")
        self.status_lbl = ttk.Label(frm, textvariable=self.status_var, wraplength=520)
        self.status_lbl.grid(row=r, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 6))
        r += 1

        ttk.Label(frm, text="Details", foreground="gray").grid(row=r, column=0, sticky="w", padx=14)
        r += 1
        self.log = tk.Text(frm, height=8, wrap="word", state="disabled", relief="flat",
                           borderwidth=1, highlightthickness=1, font=tkfont.nametofont("TkDefaultFont"))
        self.log.grid(row=r, column=0, columnspan=3, sticky="nsew", padx=14, pady=(2, 10))
        frm.rowconfigure(r, weight=1)

        self.inputs = [w for w in frm.winfo_children()
                       if isinstance(w, (ttk.Entry, ttk.Spinbox))] + list(box.winfo_children())

    def _field(self, parent, row, label, var, hint, width=None):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=14, pady=(4, 0))
        entry = ttk.Entry(parent, textvariable=var, width=width or 40)
        entry.grid(row=row, column=1, columnspan=2, sticky="w" if width else "ew", padx=14, pady=(4, 0))
        ttk.Label(parent, text=hint, foreground="gray").grid(row=row + 1, column=1, columnspan=2,
                                                            sticky="w", padx=14, pady=(0, 6))
        return row + 2

    def _apply_defaults(self):
        """Every form field back to its starting value."""
        self.subs_var.set("baseball")
        self.kw_var.set("food")
        self.posts_var.set(True)
        self.comments_var.set(True)
        self.start_var.set((date.today() - timedelta(days=h.DEFAULT_LOOKBACK_DAYS)).isoformat())
        self.end_var.set("")
        self.target_var.set(str(h.DEFAULT_RECORDS))

    def _log(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_running(self, running):
        state = "disabled" if running else "normal"
        for w in self.inputs:
            try:
                w.configure(state=state)
            except tk.TclError:
                pass
        self.pull_btn.configure(state=state)
        self.clear_btn.configure(state=state)
        self.cancel_btn.configure(state="normal" if running else "disabled")
        if running:
            self.save_btn.configure(state="disabled")

    # ------------------------------------------------------------ actions

    def _start(self):
        types = [t for t, v in (("posts", self.posts_var), ("comments", self.comments_var)) if v.get()]
        settings, errors = h.validate(
            reddit_pull.parse_list(self.subs_var.get()),
            reddit_pull.parse_list(self.kw_var.get()),
            types, self.start_var.get(), self.end_var.get(), self.target_var.get(),
        )
        if errors:
            messagebox.showerror("Please fix the form", "\n\n".join(errors), parent=self.root)
            return

        self.settings = settings
        self.records = []
        self.last_saved = None
        self.token = h.CancelToken()
        self.run_id += 1
        self.progress["value"] = 0
        self.status_var.set("Starting…")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._set_running(True)

        self.worker = threading.Thread(target=self._run_pull, args=(settings, self.token, self.run_id), daemon=True)
        self.worker.start()

    def _cancel(self):
        """Stop the running pull and discard what it found. The form keeps
        what was typed. Anything the stopped pull still reports (it may be
        mid-request for a few seconds) carries an old run_id and is ignored."""
        if not (self.worker and self.worker.is_alive()):
            return
        self.token.cancel()
        self.run_id += 1
        self.records = []
        self.progress["value"] = 0
        self._set_running(False)
        self.save_btn.configure(state="disabled")
        self.status_var.set("Cancelled. Nothing was saved. Fix anything above and click Pull Reddit data again.")
        self._log("Cancelled.")

    def _clear(self):
        """Every field back to its default, results and details cleared.
        Only available when no pull is running."""
        if self.worker and self.worker.is_alive() and not self.token.cancelled:
            return
        if self.records and not self.last_saved:
            if not messagebox.askyesno(
                "Clear?", "Clear these results? You haven't saved them yet.", parent=self.root,
            ):
                return
        self.run_id += 1
        self.records = []
        self.settings = None
        self.last_saved = None
        self._apply_defaults()
        self.progress["value"] = 0
        self.status_var.set("Ready.")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.save_btn.configure(state="disabled")

    def _save(self):
        if not self.records:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Reddit data",
            initialdir=_documents_dir(),
            initialfile=h.default_filename(self.settings["subreddits"], self.settings["keywords"]),
            defaultextension=".csv",
            filetypes=[("CSV file", "*.csv")],
        )
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(reddit_pull.to_csv_bytes(self.records))
        except OSError as e:
            messagebox.showerror("Couldn't save", f"The file couldn't be saved:\n\n{e}", parent=self.root)
            return
        self.last_saved = path
        self.status_var.set(f"{h.summary_text(self.records)}  Saved to {path}")
        self._log(f"Saved: {path}")
        _reveal_in_folder(path)

    def _on_close(self):
        if self.worker and self.worker.is_alive() and not self.token.cancelled:
            if not messagebox.askyesno("Pull in progress", "A pull is still running. Quit anyway?", parent=self.root):
                return
            self.token.cancel()
        elif self.records and not self.last_saved:
            if not messagebox.askyesno("Not saved", "You haven't saved these results. Quit anyway?", parent=self.root):
                return
        self.root.destroy()

    # ------------------------------------------------- background thread

    def _run_pull(self, s, token, run_id):
        """Runs off the main thread. Talks to the window only through
        self.events (Tk widgets must only be touched by the main thread)."""
        def on_progress(done, total, label, n):
            token.check()
            self.events.put((run_id, "progress", done, total, label, n))

        def log(msg):
            self.events.put((run_id, "log", msg))

        try:
            records, warnings = reddit_pull.pull(
                s["subreddits"], s["keywords"], s["types"], s["target"],
                after=s["after"], end=s["end"],
                sleep=token.sleep, log=log, on_progress=on_progress,
            )
            self.events.put((run_id, "done", records, warnings))
        except h.Cancelled:
            self.events.put((run_id, "cancelled"))
        except Exception as e:  # network down, unexpected reply, etc.
            self.events.put((run_id, "error", f"{type(e).__name__}: {e}"))

    def _poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._poll)

    def _handle(self, ev):
        if ev[0] != self.run_id:
            return  # from a pull that Cancel or Clear already discarded
        ev = ev[1:]
        kind = ev[0]
        if kind == "progress":
            _, done, total, label, n = ev
            self.progress["value"] = (done / total) if total else 1.0
            if label != "Done":
                self.status_var.set(f"Search {done + 1} of {total}: {label} — {n} records")
        elif kind == "log":
            self._log(ev[1])
        elif kind == "done":
            _, records, warnings = ev
            self._set_running(False)
            self.progress["value"] = 1.0
            self.records = records
            for w in warnings:
                self._log("Warning: " + w)
            if not records:
                self.status_var.set("No records found. Try a wider date range, different keywords, or another subreddit.")
                return
            note = "  Some searches stopped early — see Details." if warnings else ""
            self.status_var.set(h.summary_text(records) + note)
            self.save_btn.configure(state="normal")
            self._save()
        elif kind == "cancelled":
            self._set_running(False)
            self.progress["value"] = 0
            self.status_var.set("Cancelled. Nothing was saved.")
        elif kind == "error":
            self._set_running(False)
            self.status_var.set("The pull failed. Check your internet connection and try a smaller search.")
            self._log("Error: " + ev[1])
            messagebox.showerror(
                "Pull failed",
                "The pull couldn't finish:\n\n" + ev[1] +
                "\n\nIf this keeps happening, use the Reddit Data Pull page in the class app instead.",
                parent=self.root,
            )


def self_test(report_path):
    """Used by the GitHub Actions build (not by students): checks that the
    PACKAGED app has everything it needs, then exits. Writes its report to a
    file because a windowed app has no console to print to.

    Exit code 0 = the window toolkit, the pull engine, and HTTPS certificates
    are all bundled. The live Arctic Shift request is reported but doesn't
    fail the build (the archive can be busy)."""
    lines, ok = [], True
    try:
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        lines.append(f"tk: ok (Tk {tk.TkVersion})")
    except Exception as e:
        ok = False
        lines.append(f"tk: FAILED {e!r}")
    try:
        import certifi
        import requests
        cert_ok = os.path.exists(certifi.where())
        ok = ok and cert_ok
        lines.append(f"requests {requests.__version__}; certificates bundled: {cert_ok}")
    except Exception as e:
        ok = False
        lines.append(f"requests/certifi: FAILED {e!r}")
    lines.append(f"engine: {reddit_pull.BASE_URL}")
    try:
        data = reddit_pull.fetch_page(
            "posts", reddit_pull.build_params("posts", "baseball", "", "2026-01-01"),
            sleep=lambda s: None, log=lambda m: None)
        lines.append(f"live request: ok ({len(data)} posts)")
    except Exception as e:
        lines.append(f"live request: not ok ({e}) -- informational only")
    lines.append("RESULT: PASS" if ok else "RESULT: FAIL")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--self-test":
        sys.exit(self_test(sys.argv[2]))
    if sys.platform.startswith("win"):
        try:  # sharp text on high-resolution Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    RedditPullApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
