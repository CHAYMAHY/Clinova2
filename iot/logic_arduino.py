# -*- coding: utf-8 -*-
import os
import time
from datetime import datetime
import threading

# --- Dependencies ---
try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

try:
    from openpyxl import Workbook, load_workbook
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

# --- CONFIGURATION ---
import sys
if getattr(sys, 'frozen', False):
    # If running as a bundled executable
    APP_DIR = os.path.dirname(sys.executable)
else:
    # If running as a normal script
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(APP_DIR, "data")
FILE = os.path.join(DATA_DIR, "patients_data.xlsx")
PATIENTS_DIR = os.path.join(DATA_DIR, "patients")

# Ensure directories exist
os.makedirs(PATIENTS_DIR, exist_ok=True)

PATIENTS = {
    "001": "Ali Ben Salah", "002": "Fatma Trabelsi", "003": "Mohamed Gharbi",
    "004": "Lina Mansouri", "005": "Youssef Hamdi", "006": "Nour Sfar",
    "007": "Karim Belhadj", "008": "Rania Bousaada", "009": "Amine Khelifi", 
    "010": "Sonia Maaloul", "011": "Tarek Gharsalli", "012": "Mariem Abidi",
    "013": "Bilel Rezgui", "014": "Hana Ferchichi", "015": "Khaled Nasri",
    "016": "Wassim Dridi", "017": "Ines Laabidi", "018": "Oussama Mejri",
    "019": "Donia Zaied", "020": "Seifeddine Brahmi", "021": "Amira Chaker",
    "022": "Zied Boukthir", "023": "Salma Jendoubi", "123": "Sami Bouazizi",
}

def get_name(pid):
    return PATIENTS.get(pid, f"Patient#{pid}")

# --- MEDICAL LOGIC ---
def note_spo2(v):
    v = float(v)
    if v >= 100: return 10.0
    if v >= 95: return 8.0 + (v - 95.0) * 0.4
    if v >= 90: return 4.0 + (v - 90.0) * 0.8
    return max(0, v / 22.5)

def note_temp(v):
    v = float(v)
    diff = abs(v - 36.8)
    if diff < 0.2: return 10.0
    score = 10.0 - (diff * 2.5)
    return max(0, score)

def note_ta(v):
    try:
        sys_val = float(v.split("/")[0]) if "/" in v else float(v)
        diff = abs(sys_val - 12.0)
        score = 10.0 - (diff * 1.5)
        return max(0, score)
    except: return 0.0

def get_etape(spo2, temp, ta):
    s, t = float(spo2), float(temp)
    try: sys_val, dia_val = map(float, ta.split("/"))
    except: sys_val = dia_val = 0
    if s < 90 or t > 39 or sys_val > 16 or dia_val > 10: return "Urgent"
    if s < 94 or t > 38 or sys_val > 14 or dia_val > 9: return "Grave"
    return "Normal"

def save_row(pid, name, spo2, temp, ta, flags):
    if not OPENPYXL_AVAILABLE: return get_etape(spo2, temp, ta)
    now_dt = datetime.now()
    date_str, now_str = now_dt.strftime("%Y-%m-%d"), now_dt.strftime("%Y-%m-%d %H:%M:%S")
    etape = get_etape(spo2, temp, ta)
    
    daily_file = os.path.join(DATA_DIR, f"patients_data_{date_str}.xlsx")
    patient_file = os.path.join(PATIENTS_DIR, f"{pid}_{name.replace(' ', '_')}.xlsx")
    row = [now_str, pid, name, etape, spo2, f"{note_spo2(spo2)}/10", temp, f"{note_temp(temp)}/10", ta, f"{note_ta(ta)}/10", flags]
    headers = ["Date","ID","Nom","Etape","SpO2 (%)","Note SpO2","Température (°C)","Note Temp","Pression Art.","Note Pression Art.","Flags"]

    for fpath in [daily_file, patient_file, FILE]:
        try:
            if os.path.exists(fpath):
                wb = load_workbook(fpath); ws = wb.active
            else:
                wb = Workbook(); ws = wb.active; ws.title = "Data"; ws.append(headers)
            ws.append(row); wb.save(fpath)
        except: pass
    return etape

# --- ARDUINO SERIAL HANDLER ---
class ArduinoHandler:
    def __init__(self, port, baud, log_callback, process_callback):
        self.port = port
        self.baud = baud
        self.log_callback = log_callback
        self.process_callback = process_callback
        self._serial = None
        self._run = False

    def start(self):
        if not SERIAL_AVAILABLE:
            self.log_callback("ERR", "pyserial non installé.")
            return False
        try:
            self._serial = serial.Serial(self.port, self.baud, timeout=1)
            self._run = True
            threading.Thread(target=self._loop, daemon=True).start()
            return True
        except Exception as e:
            self.log_callback("ERR", str(e))
            return False

    def stop(self):
        self._run = False
        if self._serial:
            self._serial.close()

    def _loop(self):
        while self._run:
            try:
                line = self._serial.readline().decode("utf-8", errors="ignore").strip()
                if not line: continue
                self.log_callback("IN", line)
                if line.startswith("GET_NAME:"):
                    pid = line.split(":", 1)[1].strip(); name = get_name(pid)
                    msg = f"NAME:{name}\n"; self._serial.write(msg.encode())
                    self.log_callback("OUT", msg.strip())
                elif line.startswith("SEND,"):
                    p = line.split(","); self.process_callback(*p[1:6])
            except: break
