#!/usr/bin/env python3
"""Segue os aparelhos LocalThings pelo MAC: se o roteador trocar o IP de um deles, o Home Assistant
e reconfigurado para o endereco novo, sem reinicio e sem reserva de DHCP.

Roda no hub por timer (root: le o registro do HA). Valida antes de gravar: quem confirma o endereco
novo e o proprio fluxo "reconfigurar" da integracao, que sonda o aparelho.
"""
import json
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor

RAIZ = "/opt/automacao"
ENTRADAS = f"{RAIZ}/homeassistant/.storage/core.config_entries"
API = "http://localhost:8123/api/config/config_entries/flow"


def token():
    with open(f"{RAIZ}/.env", encoding="utf-8") as f:
        for linha in f:
            if linha.startswith("HA_TOKEN="):
                return linha.split("=", 1)[1].strip().strip('"')
    raise SystemExit("HA_TOKEN ausente")


def post(url, corpo, chave):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(),
                                 headers={"Authorization": "Bearer " + chave, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pinga(ip):
    return subprocess.run(["ping", "-c1", "-W1", ip], capture_output=True).returncode == 0


def vizinhos():
    """{mac: ip} depois de tocar toda a /24 da interface padrao."""
    rota = subprocess.check_output(["ip", "-4", "route", "show", "default"], text=True)
    dev = re.search(r"dev (\S+)", rota).group(1)
    meu = re.search(r"inet (\d+\.\d+\.\d+)\.\d+/", subprocess.check_output(["ip", "-4", "addr", "show", dev], text=True)).group(1)
    with ThreadPoolExecutor(64) as p:
        list(p.map(pinga, (f"{meu}.{i}" for i in range(1, 255))))
    achados = {}
    for linha in subprocess.check_output(["ip", "neigh", "show", "dev", dev], text=True).splitlines():
        m = re.match(r"(\d+\.\d+\.\d+\.\d+) lladdr ([0-9a-f:]{17})(?!.*FAILED)", linha)
        if m:
            achados[m.group(2)] = m.group(1)
    return achados


def main():
    with open(ENTRADAS, encoding="utf-8") as f:
        entradas = [e for e in json.load(f)["data"]["entries"]
                    if e["domain"] == "localthings" and e["data"].get("mac") and not e.get("disabled_by")]
    if not entradas:
        return
    rede, chave = vizinhos(), None
    for e in entradas:
        mac = e["data"]["mac"].lower().replace("-", ":")
        atual, novo = e["data"].get("host"), rede.get(mac)
        if not novo or novo == atual or not pinga(novo):
            continue
        chave = chave or token()
        fluxo = post(API, {"handler": "localthings", "entry_id": e["entry_id"]}, chave)
        fim = post(f"{API}/{fluxo['flow_id']}", {"host": novo}, chave)
        print(f"{e['title']}: {atual} -> {novo}: {fim.get('reason') or fim.get('errors') or fim.get('type')}")


if __name__ == "__main__":
    main()
