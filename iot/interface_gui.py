# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import random
from datetime import datetime
import os

# Import modules
from logic_arduino import ArduinoHandler, save_row, get_name, PATIENTS, DATA_DIR, OPENPYXL_AVAILABLE, load_workbook
from network_api import MQTTPublisher, start_network_services, MQTT_TOPIC

# --- DESIGN SYSTEM ---
class Palette:
    BG_DEEP     = "#0B0F1A"; BG_CARD = "#161D2F"; BG_ACCENT = "#0EA5E9"
    ACCENT      = "#38BDF8"; BORDER = "#2E3A59"
    SUCCESS     = "#22C55E"; WARNING = "#F59E0B"; DANGER = "#EF4444"; INFODARK = "#1E293B"
    TEXT_MAIN   = "#F8FAFC"; TEXT_DIM = "#94A3B8"; TEXT_MUTE = "#475569"; WHITE = "#FFFFFF"

GREEN, YELLOW, RED = Palette.SUCCESS, Palette.WARNING, Palette.DANGER

# --- UI COMPONENTS ---
class PulseRing(tk.Canvas):
    def __init__(self, master, color=GREEN, size=18, **kw):
        super().__init__(master, width=size, height=size, bg=Palette.BG_CARD, highlightthickness=0, **kw)
        self.color, self.size, self._r, self._dir, self._run = color, size, 0, 1, True
        self._animate()
    def _animate(self):
        if not self._run: return
        self.delete("all")
        c, r = self.size/2, self._r
        for i in range(2,0,-1): self.create_oval(c-r-i*2,c-r-i*2,c+r+i*2,c+r+i*2,outline=self.color,width=1)
        self.create_oval(c-r,c-r,c+r,c+r,fill=self.color,outline="")
        mx = self.size*0.4
        self._r += self._dir*0.4
        if self._r>=mx: self._dir=-1
        if self._r<=mx*0.3: self._dir=1
        self.after(50, self._animate)

