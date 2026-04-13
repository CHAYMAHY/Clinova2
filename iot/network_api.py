# -*- coding: utf-8 -*-
import json
import threading
import asyncio
from datetime import datetime
from collections import deque
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import paho.mqtt.client as mqtt

# --- CONFIGURATION ---
MQTT_HOST   = "localhost"
MQTT_PORT   = 1883
MQTT_TOPIC  = "clinova/signes_vitaux"
MAX_HISTORY = 200

# --- MQTT PUBLISHER ---
class MQTTPublisher:
    def __init__(self, host=MQTT_HOST, port=MQTT_PORT):
        self.host = host
        self.port = port
        self.client = None
        self.connected = False

    def connect(self):
        try:
            self.client = mqtt.Client()
            self.client.connect(self.host, self.port)
            self.client.loop_start()
            self.connected = True
            return True
        except Exception as e:
            print(f"[MQTT PUB] Error: {e}")
            self.connected = False
            return False

    def publish(self, topic, data):
        if self.connected and self.client:
            try:
                payload = json.dumps(data)
                self.client.publish(topic, payload)
            except Exception as e:
                print(f"[MQTT PUB] Publish failed: {e}")

# --- FASTAPI SERVER ---
app = FastAPI(title="Clinova API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

patients_cache = {}
historique_cache = deque(maxlen=MAX_HISTORY)
websocket_clients = []
server_loop = None

@app.on_event("startup")
async def startup():
    global server_loop
    server_loop = asyncio.get_event_loop()
    print("[API] Clinova Backend Started")

@app.get("/")
def home():
    return {"status": "Online", "patients": len(patients_cache)}

@app.get("/patients")
def get_patients():
    return list(patients_cache.values())

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    websocket_clients.append(websocket)
    try:
        if patients_cache:
            await websocket.send_text(json.dumps({"type": "init", "patients": list(patients_cache.values())}))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        websocket_clients.remove(websocket)

async def broadcast_data(data):
    payload = json.dumps(data)
    for ws in websocket_clients:
        try: await ws.send_text(payload)
        except: pass

# --- MQTT SUBSCRIBER (Internal for API) ---
def start_subscriber():
    sub_client = mqtt.Client()
    
    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode())
            data["recu_le"] = datetime.now().isoformat()
            pid = str(data.get("id", "?"))
            patients_cache[pid] = data
            historique_cache.appendleft(data)
            
            if server_loop and server_loop.is_running():
                asyncio.run_coroutine_threadsafe(broadcast_data(data), server_loop)
        except Exception as e:
            print(f"[MQTT SUB] Error: {e}")

    sub_client.on_message = on_message
    try:
        sub_client.connect(MQTT_HOST, MQTT_PORT)
        sub_client.subscribe(MQTT_TOPIC)
        sub_client.loop_forever()
    except:
        print("[MQTT SUB] Connection failed")

def run_server_thread():
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

def start_network_services():
    # Start MQTT Subscriber in background
    threading.Thread(target=start_subscriber, daemon=True).start()
    # Start FastAPI in background
    threading.Thread(target=run_server_thread, daemon=True).start()
