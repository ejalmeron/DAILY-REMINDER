"""Morning Routine: one-file desktop widget + alarms + wake-from-sleep (Windows, Python 3.8+).

Run it:     python3.15 routine_widget.py      (the first run sets everything up, then use the Desktop icon)
Options:    --build       make MorningRoutine.exe next to this file (needs uv)
            --test-wake   3-minute wake-from-sleep test
            --uninstall   remove the wake-up task and icons
Your routine is saved in routine.json (created on first run). Edit it from the widget: right-click > Settings."""
import base64, hashlib, json, os, sys, time, socket, shutil, threading, subprocess, webbrowser, ctypes
import random
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import font as tkfont
from datetime import datetime, timedelta

try:
    import winsound
except ImportError:
    winsound = None

FROZEN = getattr(sys, "frozen", False)  # True when running as MorningRoutine.exe
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
CFG, STATE = os.path.join(HERE, "routine.json"), os.path.join(HERE, "state.json")
UI = os.path.join(HERE, "ui.json")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
BG, FG, DIM, YEL = "#f2f0eb", "#101010", "#6a6a6a", "#f4c20d"  # paper, ink, grey, lemon yellow
HEAD, BODY = "Impact", "Arial"
DEF_TITLE = "MY DAILY|TIMETABLE"
DEF_TAG = "IT'S NOT A BAD LIFE, IT'S ONLY A BAD DAY"
DEF_FOOT = "I believe in you! I hope you also believe in yourself!"
THEMES = {  # paper, ink, grey, accent
    "Paper": ("#f2f0eb", "#101010", "#6a6a6a", "#f4c20d"),
    "Teal": ("#86cdd2", "#0a0a0a", "#3b7378", "#c8153f"),
}


def apply_theme(name):
    global BG, FG, DIM, YEL
    BG, FG, DIM, YEL = THEMES.get(name, THEMES["Paper"])


def read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def log(msg):
    with open(os.path.join(HERE, "wake.log"), "a", encoding="utf-8") as f:
        f.write("%s  %s\n" % (datetime.now().strftime("%a %d %b %H:%M:%S"), msg))


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def at(hhmm):
    t = datetime.strptime(hhmm, "%H:%M").time()
    return datetime.combine(datetime.now().date(), t)


def span(it):
    """'7:00 - 8:00' like the printed timetable (12-hour, no am/pm)."""
    f = lambda hm: datetime.strptime(hm, "%H:%M").strftime("%I:%M").lstrip("0")
    return f(it["time"]) + (" - " + f(it["end"]) if it.get("end") else "")


def star(cx, cy, k=1.0):
    pts = [(0, -42), (7, -9), (40, 0), (7, 9), (0, 42), (-7, 9), (-40, 0), (-7, -9)]
    return [v for x, y in pts for v in (cx + x * k, cy + y * k)]


def keep_awake(on):
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x1 if on else 0))


def wake_screen():
    if os.name == "nt":
        u = ctypes.windll.user32
        u.mouse_event(1, 1, 0, 0, 0)
        u.mouse_event(1, -1, 0, 0, 0)


def ring(stop, loop):
    if not winsound:
        return
    t0 = datetime.now()
    while not stop.is_set() and (datetime.now() - t0).seconds < 90:
        for f in (880, 1175, 880, 1175):
            if stop.is_set():
                return
            winsound.Beep(f, 170)
        if not loop:
            return
        stop.wait(0.7)


def play(stop, loop, path, secs):
    """Play your own sound file (mp3/wav/wma) with Windows MCI; fall back to beeps."""
    if path and os.name == "nt" and os.path.exists(path):
        mci, al = ctypes.windll.winmm.mciSendStringW, "snd%d" % id(stop)
        if any(mci(c % (path, al), None, 0, 0) == 0
               for c in ('open "%s" type mpegvideo alias %s', 'open "%s" alias %s')):
            buf, t0 = ctypes.create_unicode_buffer(32), datetime.now()
            mci("play " + al, None, 0, 0)
            stop.wait(0.5)
            while not stop.is_set() and (datetime.now() - t0).seconds < secs:
                mci("status %s mode" % al, buf, 32, 0)
                if buf.value != "playing":
                    if not loop:
                        break
                    mci("play %s from 0" % al, None, 0, 0)
                stop.wait(0.3)
            mci("close " + al, None, 0, 0)
            return
    ring(stop, loop)


