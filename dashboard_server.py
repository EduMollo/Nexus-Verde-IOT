"""
NEXUS VERDE IOT - Servidor do Dashboard
Global Solution 2026 · Economia Espacial · Monitoramento de Florestas com IA
FIAP 2026

Servidor Flask que:
  - Recebe a telemetria dos minissatélites via HTTP POST /api/telemetry
  - Recebe detecções da IA de visão via HTTP POST /api/vision
  - Expõe os dados em tempo real via SSE (Server-Sent Events)
  - Serve a interface web do centro de controle (mission control)
"""

from flask import Flask, render_template, request, jsonify, Response
import json
import threading
import queue
import os
from datetime import datetime

app = Flask(__name__)

# Fila de eventos SSE (Server-Sent Events)
sse_clients: list[queue.Queue] = []
sse_lock = threading.Lock()

# Buffer das últimas leituras (telemetria + visão)
telemetry_buffer: list[dict] = []
MAX_BUFFER = 120


def broadcast(data: dict):
    """Envia um evento para todos os clientes SSE conectados."""
    payload = f"data: {json.dumps(data)}\n\n"
    with sse_lock:
        dead = []
        for q in sse_clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            sse_clients.remove(q)


@app.route("/")
def index():
    return render_template("dashboard.html")


@app.route("/api/telemetry", methods=["POST"])
def receive_telemetry():
    """Recebe telemetria dos satélites (satellite_constellation.py)."""
    data = request.get_json(force=True)
    if not data:
        return jsonify({"error": "Payload inválido"}), 400

    data.setdefault("timestamp", datetime.now().isoformat())
    data["source"] = "telemetry"
    telemetry_buffer.append(data)
    if len(telemetry_buffer) > MAX_BUFFER:
        telemetry_buffer.pop(0)

    broadcast(data)
    return jsonify({"status": "ok"}), 200


@app.route("/api/vision", methods=["POST"])
def receive_vision():
    """Recebe resultados da análise de imagens pela IA (forest_vision.py)."""
    data = request.get_json(force=True)
    if not data:
        return jsonify({"error": "Payload inválido"}), 400

    data.setdefault("timestamp", datetime.now().isoformat())
    data["source"] = "vision"
    broadcast(data)
    return jsonify({"status": "ok"}), 200


@app.route("/api/history")
def history():
    """Retorna o histórico das últimas leituras de telemetria."""
    return jsonify(telemetry_buffer)


@app.route("/stream")
def stream():
    """Endpoint SSE — o dashboard se conecta aqui para receber dados em tempo real."""
    def generate():
        q: queue.Queue = queue.Queue(maxsize=50)
        with sse_lock:
            sse_clients.append(q)
        try:
            # Envia o histórico recente imediatamente ao conectar
            for entry in telemetry_buffer[-10:]:
                yield f"data: {json.dumps(entry)}\n\n"
            while True:
                payload = q.get(timeout=30)
                yield payload
        except (GeneratorExit, queue.Empty):
            pass
        finally:
            with sse_lock:
                if q in sse_clients:
                    sse_clients.remove(q)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    os.makedirs("logs", exist_ok=True)
    os.makedirs("templates", exist_ok=True)
    print("=" * 60)
    print("  NEXUS VERDE IOT — Centro de Controle (Dashboard)")
    print("  Acesse: http://localhost:5000")
    print("=" * 60)
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
