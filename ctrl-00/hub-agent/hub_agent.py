#!/usr/bin/env python3
"""Hub agent: publishes the Orange Pi's own health to Home Assistant and runs three fixed maintenance commands.

Why: the wall panel must be able to see and restart the hub when the Pi's own 3.5" screen is not attached.

Publishes (REST, every 10 s) sensor.hub_temperatura, hub_carga, hub_ram, hub_disco, hub_ligado, hub_rede and
hub_pulso (a counter the wall panel uses to notice when this agent stops).
Commands arrive as presses of three input_button helpers (hub_pi.yaml). Only these fixed actions exist, there is
no way to pass a command or an argument through Home Assistant:
  input_button.hub_reiniciar_tela -> restart lcd35-panel.service
  input_button.hub_reiniciar_pi   -> reboot
  input_button.hub_desligar_pi    -> power off
A press only counts when it is fresh (< 20 s old) and was not already there when the agent started, so a reboot
never replays an old press.
Pure standard library; runs as root under systemd with a read-only filesystem (see hub-agent.service).
"""
import glob, json, os, shutil, socket, subprocess, sys, time, urllib.request
from datetime import datetime, timezone

HA_URL = "http://127.0.0.1:8123"
ENV_FILE = "/opt/automacao/.env"
PUBLISH_EVERY, POLL_EVERY, FRESH_S = 10, 2, 20
ACTIONS = {
    "input_button.hub_reiniciar_tela": ["systemctl", "restart", "lcd35-panel.service"],
    "input_button.hub_reiniciar_pi": ["systemctl", "reboot"],
    "input_button.hub_desligar_pi": ["systemctl", "poweroff"],
}


def log(msg): print(msg, flush=True)


def token():
    try:
        for line in open(ENV_FILE):
            if line.startswith("HA_TOKEN="): return line.split("=", 1)[1].strip()
    except OSError: pass
    return None


def ha(path, data=None, tok=None):
    req = urllib.request.Request(HA_URL + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"null")


def sh(cmd, timeout=5):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception: return ""


def cpu_temp():
    temps = []
    for f in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try: temps.append(int(open(f).read()) / 1000)
        except (OSError, ValueError): pass
    return round(max(temps), 1) if temps else None


def ram_pct():
    m = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1); m[k] = int(v.split()[0])
    return round(100 * (1 - m["MemAvailable"] / m["MemTotal"]), 1)


def network():
    ssid = next((l.split(":", 1)[1] for l in sh(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"]).splitlines() if l.startswith("yes:")), "")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("192.0.2.1", 9)); ip = s.getsockname()[0]; s.close()
    except OSError: ip = "?"
    return f"{ssid}  ·  {ip}" if ssid else ip


def snapshot(pulse):
    du = shutil.disk_usage("/")
    load = float(open("/proc/loadavg").read().split()[0])
    up = float(open("/proc/uptime").read().split()[0])
    # name -> (state, unit, icon, friendly name)
    return {
        "hub_temperatura": (cpu_temp(), "°C", "mdi:thermometer", "Hub temperatura"),
        "hub_carga": (round(load, 2), None, "mdi:gauge", "Hub carga"),
        "hub_ram": (ram_pct(), "%", "mdi:memory", "Hub memória"),
        "hub_disco": (round(100 * du.used / du.total, 1), "%", "mdi:harddisk", "Hub disco"),
        "hub_ligado": (int(up), "s", "mdi:timer-outline", "Hub ligado há"),
        "hub_rede": (network(), None, "mdi:wifi", "Hub rede"),
        "hub_pulso": (pulse, None, "mdi:heart-pulse", "Hub pulso do agente"),
    }


def publish(tok, pulse):
    for name, (state, unit, icon, label) in snapshot(pulse).items():
        if state is None: continue
        attrs = {"friendly_name": label, "icon": icon}
        if unit: attrs["unit_of_measurement"] = unit
        ha(f"/api/states/sensor.{name}", {"state": str(state), "attributes": attrs}, tok)


def pressed_at(tok, eid):
    """Timestamp of the last press of an input_button, or None if never pressed."""
    state = ha(f"/api/states/{eid}", tok=tok)["state"]
    if state in ("unknown", "unavailable"): return None
    return datetime.fromisoformat(state.replace("Z", "+00:00"))


def main():
    last, baseline, pulse, next_pub = {}, False, 0, 0.0
    while True:
        tok = token()
        if not tok:
            log("no HA token"); time.sleep(10); continue
        try:
            for eid in ACTIONS:
                seen = pressed_at(tok, eid)
                if baseline and seen and seen != last.get(eid):
                    age = (datetime.now(timezone.utc) - seen).total_seconds()
                    if age < FRESH_S:
                        log(f"{eid} pressed -> {' '.join(ACTIONS[eid])}")
                        publish(tok, pulse)
                        subprocess.Popen(ACTIONS[eid])
                last[eid] = seen
            baseline = True
            if time.time() >= next_pub:
                pulse = (pulse + 1) % 100000
                publish(tok, pulse); next_pub = time.time() + PUBLISH_EVERY
        except Exception as e:
            log(f"error: {e}")
        time.sleep(POLL_EVERY)


if __name__ == "__main__":
    sys.exit(main())