class App:
    def __init__(self):
        apply_theme(read(UI, {}).get("theme", "Paper"))
        self.cfg = read(CFG, {})
        self.mtime = os.path.getmtime(CFG) if os.path.exists(CFG) else 0
        self.st = self.load_state()
        self.awake_until, self.n_alerts, self.off, self.err = None, 0, None, ""
        self.rs, self.water_due, self.scale = None, False, read(UI, {}).get("scale", 1.0)
        self.last, self.holding = datetime.now(), False
        self.view = read(UI, {}).get("view", "week")
        self.next_water = datetime.now() + timedelta(minutes=self.cfg.get("water_every_minutes", 60))
        r = self.root = tk.Tk()
        r.title("Morning routine")
        r.overrideredirect(True)
        r.configure(bg=FG)
        r.attributes("-alpha", 0.94)
        self.body = tk.Frame(r, bg=BG)
        self.body.pack(padx=2, pady=2)
        self.pin = tk.BooleanVar(value=False)
        m = self.menu = tk.Menu(r, tearoff=0)
        m.add_checkbutton(label="Keep on top", variable=self.pin,
                          command=lambda: r.attributes("-topmost", self.pin.get()))
        m.add_command(label="Settings...", command=self.settings)
        sz = tk.Menu(m, tearoff=0)
        for name, k in (("Small", 0.75), ("Medium", 1.0), ("Large", 1.3), ("Extra large", 1.7)):
            sz.add_command(label=name, command=lambda k=k: self.set_scale(k))
        m.add_cascade(label="Size", menu=sz)
        th = tk.Menu(m, tearoff=0)
        for name in THEMES:
            th.add_command(label=name, command=lambda n=name: self.set_theme(n))
        m.add_cascade(label="Theme", menu=th)
        m.add_command(label="Show whole week", command=lambda: self.set_view("week"))
        m.add_command(label="Show today only", command=lambda: self.set_view("today"))
        m.add_command(label="Center on screen", command=self.center)
        m.add_command(label="Log a glass of water", command=lambda: self.drink())
        m.add_command(label="Edit as text", command=lambda: subprocess.Popen(["notepad", CFG]))
        m.add_command(label="Test alarm", command=lambda: self.fire(
            {"title": "Test alarm", "note": "If you can hear this, mornings are handled.", "alarm": True}))
        m.add_command(label="Test wake-from-sleep (3 min)", command=test_wake)
        m.add_command(label="Repair wake-up and icons", command=lambda: install())
        m.add_command(label="Uninstall wake-up and icons", command=uninstall)
        m.add_separator()
        m.add_command(label="Quit", command=r.destroy)
        r.bind_all("<ButtonPress-1>", self.grab)
        r.bind_all("<B1-Motion>", self.drag)
        r.bind_all("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root)
                   if e.widget.winfo_toplevel() is self.root else None)
        r.bind_all("<MouseWheel>", self.wheel)
        self.build()
        self.center()

        def pop():  # the window is on screen now: center it again and pop to the front for a few seconds
            self.center()
            r.lift()
            r.attributes("-topmost", True)
            r.after(4000, lambda: r.attributes("-topmost", self.pin.get()))
        r.after(200, pop)
        r.after(700, self.center)  # and once more, in case Windows moved it while it was opening
        self.tick()
        r.mainloop()

    def load_state(self):
        s, today = read(STATE, {}), datetime.now().strftime("%Y-%m-%d")
        return s if s.get("date") == today else {"date": today, "water": 0, "fired": []}

    def grab(self, e):
        if e.widget.winfo_toplevel() is self.root:
            self.off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag(self, e):
        if self.off and not self.rs and e.widget.winfo_toplevel() is self.root:
            self.root.geometry("+%d+%d" % (e.x_root - self.off[0], e.y_root - self.off[1]))

    def today_items(self):
        d = DAYS[datetime.now().weekday()]
        its = [(at(i["time"]), i) for i in self.cfg.get("routine", []) if d in i.get("days", DAYS)]
        return sorted(its, key=lambda x: x[0])

    def S(self, n):
        return max(1, int(round(n * self.scale)))

    def F(self, name, size, *style):
        return (name, self.S(size)) + style

    def set_scale(self, s):
        self.scale = min(max(round(s, 2), 0.6), 2.2)
        write(UI, dict(read(UI, {}), scale=self.scale))
        self.build()
        self.paint(datetime.now())
        r = self.root
        r.update_idletasks()
        x = min(r.winfo_x(), r.winfo_screenwidth() - r.winfo_reqwidth() - 8)
        y = min(r.winfo_y(), r.winfo_screenheight() - r.winfo_reqheight() - 48)
        r.geometry("+%d+%d" % (max(x, 0), max(y, 0)))

    def rs_start(self, e):
        self.rs = (e.x_root, self.root.winfo_width())

    def rs_end(self, e):
        if self.rs:
            x0, w0 = self.rs
            self.rs = None
            ns = self.scale * max(w0 + e.x_root - x0, 120) / w0
            self.root.after(20, lambda: self.set_scale(ns))

    def set_theme(self, name):
        apply_theme(name)
        write(UI, dict(read(UI, {}), theme=name))
        self.root.configure(bg=FG)
        self.body.configure(bg=BG)
        self.build()
        self.paint(datetime.now())

    def center(self):
        r = self.root
        r.update_idletasks()
        w, h = r.winfo_reqwidth(), r.winfo_reqheight()
        r.geometry("+%d+%d" % ((r.winfo_screenwidth() - w) // 2, max(56, (r.winfo_screenheight() - h) // 2)))

    def wheel(self, e):
        try:
            mine = e.widget.winfo_toplevel() is self.root
        except Exception:
            return
        if mine:
            self.lc.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def set_view(self, v):
        self.view = v
        write(UI, dict(read(UI, {}), view=v))
        self.set_scale(self.scale)

    def photo_header(self, W):
        """The chosen photo, scaled to the widget width (tall photos are cropped to a square). None = use text."""
        src = self.cfg.get("masthead_photo", "")
        if os.name != "nt" or not src or not os.path.exists(src):
            return None
        cache = os.path.join(HERE, "cache")
        os.makedirs(cache, exist_ok=True)
        key = hashlib.md5(("%s|%s|%d" % (src, os.path.getmtime(src), W)).encode()).hexdigest()[:12]
        dst = os.path.join(cache, "hdr_%s.png" % key)
        if not os.path.exists(dst):
            for f in os.listdir(cache):  # drop older sizes
                if f.startswith("hdr_"):
                    os.remove(os.path.join(cache, f))
            ps = "$src=%s; $dst=%s; $w=%d; $maxh=%d\n" % (q(src), q(dst), W, W) + PHOTO_PS
            enc = base64.b64encode(ps.encode("utf-16-le")).decode()
            try:
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                               creationflags=0x08000000, timeout=30, capture_output=True)
            except Exception:
                return None
        try:
            self.hdr_img = tk.PhotoImage(file=dst)
        except tk.TclError:
            return None
        c = tk.Canvas(self.body, width=W, height=self.hdr_img.height(), bg=BG, highlightthickness=0)
        c.create_image(0, 0, anchor="nw", image=self.hdr_img)
        return c

    def masthead(self, W, U):
        """Two justified lines of heavy type with worn-ink speckle, then the spread-out tagline."""
        if self.cfg.get("masthead") == "photo":  # your own photo instead of the title text
            pc = self.photo_header(W)
            if pc is not None:
                return pc
        rnd = random.Random(7)
        c = tk.Canvas(self.body, width=W, bg=BG, highlightthickness=0)
        title = self.cfg.get("title", DEF_TITLE)
        if "|" not in title and len(title.split()) > 1:  # no manual break: two balanced lines
            ws = title.split()
            k = min(range(1, len(ws)), key=lambda i: abs(len(" ".join(ws[:i])) - len(" ".join(ws[i:]))))
            title = " ".join(ws[:k]) + "|" + " ".join(ws[k:])
        lines, M = title.split("|"), U(18)
        big = tkfont.Font(family=HEAD, size=-100)
        px = max(8, int(min(100 * (W - 2 * M) / max(big.measure(l), 1) for l in lines)))
        f = tkfont.Font(family=HEAD, size=-px)
        y, spans = U(22), []
        for line in lines:
            nat = sum(f.measure(ch) for ch in line)
            gap = min((W - 2 * M - nat) / max(len(line) - 1, 1), 0.5 * px)
            x = M + (W - 2 * M - nat - gap * (len(line) - 1)) / 2
            for ch in line:
                c.create_text(x, y - int(0.17 * px), anchor="nw", text=ch, font=f, fill=FG)
                x += f.measure(ch) + gap
            spans.append((y, y + int(0.79 * px)))  # where the capitals sit
            y += int(0.79 * px) + U(30)
        for y0, y1 in spans:
            for _ in range(int((y1 - y0) * W / 45)):
                x, yy = rnd.randint(0, W), rnd.randint(y0, y1)
                c.create_rectangle(x, yy, x + rnd.randint(1, 2), yy + rnd.randint(1, 2), fill=BG, outline="")
        ty, words = spans[-1][1] + U(22), self.cfg.get("tagline", DEF_TAG).split()
        if words:
            tp = U(24)
            while True:
                tf = tkfont.Font(family="Arial Black", size=-tp)
                total = sum(tf.measure(w) for w in words)
                if total <= 0.8 * (W - 2 * M) or tp <= 5:
                    break
                tp -= 1
            gap, x = (W - 2 * M - total) / max(len(words) - 1, 1), M
            for w in words:
                c.create_text(x, ty, anchor="nw", text=w, font=tf, fill=FG)
                x += tf.measure(w) + gap
            ty += tp
        c.config(height=int(ty + U(16)))
        return c

    def build(self):
        for w in self.body.winfo_children():
            w.destroy()
        b, self.items, self.rows = self.body, self.today_items(), []
        W = self.S(316)
        U = lambda n: max(1, int(round(n * W / 1000)))  # 1000 units = full width, like the printed timetable
        fnt = lambda fam, px, wt="normal", **k: tkfont.Font(family=fam, size=-U(px), weight=wt, **k)
        self.fn = {"item": fnt(BODY, 42), "bold": fnt(BODY, 42, "bold"), "strike": fnt(BODY, 42, overstrike=True)}
        rule = lambda p, h: tk.Frame(p, bg=FG, height=max(1, U(h))).pack(fill="x")
        pad = U(9)
        self.masthead(W, U).pack(fill="x")
        rule(b, 10)
        hdr = tk.Frame(b, bg=BG)
        hdr.pack(fill="x", padx=U(30))
        tk.Label(hdr, text="Schedule", bg=BG, fg=FG, font=fnt(HEAD, 98)).pack(side="left")
        self.clock = tk.Label(hdr, bg=BG, fg=FG, font=fnt(HEAD, 98))
        self.clock.pack(side="right")
        rule(b, 3)
        tk.Label(b, text="Time", bg=BG, fg=FG, font=fnt(HEAD, 70), anchor="e").pack(fill="x", padx=U(40))
        rule(b, 2.5)
        lc = self.lc = tk.Canvas(b, width=W, height=1, bg=BG, highlightthickness=0, yscrollincrement=U(68))
        lc.pack(fill="x")
        inner = tk.Frame(lc, bg=BG)
        lc.create_window(0, 0, window=inner, anchor="nw", width=W)
        today, today_hdr = DAYS[datetime.now().weekday()], None
        for d in ([today] if self.view == "today" else DAYS):
            its = sorted((i for i in self.cfg.get("routine", []) if d in i.get("days", DAYS)), key=lambda i: i["time"])
            if not its and d != today:
                continue
            hf = tk.Frame(inner, bg=BG)
            hf.pack(fill="x")
            if d == today:
                today_hdr = hf
            tk.Label(hf, text=FULL[DAYS.index(d)], bg=BG, fg=FG, font=fnt(BODY, 46, "bold"),
                     anchor="w").pack(side="left", padx=(U(30), 0), pady=pad)
            rule(inner, 2.5)
            if not its:
                tk.Label(inner, text="Nothing scheduled today.", bg=BG, fg=DIM, font=self.fn["item"],
                         anchor="w").pack(fill="x", padx=U(55), pady=pad)
                rule(inner, 2.5)
            for it in its:
                rf = tk.Frame(inner, bg=BG)
                rf.pack(fill="x")
                l = tk.Label(rf, text=it["title"], bg=BG, fg=FG, font=self.fn["item"], anchor="w")
                l.pack(side="left", padx=(U(55), 0), pady=pad)
                r = tk.Label(rf, text=span(it), bg=BG, fg=FG, font=self.fn["item"], anchor="e")
                r.pack(side="right", padx=(0, U(40)))
                rule(inner, 2.5)
                if d == today:
                    t = at(it["time"])
                    self.rows.append((rf, l, r, it, t, at(it["end"]) if it.get("end") else t))
        inner.update_idletasks()
        ih = inner.winfo_reqheight()
        lc.config(height=ih, scrollregion=(0, 0, W, ih))
        rule(b, 6)
        self.cd = tk.Label(b, bg=BG, fg=FG, font=self.fn["bold"], anchor="w", justify="left", wraplength=W - U(80))
        self.cd.pack(fill="x", padx=U(40), pady=pad)
        rule(b, 2.5)
        wr = tk.Frame(b, bg=BG)
        wr.pack(fill="x")
        self.wl = tk.Label(wr, bg=BG, fg=FG, font=fnt(BODY, 46, "bold"))
        self.wl.pack(side="left", padx=(U(30), 0), pady=pad)
        self.wg = tk.Label(wr, bg=BG, fg=FG, font=self.fn["item"])
        self.wg.pack(side="right", padx=(0, U(40)))
        rule(b, 2.5)
        self.wn = tk.Label(b, bg=BG, fg=DIM, font=fnt(BODY, 34), anchor="w")
        self.wn.pack(fill="x", padx=U(40), pady=U(8))
        self.wbtn = tk.Button(b, text="+ I drank water", command=self.drink, bg=FG, fg=BG, bd=0, relief="flat",
                              activebackground=DIM, activeforeground=BG, font=fnt(HEAD, 60), cursor="hand2")
        ft = self.foot = tk.Frame(b, bg=BG)  # the water button is packed above this only when it's time to drink
        ft.pack(fill="x")
        rule(ft, 6)
        tk.Label(ft, text=self.cfg.get("footer", DEF_FOOT), bg=BG, fg=FG, font=tkfont.Font(family=BODY, size=-max(10, U(26))),
                 justify="center",
                 wraplength=U(430)).pack(padx=U(30), pady=U(34))
        g = tk.Label(ft, text="\u25e2", bg=BG, fg=FG, font=fnt(BODY, 28), cursor="size_nw_se")
        g.place(relx=1.0, rely=1.0, anchor="se")  # drag to resize
        g.bind("<ButtonPress-1>", self.rs_start)
        g.bind("<ButtonRelease-1>", self.rs_end)
        self.root.update_idletasks()
        over = b.winfo_reqheight() + 6 - int(self.root.winfo_screenheight() * 0.86)
        if over > 0:  # too tall for the screen: the list scrolls (mouse wheel)
            lc.config(height=max(U(200), ih - over))
        if today_hdr is not None:  # open the list at today
            ty = 0
            for ch in inner.winfo_children():
                if ch is today_hdr:
                    break
                ty += ch.winfo_reqheight()

            def to_today():
                try:
                    lc.yview_moveto(ty / max(ih, 1))
                except tk.TclError:
                    pass
            self.root.after(120, to_today)

    def tick(self):
        now = datetime.now()
        if (now - self.last).seconds > 30:
            log("laptop resumed (was asleep ~%d min)" % ((now - self.last).seconds // 60))
        self.last = now
        try:
            if self.st["date"] != now.strftime("%Y-%m-%d"):
                self.st = self.load_state()
                self.water_due = False
                self.build()
            mt = os.path.getmtime(CFG)
            if mt != self.mtime:
                self.mtime = mt
                try:
                    with open(CFG, encoding="utf-8") as f:
                        self.cfg = json.load(f)
                    self.err = ""
                    self.build()
                    install(quiet=True)  # re-schedule the wake-up for the new times
                except Exception as e:
                    self.err = "routine.json has a typo: %s" % e
            self.check(now)
            self.hold(now)
            self.paint(now)
        except Exception as e:
            with open(os.path.join(HERE, "error.log"), "a") as f:
                f.write("%s %r\n" % (now, e))
        self.root.after(1000, self.tick)

    def check(self, now):
        hu, prev = timedelta(minutes=self.cfg.get("headsup_minutes", 10)), None
        for t, it in self.items:
            k = "hu|" + it["time"] + it["title"]
            if hu and it.get("alarm") and prev and prev < t - hu <= now < t and k not in self.st["fired"]:
                self.st["fired"].append(k)
                write(STATE, self.st)
                self.fire({"title": "In %d min: %s" % (hu.seconds // 60, it["title"]),
                           "note": it.get("note", ""), "headsup": True})
            prev = t
        for t, it in self.items:
            k = it["time"] + it["title"]
            if now >= t and k not in self.st["fired"]:
                self.st["fired"].append(k)
                write(STATE, self.st)
                if (now - t).seconds < 600:  # skip anything missed by 10+ minutes
                    self.fire(it)
        a, z = at(self.cfg.get("water_from", "07:00")), at(self.cfg.get("water_to", "21:00"))
        if a <= now <= z and now >= self.next_water:
            self.next_water = now + timedelta(minutes=self.cfg.get("water_every_minutes", 60))
            if self.st["water"] < self.cfg.get("water_goal", 8):
                self.water_due = True
                self.fire({"title": "Drink water", "note": "A glass now keeps the day easy.", "water": True})

    def hold(self, now):
        # keep the laptop awake from 4 minutes before until 10 minutes after each task
        soon = any(timedelta(minutes=-10) <= t - now <= timedelta(minutes=4) for t, _ in self.items)
        if soon != self.holding:
            self.holding = soon
            keep_awake(soon)

    def paint(self, now):
        self.clock.config(text=now.strftime("%I:%M %p").lstrip("0"))
        nxt = next(((t, it) for t, it in self.items if t > now), None)
        if self.err:
            msg = self.err
        elif nxt:
            msg = "Next: %s in %s" % (nxt[1]["title"], str(nxt[0] - now).split(".")[0])
        else:
            msg = "Nothing left today."
        self.cd.config(text=msg)
        for rf, l, r, it, t, e in self.rows:  # today's rows
            is_next, done = bool(nxt) and it is nxt[1], e <= now
            bg, fg = (FG, BG) if is_next else (BG, DIM if done else FG)  # the next task is inked in black
            for w in (rf, l, r):
                w.config(bg=bg)
            l.config(fg=fg, font=self.fn["bold" if is_next else "strike" if done else "item"])
            r.config(fg=fg, font=self.fn["bold" if is_next else "item"])
        n, g = self.st["water"], self.cfg.get("water_goal", 8)
        self.wl.config(text="Water  %d/%d" % (n, g))
        self.wg.config(text="\u25a0" * min(n, g) + "\u25a1" * max(g - n, 0))
        if self.water_due and n < g:
            self.wn.config(text="Time to drink water!", fg=FG)
            if not self.wbtn.winfo_manager():
                self.wbtn.pack(fill="x", padx=self.S(10), pady=(6, 6), before=self.foot)
        else:
            left = max(self.next_water - now, timedelta(0))
            self.wn.config(text="next reminder in " + str(left).split(".")[0], fg=DIM)
            if self.wbtn.winfo_manager():
                self.wbtn.pack_forget()

    def drink(self):
        self.st["water"] += 1
        self.water_due = False
        write(STATE, self.st)
        self.next_water = datetime.now() + timedelta(minutes=self.cfg.get("water_every_minutes", 60))

    def find_brave(self):
        b = self.cfg.get("browser_path")
        if b and os.path.exists(b):
            return b
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            p = os.path.join(os.environ.get(env, ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe")
            if os.path.exists(p):
                return p
        return shutil.which("brave")

    def open_link(self, url):
        if not url:
            return
        if "://" not in url:
            url = "https://" + url
        b = self.find_brave()
        if b:
            subprocess.Popen([b, url])  # opens a new Brave tab
        else:
            webbrowser.open(url)  # Brave not found: use the default browser

    def settings(self):
        if getattr(self, "sw", None) and self.sw.winfo_exists():
            self.sw.lift()
            return
        cfg = json.loads(json.dumps(self.cfg))
        cfg.setdefault("routine", [])
        w = self.sw = tk.Toplevel(self.root)
        w.title("Routine settings")
        w.configure(bg=BG)
        cur = [None]
        v = {k: tk.StringVar() for k in ("time", "title", "note", "link", "sound")}
        g = {k: tk.StringVar(value=str(cfg.get(k, d))) for k, d in (
            ("water_every_minutes", 60), ("water_goal", 8), ("water_from", "07:00"), ("water_to", "21:00"),
            ("alarm_sound", ""), ("water_sound", ""), ("browser_path", ""), ("headsup_minutes", 10),
            ("title", DEF_TITLE), ("tagline", DEF_TAG), ("footer", DEF_FOOT),
            ("masthead", "text"), ("masthead_photo", ""))}
        dv, al = [tk.BooleanVar() for _ in DAYS], tk.BooleanVar()
        order = lambda it: (min(DAYS.index(d) for d in (it.get("days") or DAYS)), it["time"])
        cfg["routine"].sort(key=order)
        lb = tk.Listbox(w, width=36, height=24, bg=BG, fg=FG, selectbackground=FG, selectforeground=BG,
                        font=("Consolas", 10), bd=0, highlightthickness=1, highlightbackground=DIM,
                        exportselection=False)
        lb.grid(row=0, column=0, rowspan=23, padx=10, pady=10, sticky="ns")

        def btn(parent, text, cmd):
            return tk.Button(parent, text=text, command=cmd, bg=FG, fg=BG, bd=0, relief="flat",
                             font=(HEAD, 12), activebackground=DIM, padx=12, cursor="hand2")

        def field(r, text, var, extra=None):
            tk.Label(w, text=text, bg=BG, fg=DIM, font=(BODY, 10), anchor="w").grid(row=r, column=1, sticky="w", padx=8)
            tk.Entry(w, textvariable=var, width=40, bg=BG, fg=FG, insertbackground=FG, relief="flat",
                     highlightthickness=1, highlightbackground=DIM, highlightcolor=FG,
                     font=(BODY, 11)).grid(row=r, column=2, sticky="ew", pady=3)
            if extra:
                extra.grid(row=r, column=3, padx=8)

        def browse(var, audio=True):
            kw = ({"initialdir": os.path.join(HERE, "sounds"), "filetypes": [("Audio", "*.mp3 *.wav *.wma")]}
                  if audio else {"filetypes": [("Brave", "*.exe")]})
            p = filedialog.askopenfilename(parent=w, **kw)
            if p:
                var.set(os.path.normpath(p))

        def label(it):
            ds = it.get("days") or DAYS
            return "%-11s %s  %s" % ("Every day" if len(ds) == 7 else ",".join(ds), it["time"], it["title"])

        def refresh(sel):
            lb.delete(0, "end")
            for i, it in enumerate(cfg["routine"]):
                lb.insert("end", label(it))
                if it is sel:
                    lb.selection_set(i)

        def load(it):
            for k in v:
                v[k].set(it.get(k, "") or "")
            if it.get("end"):
                v["time"].set(it["time"] + "-" + it["end"])
            for d, b in zip(DAYS, dv):
                b.set(d in (it.get("days") or DAYS))
            al.set(bool(it.get("alarm")))

        def commit():
            it = cur[0]
            if it is None:
                return True
            try:
                a, _, z = v["time"].get().partition("-")
                it["time"] = datetime.strptime(a.strip(), "%H:%M").strftime("%H:%M")
                it["end"] = datetime.strptime(z.strip(), "%H:%M").strftime("%H:%M") if z.strip() else ""
            except ValueError:
                messagebox.showerror("Time", "Use 24-hour time like 06:30, or a range like 08:00-11:00.", parent=w)
                return False
            for k in ("title", "note", "link", "sound"):
                it[k] = v[k].get().strip()
            it["title"] = it["title"] or "Untitled"
            it["days"] = [d for d, b in zip(DAYS, dv) if b.get()] or list(DAYS)
            it["alarm"] = al.get()
            return True

        def pick(_=None):
            s = lb.curselection()
            if not s or cfg["routine"][s[0]] is cur[0]:
                return
            nxt = cfg["routine"][s[0]]
            if commit():
                cur[0] = nxt
                load(nxt)
            refresh(cur[0])

        def new():
            if commit():
                cur[0] = {"time": "07:00", "title": "New task", "note": "", "link": "",
                          "days": list(DAYS), "alarm": False}
                cfg["routine"].append(cur[0])
                load(cur[0])
                refresh(cur[0])

        def delete():
            if cur[0] is not None:
                cfg["routine"] = [i for i in cfg["routine"] if i is not cur[0]]
                cur[0] = None
                load({})
                refresh(None)

        def save():
            if not commit():
                return
            try:
                for k in ("water_every_minutes", "water_goal", "headsup_minutes"):
                    cfg[k] = int(g[k].get())
                for k in ("water_from", "water_to"):
                    cfg[k] = datetime.strptime(g[k].get().strip(), "%H:%M").strftime("%H:%M")
            except ValueError:
                messagebox.showerror("Water", "Use whole numbers for minutes and glasses, and 24-hour time like 07:00.", parent=w)
                return
            for k in ("alarm_sound", "water_sound", "browser_path", "title", "tagline", "footer", "masthead", "masthead_photo"):
                cfg[k] = g[k].get().strip()
            cfg["routine"].sort(key=order)
            write(CFG, cfg)  # the widget reloads this file and re-schedules the wake-ups by itself
            w.destroy()

        def pick_photo():
            p = filedialog.askopenfilename(parent=w, filetypes=[("Pictures", "*.jpg *.jpeg *.png *.bmp *.gif"),
                                                                ("All files", "*.*")])
            if p:
                g["masthead_photo"].set(os.path.normpath(p))
                g["masthead"].set("photo")

        lb.bind("<<ListboxSelect>>", pick)
        field(0, "Time (24h or 08:00-11:00)", v["time"])
        field(1, "Title", v["title"])
        field(2, "Message", v["note"])
        field(3, "Class link", v["link"], btn(w, "Test in Brave", lambda: self.open_link(v["link"].get().strip())))
        field(4, "Sound file", v["sound"], btn(w, "Browse", lambda: browse(v["sound"])))
        fr = tk.Frame(w, bg=BG)
        fr.grid(row=5, column=1, columnspan=3, sticky="w", padx=8, pady=4)
        for d, b in zip(DAYS, dv):
            tk.Checkbutton(fr, text=d, variable=b, bg=BG, fg=FG, selectcolor=BG, activebackground=BG,
                           activeforeground=FG, font=(BODY, 10)).pack(side="left")
        tk.Checkbutton(w, text="Keep ringing until I dismiss it", variable=al, bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, activeforeground=FG, font=(BODY, 10)
                       ).grid(row=6, column=1, columnspan=3, sticky="w", padx=8)
        bar = tk.Frame(w, bg=BG)
        bar.grid(row=7, column=1, columnspan=3, sticky="w", padx=8, pady=6)
        for text, cmd in (("New task", new), ("Delete", delete), ("Play sound", lambda: self.fire(
                {"title": "Sound test", "note": "Preview", "alarm": True, "sound": v["sound"].get().strip()}))):
            btn(bar, text, cmd).pack(side="left", padx=(0, 8))
        tk.Frame(w, bg=FG, height=2).grid(row=8, column=1, columnspan=3, sticky="ew", padx=8, pady=8)
        field(9, "Water every (minutes)", g["water_every_minutes"])
        field(10, "Water goal (glasses)", g["water_goal"])
        field(11, "Water reminders from", g["water_from"])
        field(12, "Water reminders until", g["water_to"])
        field(13, "Default alarm sound", g["alarm_sound"], btn(w, "Browse", lambda: browse(g["alarm_sound"])))
        field(14, "Water sound", g["water_sound"], btn(w, "Browse", lambda: browse(g["water_sound"])))
        field(15, "Brave (blank = auto)", g["browser_path"], btn(w, "Browse", lambda: browse(g["browser_path"], False)))
        field(16, "Heads-up minutes (0 = off)", g["headsup_minutes"])
        mh = tk.Frame(w, bg=BG)
        mh.grid(row=17, column=1, columnspan=3, sticky="w", padx=8, pady=(8, 0))
        tk.Label(mh, text="Header:", bg=BG, fg=DIM, font=(BODY, 10)).pack(side="left")
        for val, txt in (("text", "Text only"), ("photo", "My photo")):
            tk.Radiobutton(mh, text=txt, variable=g["masthead"], value=val, bg=BG, fg=FG, selectcolor=BG,
                           activebackground=BG, activeforeground=FG, font=(BODY, 10)).pack(side="left", padx=6)
        field(18, "Header photo", g["masthead_photo"], btn(w, "Browse", pick_photo))
        field(19, "Title (| = new line)", g["title"])
        field(20, "Tagline", g["tagline"])
        field(21, "Footer note", g["footer"])
        btn(w, "Save", save).grid(row=22, column=1, columnspan=3, sticky="ew", padx=8, pady=10)
        if cfg["routine"]:
            cur[0] = cfg["routine"][0]
            load(cur[0])
        refresh(cur[0])

    def fire(self, it):
        water, link = it.get("water"), it.get("link")
        log("alert: " + it["title"])
        if water and self.n_alerts:
            return
        if not water:
            wake_screen()
        if link:  # small delay so Wi-Fi can reconnect after waking
            self.root.after(5000, lambda: self.open_link(link))
        stop = threading.Event()
        snd = it.get("sound") or self.cfg.get("water_sound" if water else "headsup_sound" if it.get("headsup") else "alarm_sound")
        path = snd and (snd if os.path.isabs(snd) else os.path.join(HERE, "sounds", snd))
        threading.Thread(target=play, args=(stop, bool(it.get("alarm")), path,
                                            self.cfg.get("ring_seconds", 90)), daemon=True).start()
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=FG)
        f = tk.Frame(w, bg=BG)
        f.pack(padx=3, pady=3)
        tk.Label(f, text=it["title"].upper(), bg=BG, fg=FG, font=(HEAD, 38)).pack(padx=48, pady=(26, 4))
        tk.Label(f, text=it.get("note", ""), bg=BG, fg=DIM, font=(BODY, 12), wraplength=440).pack(padx=48)
        row = tk.Frame(f, bg=BG)
        row.pack(pady=24)
        self.n_alerts += 1
        closed = [False]

        def close(add=False):
            if closed[0]:
                return
            closed[0] = True
            stop.set()
            self.n_alerts -= 1
            w.destroy()
            if add:
                self.drink()

        def btn(text, cmd):
            tk.Button(row, text=text, command=cmd, bg=FG, fg=BG, bd=0, relief="flat", font=(HEAD, 15),
                      activebackground=DIM, padx=20, pady=4, cursor="hand2").pack(side="left", padx=8)

        if water:
            btn("I drank  +1", lambda: close(True))
            btn("Later", close)
            w.after(120000, close)
        else:
            if link:
                btn("Open link again", lambda: self.open_link(link))
            btn("I'm up" if it.get("alarm") else "Got it" if it.get("headsup") else "Done", close)
        w.update_idletasks()
        w.geometry("+%d+%d" % ((w.winfo_screenwidth() - w.winfo_reqwidth()) // 2,
                               (w.winfo_screenheight() - w.winfo_reqheight()) // 3))


def q(x):
    return "'" + str(x).replace("'", "''") + "'"  # PowerShell single-quoted string


def run_ps(script):
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                     creationflags=0x08000000)


def msg(text):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(0, text, "Morning Routine", 0x40)
    else:
        print(text)


def launch_target():
    """(program, arguments) that start this widget without a console window."""
    if FROZEN:
        return sys.executable, ""
    return os.path.join(sys.base_prefix, "pythonw.exe"), '"%s"' % os.path.abspath(__file__)


INSTALL_PS = r'''
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setdcvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT
$trigs = @(foreach ($w in $wakes) { $p = $w -split '\|'; New-ScheduledTaskTrigger -Weekly -DaysOfWeek $p[0] -At ([datetime]::ParseExact($p[1], 'HH:mm', $null)) })
if ($trigs.Count -gt 0) {
    $wakeArg = ("$args1 --wake").Trim()
    $action = New-ScheduledTaskAction -Execute $py -Argument $wakeArg -WorkingDirectory $dir
    $set = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances Parallel
    Register-ScheduledTask -TaskName 'MorningRoutineWake' -Action $action -Trigger $trigs -Settings $set -Force | Out-Null
}
if (-not $quiet) {
    $sh = New-Object -ComObject WScript.Shell
    $start = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
    $desk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Morning Routine.lnk'
    foreach ($f in "$start\Startup\MorningRoutine.lnk", "$start\Morning Routine.lnk", $desk) {
        $l = $sh.CreateShortcut($f); $l.TargetPath = $py; $l.Arguments = $args1; $l.WorkingDirectory = $dir; $l.Save()
    }
}
'''

TEST_PS = r'''
$t = (Get-Date).AddMinutes(3)
$cmd = '1..20 | ForEach-Object { [Console]::Beep(880,300); Start-Sleep -Milliseconds 400 }'
$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -Command "' + $cmd + '"')
$set = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'MorningRoutineWakeTest' -Action $a -Trigger (New-ScheduledTaskTrigger -Once -At $t) -Settings $set -Force | Out-Null
'''

UNINSTALL_PS = r'''
Unregister-ScheduledTask -TaskName 'MorningRoutineWake' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'MorningRoutineWakeTest' -Confirm:$false -ErrorAction SilentlyContinue
$start = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
Remove-Item "$start\Startup\MorningRoutine.lnk", "$start\Morning Routine.lnk", (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Morning Routine.lnk') -ErrorAction SilentlyContinue
'''


def install_script(quiet=False):
    cfg, wakes = read(CFG, {}), []
    for i, d in enumerate(DAYS):
        ts = sorted(it["time"] for it in cfg.get("routine", []) if d in (it.get("days") or DAYS))
        if ts:  # wake one minute before the day's first task
            t = datetime.strptime(ts[0], "%H:%M") - timedelta(minutes=1)
            wakes.append(q("%s|%s" % (FULL[i], t.strftime("%H:%M"))))
    prog, args = launch_target()
    head = "$py=%s; $args1=%s; $dir=%s; $quiet=%s; $wakes=@(%s)\n" % (
        q(prog), q(args), q(HERE), "$true" if quiet else "$false", ",".join(wakes))
    return head + INSTALL_PS


def install(quiet=False):
    """Allow wake timers, schedule the wake-up before each day's first task, add the icons."""
    if os.name == "nt":
        run_ps(install_script(quiet))


def test_wake():
    if os.name == "nt":
        run_ps(TEST_PS)
    msg("Wake test set for 3 minutes from now.\n\nPut the laptop to sleep NOW (lid open). It should wake up and beep "
        "for about 10 seconds.\nAfterwards, run  powercfg /lastwake  in PowerShell to see what woke it.")


def uninstall():
    if os.name == "nt":
        run_ps(UNINSTALL_PS)
    msg("Removed the wake-up task and the icons. You can delete this file whenever you like.")


def build_exe():
    """Make MorningRoutine.exe next to this file (needs uv; builds with Python 3.13 for PyInstaller)."""
    tmp = os.path.join(HERE, "build")
    subprocess.run(["uv", "run", "--python", "3.13", "--with", "pyinstaller", "pyinstaller", "--noconfirm",
                    "--onefile", "--noconsole", "--name", "MorningRoutine", "--distpath", HERE, "--workpath", tmp,
                    "--specpath", tmp, os.path.abspath(__file__)])


DEFAULT_CFG = {'browser_path': '',
 'alarm_sound': '',
 'water_sound': '',
 'ring_seconds': 90,
 'headsup_minutes': 10,
 'water_from': '07:00',
 'water_to': '21:00',
 'water_every_minutes': 60,
 'water_goal': 8,
 'routine': [{'time': '06:30',
              'title': 'Wake up',
              'note': 'Up. Lights on. Glass of water.',
              'alarm': True,
              'days': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']},
             {'time': '06:40',
              'title': 'Workout',
              'note': 'Warm-up, push-ups, squats, plank.',
              'alarm': True,
              'link': '',
              'days': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']},
             {'time': '07:15',
              'title': 'Breakfast',
              'note': 'Eat first, then get ready.',
              'days': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']},
             {'time': '08:00',
              'end': '10:00',
              'title': 'Online class',
              'note': 'Joining now. Paste your class link in Settings.',
              'alarm': True,
              'link': '',
              'days': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']},
             {'time': '13:00',
              'end': '15:00',
              'title': 'Study session',
              'note': 'Phone away, one task at a time.',
              'days': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']}]}


PHOTO_PS = r'''
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($src)
if ($img.PropertyIdList -contains 274) {
    switch ($img.GetPropertyItem(274).Value[0]) {
        3 { $img.RotateFlip('Rotate180FlipNone') }
        6 { $img.RotateFlip('Rotate90FlipNone') }
        8 { $img.RotateFlip('Rotate270FlipNone') }
    }
}
$H = [int]($img.Height * $w / $img.Width)
$ch = [Math]::Min($H, $maxh)
$bmp = New-Object System.Drawing.Bitmap $w, $ch
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.DrawImage($img, 0, [int](($ch - $H) / 2), $w, $H)
$bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png)
$img.Dispose(); $bmp.Dispose()
'''


def bootstrap():
    """First run: write the default routine, make the sounds folder, install the wake-up task and icons."""
    os.makedirs(os.path.join(HERE, "sounds"), exist_ok=True)
    if not os.path.exists(CFG):
        write(CFG, DEFAULT_CFG)
    flag, me = os.path.join(HERE, "installed.txt"), (sys.executable if FROZEN else os.path.abspath(__file__))
    if read(flag, None) != me:  # first run, or the app was moved
        install()
        write(flag, me)


if __name__ == "__main__":
    flags = {"--build": build_exe, "--test-wake": test_wake, "--uninstall": uninstall}
    for fl, fn in flags.items():
        if fl in sys.argv:
            fn()
            sys.exit(0)
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", 47653))  # one copy only
    except OSError:
        if "--wake" in sys.argv:  # started by the wake-up task: keep the laptop awake until the alarm
            log("wake task ran")
            keep_awake(True)
            time.sleep(240)
        else:
            print("Already running. Right-click the widget on your desktop, choose Quit, then run again.")
        sys.exit(0)
    if "--wake" in sys.argv:
        log("wake task started the widget")
    bootstrap()
    App()