class TerminalCard(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=Palette.BG_CARD, padx=15, pady=15, **kw)
        tk.Label(self, text="TERMINAL SÉRIE (LOGS)", fg=Palette.TEXT_MUTE, bg=Palette.BG_CARD, font=("Inter", 8, "bold")).pack(anchor="w", pady=(0,10))
        t_f = tk.Frame(self, bg=Palette.BG_CARD)
        t_f.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(t_f, columns=("T", "D", "M"), show="headings", height=6)
        self.tree.heading("T", text="HEURE"); self.tree.column("T", width=80, anchor="center")
        self.tree.heading("D", text="DIR"); self.tree.column("D", width=50, anchor="center")
        self.tree.heading("M", text="MESSAGE"); self.tree.column("M", width=300, anchor="w")
        sb = tk.Scrollbar(t_f, orient=tk.VERTICAL, command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.tag_configure("IN", foreground=Palette.ACCENT)
        self.tree.tag_configure("OUT", foreground=Palette.WARNING)

    def log(self, direction, message):
        t = datetime.now().strftime("%H:%M:%S")
        tag = direction
        if "ERROR" in message.upper(): tag = "ERR"
        self.tree.insert("", 0, values=(t, direction, message), tags=(tag,))
        if len(self.tree.get_children()) > 100: self.tree.delete(self.tree.get_children()[-1])
        self.tree.see(self.tree.get_children()[0])

class TrendGraph(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, bg=Palette.BG_DEEP, highlightthickness=0, **kw)
        self._data = []
        self._mode = 0
        self.bind("<Configure>", lambda e: self.draw())

    def set_mode(self, mode):
        self._mode = mode
        self.draw()

    def set_data(self, data):
        self._data = sorted(data, key=lambda x: x[0])
        if len(self._data) > 10: self._data = self._data[-10:]
        self.draw()

    def add_point_raw(self, t_obj, s, t, sys, dia):
        self._data.append((t_obj, s, t, sys, dia))
        if len(self._data) > 10: self._data.pop(0)
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60 or not self._data: 
            self.create_text(w/2, h/2, text="En attente de données...", fill=Palette.TEXT_MUTE)
            return
        padding_l, padding_r, padding_t, padding_b = 50, 30, 40, 60
        gw, gh = w - padding_l - padding_r, h - padding_t - padding_b
        ranges = {0: [70, 100, 5, "%"], 1: [35, 42, 1, "°C"], 2: [4, 20, 2, ""]}
        vmin, vmax, vstep, vunit = ranges[self._mode]
        for v in range(vmin, vmax + 1, vstep):
            y = h - padding_b - ((v - vmin) / (vmax - vmin) * gh)
            self.create_line(padding_l, y, w - padding_r, y, fill="#1E293B")
            self.create_text(padding_l - 10, y, text=f"{v}{vunit}", fill=Palette.TEXT_DIM, font=("Inter", 7), anchor="e")
        n_pts = len(self._data)
        dx = gw / (n_pts - 1) if n_pts > 1 else gw
        def get_x(index): return padding_l + (index * dx)
        def get_y(val):
            ratio = (val - vmin) / (vmax - vmin)
            return h - padding_b - (max(0, min(1, ratio)) * gh)
        pts_primary, pts_secondary = [], []
        color_primary = Palette.ACCENT
        color_secondary = Palette.DANGER
        title = ["SATURATION OXYGÈNE (SpO2)", "TEMPÉRATURE CORPORELLE", "PRESSION ARTÉRIELLE (SYS/DIA)"][self._mode]
        if self._mode == 1: color_primary = Palette.WARNING
        for i, entry in enumerate(self._data):
            t_obj = entry[0]; x = get_x(i)
            self.create_line(x, padding_t, x, h - padding_b, fill="#1E293B", dash=(1, 2))
            self.create_text(x, h - padding_b + 10, text=t_obj.strftime("%H:%M"), fill=Palette.TEXT_DIM, font=("Inter", 8), anchor="n")
            if self._mode == 0:
                val = entry[1]; y = get_y(val); pts_primary += [x, y]
                self.create_oval(x-4, y-4, x+4, y+4, fill=color_primary, outline=Palette.WHITE); self.create_text(x, y-12, text=f"{val}%", fill=Palette.WHITE, font=("Inter", 7, "bold"))
            elif self._mode == 1:
                val = entry[2]; y = get_y(val); pts_primary += [x, y]
                self.create_oval(x-4, y-4, x+4, y+4, fill=color_primary, outline=Palette.WHITE); self.create_text(x, y-12, text=f"{val}°C", fill=Palette.WHITE, font=("Inter", 7, "bold"))
            elif self._mode == 2:
                v_sys, v_dia = entry[3], entry[4]; y_sys, y_dia = get_y(v_sys), get_y(v_dia)
                pts_primary += [x, y_sys]; pts_secondary += [x, y_dia]
                self.create_oval(x-3, y_sys-3, x+3, y_sys+3, fill=color_primary, outline=Palette.WHITE); self.create_text(x, y_sys-10, text=str(v_sys), fill=Palette.WHITE, font=("Inter", 7, "bold"))
                self.create_oval(x-3, y_dia-3, x+3, y_dia+3, fill="#F472B6", outline=Palette.WHITE); self.create_text(x, y_dia+10, text=str(v_dia), fill="#F472B6", font=("Inter", 7, "bold"))
        if n_pts > 1:
            self.create_line(*pts_primary, fill=color_primary, width=3, smooth=True)
            if self._mode == 2: self.create_line(*pts_secondary, fill="#F472B6", width=2, smooth=True, dash=(4,2))
        self.create_text(w/2, 20, text=title, fill=Palette.TEXT_MAIN, font=("Inter", 11, "bold"))

class RadialGauge(tk.Canvas):
    def __init__(self, master, label="", unit="", minv=0, maxv=100, warn=70, crit=40, high_warn=False, size=150, **kw):
        super().__init__(master, width=size, height=size, bg=Palette.BG_CARD, highlightthickness=0, **kw)
        self.l, self.u, self.minv, self.maxv, self.warn, self.crit, self.hw, self.s = label, unit, minv, maxv, warn, crit, high_warn, size
        self._v, self._d = minv, float(minv); self._draw()
    def set_value(self, v): self._v = float(v); self._anim()
    def _anim(self):
        diff = self._v - self._d
        if abs(diff) < 0.1: self._d = self._v; self._draw(); return
        self._d += diff*0.15; self._draw(); self.after(20, self._anim)
    def _draw(self):
        s, c, p = self.s, self.s/2, self.s*0.12; self.delete("all")
        color = GREEN
        if self.hw: color = RED if self._d >= self.crit else (YELLOW if self._d >= self.warn else GREEN)
        else: color = RED if self._d <= self.crit else (YELLOW if self._d <= self.warn else GREEN)
        self.create_arc(p,p,s-p,s-p, start=225, extent=-270, style=tk.ARC, outline="#1E293B", width=12)
        ratio = (self._d - self.minv)/(self.maxv - self.minv)
        self.create_arc(p,p,s-p,s-p, start=225, extent=-ratio*270, style=tk.ARC, outline=color, width=12)
        self.create_text(c, c-8, text=str(int(self._d)), fill=color, font=("Inter", int(s*0.22), "bold"))
        self.create_text(c, c+18, text=self.u, fill=Palette.TEXT_DIM, font=("Inter", int(s*0.08), "bold"))
        self.create_text(c, s-10, text=self.l, fill=Palette.TEXT_MUTE, font=("Inter", int(s*0.1), "bold"))

# --- MAIN APP ---
class ClinovaApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Clinova Monitoring Suite (Unified Edition)")
        self.geometry("1500x900"); self.configure(bg=Palette.BG_DEEP)
        
        self._arduino = None
        self._demo, self._run = False, False
        self._port_var, self._baud_var = tk.StringVar(value="COM5"), tk.StringVar(value="9600")
        self._search_var = tk.StringVar(); self._active_filter = None
        
        self._build_ui(); self._update_clock()
        
        # Init MQTT and Network Services
        self._pub = MQTTPublisher()
        if self._pub.connect():
            self._term.log("SYS", "MQTT Publisher ready.")
        start_network_services()
        self._term.log("SYS", "Network Services (API & MQTT Sub) started.")

    def _build_header(self):
        h = tk.Frame(self, bg=Palette.BG_DEEP, height=60); h.pack(fill=tk.X); h.pack_propagate(False)
        tk.Label(h, text="✧ CLINOVA MONITORING SUITE", fg=Palette.ACCENT, bg=Palette.BG_DEEP, font=("Inter", 16, "bold")).pack(side=tk.LEFT, padx=30)
        self._clock = tk.Label(h, text="", fg=Palette.WHITE, bg=Palette.BG_DEEP, font=("Inter", 14, "bold")); self._clock.pack(side=tk.RIGHT, padx=30)
        tk.Frame(self, bg=Palette.BORDER, height=1).pack(fill=tk.X)

    def _update_clock(self):
        self._clock.config(text=datetime.now().strftime("%H:%M:%S")); self.after(1000, self._update_clock)

    def _build_ui(self):
        self._build_header()
        cbar = tk.Frame(self, bg=Palette.INFODARK, height=60, padx=30); cbar.pack(fill=tk.X); cbar.pack_propagate(False)
        tk.Label(cbar, text="PORT:", fg=Palette.WHITE, bg=Palette.INFODARK, font=("Inter", 9, "bold")).pack(side=tk.LEFT)
        tk.Entry(cbar, textvariable=self._port_var, width=8, bg=Palette.BG_DEEP, fg=Palette.ACCENT, font=("Consolas", 10), relief=tk.FLAT).pack(side=tk.LEFT, padx=10)
        self._cbtn = self._btn(cbar, "DÉMARRER SÉRIE", self._toggle_serial, GREEN, Palette.BG_DEEP); self._cbtn.pack(side=tk.LEFT, padx=5)
        self._dbtn = self._btn(cbar, "▶ LANCER MODE DÉMO", self._toggle_demo, Palette.ACCENT, Palette.BG_DEEP); self._dbtn.pack(side=tk.LEFT, padx=20)
        
        main = tk.Frame(self, bg=Palette.BG_DEEP, padx=30, pady=20); main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=2); main.columnconfigure(1, weight=3)
        left = tk.Frame(main, bg=Palette.BG_DEEP); left.grid(row=0, column=0, sticky="nsew", padx=(0,15))
        gc = self._card(left, "MESURES EN DIRECT"); gc.pack(fill=tk.X, pady=(0,15)); gf = tk.Frame(gc, bg=Palette.BG_CARD); gf.pack(fill=tk.X)
        self._g_spo2 = RadialGauge(gf, "SpO2 (%)", "%", warn=94, size=160); self._g_spo2.pack(side=tk.LEFT, padx=15)
        self._g_temp = RadialGauge(gf, "Temp. Corporelle", "°C", minv=35, maxv=42, warn=38, crit=39, high_warn=True, size=160); self._g_temp.pack(side=tk.LEFT, padx=15)
        ec = self._card(left, "TENDANCES MÉDICALES"); ec.pack(fill=tk.BOTH, expand=True)
        t_nav = tk.Frame(ec, bg=Palette.BG_CARD); t_nav.pack(fill=tk.X, pady=(0,10))
        self._btn(t_nav, "SpO2 (%)", lambda: self._graph.set_mode(0), Palette.WHITE, Palette.BG_ACCENT).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
        self._btn(t_nav, "TEMP. (°C)", lambda: self._graph.set_mode(1), Palette.WHITE, Palette.INFODARK).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
        self._btn(t_nav, "PRESSION ART.", lambda: self._graph.set_mode(2), Palette.WHITE, Palette.INFODARK).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
        self._graph = TrendGraph(ec, height=250); self._graph.pack(fill=tk.BOTH, expand=True)
        
        rp = tk.Frame(main, bg=Palette.BG_DEEP); rp.grid(row=0, column=1, sticky="nsew"); rp.columnconfigure(0, weight=1); rp.columnconfigure(1, weight=1)
        lcard = self._card(rp, "FLUX TEMPS RÉEL (GLOBAL)"); lcard.grid(row=0, column=0, sticky="nsew", padx=(0,10)); self.cols = ("PID", "Nom", "SpO2", "Temp.", "Pres. Art.", "État", "Heure")
        t_lf = tk.Frame(lcard, bg=Palette.BG_CARD); t_lf.pack(fill=tk.BOTH, expand=True)
        self._tree_live = ttk.Treeview(t_lf, columns=self.cols, show="headings")
        for c in self.cols: self._tree_live.heading(c, text=c); self._tree_live.column(c, width=60 if c!="Nom" else 100, anchor="center")
        lsb = tk.Scrollbar(t_lf, orient=tk.VERTICAL, command=self._tree_live.yview); self._tree_live.configure(yscrollcommand=lsb.set)
        self._tree_live.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); lsb.pack(side=tk.RIGHT, fill=tk.Y)

        hcard = self._card(rp, "HISTORIQUE PATIENT (EXCEL)"); hcard.grid(row=0, column=1, sticky="nsew")
        fbar = tk.Frame(hcard, bg=Palette.BG_CARD); fbar.pack(fill=tk.X, pady=(0,10))
        tk.Label(fbar, text="Filtrer ID/Nom:", fg=Palette.TEXT_DIM, bg=Palette.BG_CARD, font=("Inter", 8, "bold")).pack(side=tk.LEFT)
        tk.Entry(fbar, textvariable=self._search_var, bg=Palette.BG_DEEP, fg=Palette.WHITE, relief=tk.FLAT, font=("Inter", 8), width=10).pack(side=tk.LEFT, padx=5)
        self._btn(fbar, "FILTRER", self._apply_filter, Palette.WHITE, Palette.BG_ACCENT).pack(side=tk.LEFT, padx=1)
        self._btn(fbar, "RESET", self._clear_filter, Palette.WHITE, Palette.INFODARK).pack(side=tk.LEFT, padx=1)
        t_hf = tk.Frame(hcard, bg=Palette.BG_CARD); t_hf.pack(fill=tk.BOTH, expand=True)
        self._tree_hist = ttk.Treeview(t_hf, columns=self.cols, show="headings")
        for c in self.cols: self._tree_hist.heading(c, text=c); self._tree_hist.column(c, width=60 if c!="Nom" else 100, anchor="center")
        hsb = tk.Scrollbar(t_hf, orient=tk.VERTICAL, command=self._tree_hist.yview); self._tree_hist.configure(yscrollcommand=hsb.set)
        self._tree_hist.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); hsb.pack(side=tk.RIGHT, fill=tk.Y)
        
        self._term = TerminalCard(rp); self._term.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(15,0))
        
        s = ttk.Style(); s.theme_use("clam")
        s.configure("Treeview", background=Palette.BG_CARD, foreground=Palette.WHITE, fieldbackground=Palette.BG_CARD, rowheight=28, borderwidth=0)
        s.configure("Treeview.Heading", background=Palette.INFODARK, foreground=Palette.WHITE, font=("Inter", 8, "bold"), borderwidth=0)
        for t in [self._tree_live, self._tree_hist, self._term.tree]:
            t.tag_configure("Urgent", background="#3b0000"); t.tag_configure("Normal", foreground=GREEN); t.tag_configure("Grave",  foreground=YELLOW)
        self._term.tree.tag_configure("ERR", foreground=Palette.DANGER)

    def _card(self, p, title):
        c = tk.Frame(p, bg=Palette.BG_CARD, padx=20, pady=20)
        tk.Label(c, text=title, fg=Palette.TEXT_MUTE, bg=Palette.BG_CARD, font=("Inter", 8, "bold")).pack(anchor="w", pady=(0,15)); return c
    def _btn(self, p, text, cmd, fg, bg):
        return tk.Button(p, text=text, command=cmd, fg=fg, bg=bg, relief=tk.FLAT, font=("Inter", 9, "bold"), padx=15, pady=8, cursor="hand2")

    def _toggle_serial(self):
        if self._run: 
            self._run = False
            if self._arduino: self._arduino.stop()
            self._cbtn.config(text="DÉMARRER SÉRIE", fg=GREEN)
            self._term.log("SYS", "Déconnexion série.")
        else:
            p = self._port_var.get().strip()
            b = int(self._baud_var.get())
            self._term.log("SYS", f"Connexion à {p} ({b} baud)...")
            self._arduino = ArduinoHandler(p, b, self._term.log, self._process)
            if self._arduino.start():
                self._run = True; self._cbtn.config(text="STOP", fg=RED)
                self._term.log("SYS", "Connecté avec succès.")
            else:
                messagebox.showerror("Erreur de Connexion", f"Impossible d'ouvrir {p}")

    def _toggle_demo(self):
        if self._demo: self._demo = False; self._dbtn.config(text="▶ LANCER MODE DÉMO", fg=Palette.ACCENT)
        else:
            self._demo = True; self._dbtn.config(text="■ ARRÊTER LA DÉMO", fg=RED)
            threading.Thread(target=self._demo_loop, daemon=True).start()

    def _demo_loop(self):
        pids = list(PATIENTS.keys())
        while self._demo:
            p = random.choice(pids); sp = random.randint(89, 100); te = round(random.uniform(36.5, 39.8), 1); sy = random.randint(10, 17); di = random.randint(6, 11)
            self._process(p, str(sp), str(te), f"{sy}/{di}", "0"); time.sleep(random.uniform(1.2, 2.5))

    def _process(self, pid, spo2, temp, ta, flags):
        name = get_name(pid)
        etape = save_row(pid, name, spo2, temp, ta, flags)
        
        # Publish to MQTT
        self._pub.publish(MQTT_TOPIC, {
            "id": pid, "nom": name, "spo2": float(spo2), "temp": float(temp),
            "pression": ta, "etat": etape, "timestamp": datetime.now().isoformat()
        })

        self.after(0, lambda: self._update_ui(pid, name, spo2, temp, ta, etape))

    def _apply_filter(self):
        val = self._search_var.get().strip().lower(); self._active_filter = val if val else None
        for item in self._tree_hist.get_children(): self._tree_hist.delete(item)
        unique_history = {}
        matching_files = []
        for root, dirs, files in os.walk(DATA_DIR):
            for f in files:
                if f.endswith(".xlsx") and val in f.lower():
                    matching_files.append(os.path.join(root, f))
        
        for fpath in matching_files:
            try:
                wb = load_workbook(fpath, data_only=True); ws = wb.active
                for row in list(ws.iter_rows(min_row=2, values_only=True)):
                    if not row or not any(row): continue
                    raw_dt_str = str(row[0])
                    pid_v, name_v, etape_v = str(row[1]), str(row[2]), str(row[3])
                    spo2_v, temp_v, ta_v = str(row[4]), str(row[6]), str(row[8])
                    if raw_dt_str not in unique_history:
                        dt_obj = datetime.strptime(raw_dt_str, "%Y-%m-%d %H:%M:%S")
                        sys_v = dia_v = 0.0
                        try:
                            if "/" in ta_v:
                                sp = ta_v.split("/")
                                sys_v, dia_v = float(sp[0]), float(sp[1])
                            else: sys_v = float(ta_v); dia_v = sys_v - 4.0
                        except: pass
                        unique_history[raw_dt_str] = (pid_v, name_v, float(spo2_v), float(temp_v), sys_v, dia_v, etape_v, dt_obj, ta_v)
            except: pass
        sorted_records = sorted(unique_history.values(), key=lambda x: x[7])
        graph_data = []
        for r in sorted_records:
            pid_v, name_v, spo_v, tmp_v, sys_v, dia_v, etape_v, dt_obj, ta_v = r
            time_v = dt_obj.strftime("%H:%M")
            self._tree_hist.insert("", tk.END, values=(pid_v, name_v, f"{spo_v}%", f"{tmp_v}°", ta_v, etape_v, time_v), tags=(etape_v,))
            graph_data.append((dt_obj, spo_v, tmp_v, sys_v, dia_v))
        self._graph.set_data(graph_data)

    def _clear_filter(self):
        self._search_var.set(""); self._active_filter = None
        for item in self._tree_hist.get_children(): self._tree_hist.delete(item)
        self._graph.set_data([])

    def _update_ui(self, pid, name, spo2, temp, ta, etape):
        self._g_spo2.set_value(spo2); self._g_temp.set_value(temp); now = datetime.now().strftime("%H:%M:%S")
        self._tree_live.insert("", 0, values=(pid, name, f"{spo2}%", f"{temp}°", ta, etape, now), tags=(etape,))
        if len(self._tree_live.get_children()) > 50: self._tree_live.delete(self._tree_live.get_children()[-1])
        if self._demo: self._term.log("IN", f"DEMO: {pid}, {spo2}, {temp}, {ta}")

if __name__ == "__main__":
    app = ClinovaApp(); app.mainloop()
