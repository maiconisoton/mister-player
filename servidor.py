#!/usr/bin/env python3
"""Mister Player: servidor local simples, sem login e sem baixar música.
Serve o index.html e faz a busca no YouTube a partir do próprio PC."""
import json, os, random, re, urllib.request, urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

import os
PORTA = int(os.environ.get("PORT", "8765"))
PASTA = os.path.dirname(os.path.abspath(__file__))

def texto(obj):
    if not isinstance(obj, dict): return ""
    if "simpleText" in obj: return obj["simpleText"]
    return "".join(p.get("text", "") for p in obj.get("runs", []))

def duracao(s):
    try:
        partes = [int(p) for p in s.split(":")]
        total = 0
        for p in partes: total = total * 60 + p
        return total
    except Exception:
        return 0

def idade_dias(v):
    t = texto(v.get("publishedTimeText", {})).lower()
    m = re.search(r"(\d+)\s*(hora|dia|semana|mês|mes|ano)", t)
    if not m: return None
    n, unidade = int(m.group(1)), m.group(2)
    return n * {"hora": 0, "dia": 1, "semana": 7, "mês": 30, "mes": 30, "ano": 365}[unidade]

def coletar(obj, achados, vistos):
    if isinstance(obj, dict):
        v = obj.get("videoRenderer")
        if isinstance(v, dict) and v.get("videoId") and v["videoId"] not in vistos:
            vistos.add(v["videoId"])
            achados.append({
                "id": v["videoId"],
                "title": texto(v.get("title", {})) or "Sem título",
                "author": texto(v.get("ownerText", {})) or texto(v.get("longBylineText", {})),
                "duration": duracao(texto(v.get("lengthText", {}))),
                "thumb": "https://i.ytimg.com/vi/" + v["videoId"] + "/mqdefault.jpg",
                "ageDays": idade_dias(v),
            })
        for valor in obj.values(): coletar(valor, achados, vistos)
    elif isinstance(obj, list):
        for item in obj: coletar(item, achados, vistos)

def buscar(query, limite=20, meses=0):
    payload = {"context": {"client": {"clientName": "WEB", "clientVersion": "2.20241201.00.00", "hl": "pt", "gl": "BR"}}, "query": query}
    # filtro de data do próprio YouTube: último mês / este ano
    if meses and meses <= 3: payload["params"] = "EgIIAw=="
    elif meses and meses <= 12: payload["params"] = "EgIIBQ=="
    req = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        dados = json.load(r)
    achados, vistos = [], set()
    coletar(dados, achados, vistos)
    # foco em músicas: fora sets/lives longos (mais de 30 min) e vídeos curtinhos
    achados = [m for m in achados if 60 <= m["duration"] <= 1800]
    return achados[:limite]

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PASTA, **kwargs)
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/api/search", "/api/playlist"):
            q = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip()
            try:
                if parsed.path == "/api/playlist":
                    n = int(urllib.parse.parse_qs(parsed.query).get("n", ["15"])[0])
                    n = n if n in (15, 30, 50, 100) else 15
                    meses = int(urllib.parse.parse_qs(parsed.query).get("idade", ["0"])[0] or 0)
                    vistos, todas = set(), []
                    recentes = [q + " 2026", q + " lançamento 2026", q + " músicas novas 2026", q + " mais tocadas 2026", q + " top 2026", q + " hits 2026", q + " lançamento", q + " novo", q + " novidades", q + " clipe oficial 2026", q + " 2025 lançamento", q + " sucessos 2026", q + " ao vivo 2026", q + " acústico 2026"]
                    gerais = [q, q + " músicas", q + " melhores", q + " ao vivo", q + " sucessos", q + " top", q + " acústico", q + " clássicos", q + " hits", q + " clipe oficial", q + " oficial", q + " letra", q + " áudio oficial", q + " vídeo oficial", q + " cover", q + " show ao vivo", q + " romântico", q + " sofrência", q + " 2025", q + " 2024", q + " 2023", q + " 2022"]
                    # com filtro de idade curto, busca primeiro o que é recente
                    termos = (recentes + gerais) if meses and meses <= 12 else (gerais + recentes)
                    for termo in termos:
                        if len(todas) >= n: break
                        for m in buscar(termo, 30, meses):
                            if meses and (m.get("ageDays") is None or m["ageDays"] > meses * 30):
                                continue
                            if m["id"] not in vistos:
                                vistos.add(m["id"]); todas.append(m)
                    random.shuffle(todas)
                    corpo = json.dumps(todas[:n]).encode()
                else:
                    corpo = json.dumps(buscar(q) if q else []).encode()
                codigo = 200
            except Exception as e:
                corpo = json.dumps({"erro": str(e)}).encode(); codigo = 502
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers(); self.wfile.write(corpo); return
        if parsed.path == "/": self.path = "/index.html"
        return super().do_GET()
    def log_message(self, *args): pass

if __name__ == "__main__":
    print(f"Mister Player em http://localhost:{PORTA}  (Ctrl+C para parar)")
    ThreadingHTTPServer(("0.0.0.0", PORTA), Handler).serve_forever()
