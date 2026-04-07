#!/usr/bin/env python3
"""
Interface web mínima para o controle de acesso (Flask).
Execute na Raspberry Pi: python3 app.py
Acesse no navegador: http://<IP_DA_PI>:5000
"""
from __future__ import annotations

import signal
import sys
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


def _join_reader_and_write_csv() -> None:
    with _lock:
        t = _reader_thread
    if t is not None and t.is_alive():
        t.join(timeout=70)
    try:
        with _lock:
            p = sala.escrever_relatorio_sessao_csv(_relatorio)
        _append_log(f"Relatório da sessão salvo em: {p}")
    except OSError as e:
        _append_log(f"Erro ao salvar relatório CSV: {e}")


def _schedule_export_after_stop() -> None:
    threading.Thread(target=_join_reader_and_write_csv, daemon=True).start()


def _signal_shutdown(_signum, _frame) -> None:
    _stop.set()
    with _lock:
        t = _reader_thread
    if t is not None and t.is_alive():
        t.join(timeout=70)
    try:
        p = sala.escrever_relatorio_sessao_csv(_relatorio)
        print(f"Relatório da sessão salvo em: {p}")
    except OSError as e:
        print(f"Erro ao salvar relatório CSV: {e}")
    sys.exit(0)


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
    _schedule_export_after_stop()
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
    signal.signal(signal.SIGINT, _signal_shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _signal_shutdown)
    _start_reader_if_needed()
    print("Interface web: http://0.0.0.0:5000 (use o IP da Pi no celular/PC)")
    print("Ctrl+C: encerra o servidor e grava relatorio_sessao_*.csv")
    app.run(host="0.0.0.0", port=5000, threaded=True)
