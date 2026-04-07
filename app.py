#!/usr/bin/env python3
"""
Interface web mínima para o controle de acesso (Flask).
Execute na Raspberry Pi: python3 app.py
Acesse no navegador: http://<IP_DA_PI>:5000
"""
from __future__ import annotations

import threading
from collections import deque
from datetime import datetime

from flask import Flask, jsonify, render_template

import acesso_sala as sala

app = Flask(__name__)

# Estado compartilhado (thread do leitor + HTTP)
_lock = threading.Lock()
_logs: deque[dict] = deque(maxlen=400)
_relatorio = sala.Relatorio()
_stop = threading.Event()
_reader_thread: threading.Thread | None = None


def _append_log(text: str) -> None:
    entry = {
        "t": datetime.now().isoformat(timespec="seconds"),
        "text": text,
    }
    with _lock:
        _logs.appendleft(entry)


def _reader_worker() -> None:
    try:
        sala.run_access_monitor(_append_log, _stop.is_set, _relatorio)
    except ValueError as e:
        _append_log(str(e))


def _start_reader_if_needed() -> None:
    global _reader_thread
    with _lock:
        if _reader_thread is not None and _reader_thread.is_alive():
            return
        _stop.clear()
        _reader_thread = threading.Thread(target=_reader_worker, daemon=True)
        _reader_thread.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def api_state():
    with _lock:
        logs = list(_logs)
        rel = sala.relatorio_para_dict(_relatorio)
        alive = _reader_thread is not None and _reader_thread.is_alive()
    return jsonify({"logs": logs, "relatorio": rel, "reader_active": alive})


@app.post("/api/parar")
def api_parar():
    _stop.set()
    return jsonify({"ok": True})


@app.post("/api/iniciar")
def api_iniciar():
    if not sala.TAGS:
        return jsonify({"ok": False, "erro": "Configure TAGS em acesso_sala.py"}), 400
    _start_reader_if_needed()
    return jsonify({"ok": True})


if __name__ == "__main__":
    if not sala.TAGS:
        print("ERRO: preencha TAGS em acesso_sala.py antes de subir a interface web.")
        raise SystemExit(1)
    _start_reader_if_needed()
    print("Interface web: http://0.0.0.0:5000 (use o IP da Pi no celular/PC)")
    app.run(host="0.0.0.0", port=5000, threaded=True)
