#!/usr/bin/env python3
"""Publica no HA a serie horaria de altura do mar (Open-Meteo Marine, gratuita, sem chave) como sensor.mare_serie.

A posicao vem da zona "home" do proprio HA e e arredondada a 0,1 grau (~10 km) antes de sair da rede.
Uso: HA_TOKEN no ambiente (ou em /opt/automacao/.env). Rodado de hora em hora por mare-fetch.timer.
"""
import calendar
import json
import os
import sys
import time
import urllib.request

HA = os.environ.get("HA_URL", "http://localhost:8123")


def token():
    t = os.environ.get("HA_TOKEN")
    if t:
        return t
    for linha in open("/opt/automacao/.env", encoding="utf-8"):
        if linha.startswith("HA_TOKEN="):
            return linha.split("=", 1)[1].strip().strip('"')
    sys.exit("sem HA_TOKEN")


def ha(caminho, dados=None):
    req = urllib.request.Request(HA + caminho, headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
                                 data=None if dados is None else json.dumps(dados).encode())
    return json.load(urllib.request.urlopen(req, timeout=20))


def main():
    c = ha("/api/config")
    la, lo = round(c["latitude"], 1), round(c["longitude"], 1)
    url = ("https://marine-api.open-meteo.com/v1/marine?latitude=%s&longitude=%s&hourly=sea_level_height_msl"
           "&past_days=1&forecast_days=3&timezone=auto" % (la, lo))
    d = json.load(urllib.request.urlopen(url, timeout=30))
    h, off = d["hourly"], d.get("utc_offset_seconds", 0)
    # horarios locais "AAAA-MM-DDTHH:MM" -> epoch (UTC), para o HA nao depender do fuso do sistema
    epoch = [calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M")) - off for t in h["time"]]
    ha("/api/states/sensor.mare_serie", {"state": int(time.time()), "attributes": {
        "friendly_name": "Mare serie", "epoch": epoch, "sea_level_height_msl": h["sea_level_height_msl"]}})


if __name__ == "__main__":
    main()
