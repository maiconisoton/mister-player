#!/usr/bin/env python3
"""Mister Player: servidor local simples, sem login e sem baixar música.
Serve o index.html e faz a busca no YouTube a partir do próprio PC."""
import json, os, random, re, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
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

def _filtrar(achados, limite):
    achados = [m for m in achados if 60 <= m["duration"] <= 1800]
    return achados[:limite]

def _buscar_innertube(query, limite, meses, cliente):
    payload = {"context": {"client": cliente}, "query": query}
    if meses and meses <= 3: payload["params"] = "EgIIAw=="
    elif meses and meses <= 12: payload["params"] = "EgIIBQ=="
    req = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept-Language": "pt-BR,pt;q=0.9"},
    )
    with urllib.request.urlopen(req, timeout=8) as r:
        dados = json.load(r)
    achados, vistos = [], set()
    coletar(dados, achados, vistos)
    return _filtrar(achados, limite)

def _buscar_pagina(query, limite, meses):
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query) + "&hl=pt&gl=BR"
    if meses and meses <= 3: url += "&sp=EgIIAw%253D%253D"
    elif meses and meses <= 12: url += "&sp=EgIIBQ%253D%253D"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept-Language": "pt-BR,pt;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    with urllib.request.urlopen(req, timeout=8) as r:
        html = r.read().decode("utf-8", "ignore")
    m = re.search(r"ytInitialData\s*=\s*(\{.*?\})\s*;</script>", html, re.S)
    if not m: return []
    achados, vistos = [], set()
    coletar(json.loads(m.group(1)), achados, vistos)
    return _filtrar(achados, limite)

def _buscar_invidious(query, limite, meses):
    req = urllib.request.Request("https://api.invidious.io/instances.json?sort_by=health", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        instancias = json.load(r)
    for nome, info in instancias:
        if not info.get("api") or info.get("type") != "https": continue
        try:
            url = info["uri"] + "/api/v1/search?q=" + urllib.parse.quote(query) + "&type=video&sort_by=relevance"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                dados = json.load(r)
            achados = []
            for v in dados:
                if v.get("type") != "video": continue
                achados.append({"id": v["videoId"], "title": v.get("title") or "Sem título", "author": v.get("author") or "", "duration": int(v.get("lengthSeconds") or 0), "thumb": "https://i.ytimg.com/vi/" + v["videoId"] + "/mqdefault.jpg", "ageDays": None})
            achados = _filtrar(achados, limite)
            if achados: return achados
        except Exception:
            continue
    return []

def buscar(query, limite=20, meses=0):
    clientes = [
        {"clientName": "WEB", "clientVersion": "2.20241201.00.00", "hl": "pt", "gl": "BR"},
        {"clientName": "WEB_REMIX", "clientVersion": "1.20241201.00.00", "hl": "pt", "gl": "BR"},
        {"clientName": "ANDROID", "clientVersion": "19.47.53", "androidSdkVersion": 30, "hl": "pt", "gl": "BR"},
        {"clientName": "IOS", "clientVersion": "19.47.3", "deviceModel": "iPhone16,2", "hl": "pt", "gl": "BR"},
        {"clientName": "TVHTML5", "clientVersion": "7.20241201.00.00", "hl": "pt", "gl": "BR"},
    ]
    caminhos = [lambda c=c: _buscar_innertube(query, limite, meses, c) for c in clientes]
    caminhos += [lambda: _buscar_pagina(query, limite, meses), lambda: _buscar_invidious(query, limite, meses)]
    erro = None
    melhor = []
    vistos = set()
    with ThreadPoolExecutor(max_workers=len(caminhos)) as ex:
        futuros = [ex.submit(c) for c in caminhos]
        for f in as_completed(futuros):
            try:
                achados = f.result()
                for m in achados:
                    if m["id"] not in vistos:
                        vistos.add(m["id"]); melhor.append(m)
                if len(melhor) >= min(limite, 15):
                    for outro in futuros: outro.cancel()
                    return melhor
            except Exception as e:
                erro = e
    if melhor: return melhor
    if erro: raise erro
    return []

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
                    inicio = time.time()
                    def buscar_seguro(t):
                        try: return buscar(t, 30, meses)
                        except Exception: return []
                    for i in range(0, len(termos), 4):
                        if len(todas) >= n: break
                        if todas and time.time() - inicio > 35: break
                        with ThreadPoolExecutor(max_workers=4) as ex:
                            lotes = list(ex.map(buscar_seguro, termos[i:i+4]))
                        for m in [m for lote in lotes for m in lote]:
                            if meses and (m.get("ageDays") is None or m["ageDays"] > meses * 30):
                                continue
                            if m["id"] not in vistos:
                                vistos.add(m["id"]); todas.append(m)
                    random.shuffle(todas)
                    corpo = json.dumps(todas[:n]).encode()
                else:
                    corpo = json.dumps(buscar(q, 50) if q else []).encode()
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
