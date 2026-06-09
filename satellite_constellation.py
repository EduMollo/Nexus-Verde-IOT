"""
NEXUS VERDE IOT - Simulação da Constelação de Minissatélites
Global Solution 2026 · Economia Espacial · Monitoramento de Florestas com IA
FIAP 2026

Descrição:
    Simula uma constelação de 6 a 8 minissatélites (CubeSats) que monitoram
    continuamente uma região florestal (ex.: Amazônia) em um esquema de
    revezamento (round-robin):

        - Um satélite observa a região por ~1 hora
        - Ao fim da janela, o próximo satélite assume a observação
        - Quando o último termina, o primeiro volta a observar

    Esse loop reduz o tempo de revisita de 1–3 dias (sistemas tradicionais)
    para cerca de 1 hora, permitindo detecção rápida de desmatamento e queimadas.

    Cada satélite carrega uma carga útil (payload) de sensores simulados:
        - Câmera multiespectral  → calcula o índice NDVI da vegetação
        - Sensor térmico (IR)     → detecta focos de calor / queimadas
        - Módulo GPS              → posição orbital (lat/lon) e altitude
        - Sistema de energia      → carga da bateria e geração solar
        - Link de comunicação     → intensidade do sinal de downlink

    A telemetria é publicada via HTTP para o dashboard local (dashboard_server.py).
"""

import time
import random
import math
import json
import os
import sys
from datetime import datetime

import requests

# Garante saída UTF-8 no console (Windows usa cp1252 por padrão e quebra com emojis)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ─── Configurações ────────────────────────────────────────────────────────────
DASHBOARD_URL = "http://127.0.0.1:5000/api/telemetry"
PUBLISH_INTERVAL_SECONDS = 2          # intervalo entre leituras/telemetria
NUM_SATELLITES = 6                    # constelação: 6 a 8 minissatélites
PASS_DURATION_SECONDS = 20            # duração da janela de cada satélite (representa ~1h real)
REGION_NAME = "Amazônia — Setor Norte"

# Quanto tempo de janela (20s) representa em minutos reais de monitoramento
REAL_MINUTES_PER_PASS = 60

# Limiares de classificação da vegetação pelo índice NDVI
NDVI_HEALTHY = 0.60                   # >= 0.60 → floresta preservada (verde)
NDVI_DEGRADED = 0.30                  # 0.30–0.60 → degradação / vegetação rala
#                                       < 0.30 → solo exposto / desmatamento / queimada

FIRE_TEMP_THRESHOLD = 45.0           # °C de superfície acima do qual há suspeita de queimada


# ─── Sensores de Bordo (Payload) ──────────────────────────────────────────────
class MultispectralCamera:
    """Câmera multiespectral — mede refletância nas bandas RED e NIR e deriva o NDVI.

    NDVI = (NIR - RED) / (NIR + RED)
      ~0.7 a 0.9 → vegetação densa e saudável
      ~0.3 a 0.6 → vegetação esparsa / em estresse
      < 0.2      → solo exposto, área queimada ou desmatada
    """

    def read(self, base_ndvi: float) -> dict:
        # Refletâncias coerentes com o NDVI base da célula observada
        red = round(random.uniform(0.04, 0.10), 3)
        nir = round(red * (1 + base_ndvi) / max(1e-6, (1 - base_ndvi)), 3)
        nir = min(nir, 0.9)
        ndvi = (nir - red) / (nir + red + 1e-9)
        ndvi += random.uniform(-0.02, 0.02)          # ruído do sensor
        ndvi = max(-0.1, min(0.95, ndvi))
        return {
            "ndvi": round(ndvi, 3),
            "band_red": red,
            "band_nir": nir,
            "sensor": "MultispectralCamera",
        }


class ThermalSensor:
    """Sensor térmico infravermelho — mede a temperatura de brilho da superfície."""

    def read(self, fire_active: bool) -> dict:
        base = 28.0 + 4 * math.sin(time.time() / 30)     # variação diurna suave
        if fire_active:
            base += random.uniform(25, 55)               # foco de calor de queimada
        temp = round(base + random.uniform(-1.5, 1.5), 1)
        return {"surface_temp_c": temp, "sensor": "ThermalIR"}


class GPSModule:
    """Posição orbital simulada do satélite (latitude/longitude/altitude)."""

    def __init__(self, phase: float):
        self.phase = phase

    def read(self, t: float) -> dict:
        # Órbita polar simplificada sobre a faixa amazônica
        lat = round(-3.5 + 4.0 * math.sin(t / 18 + self.phase), 3)
        lon = round(-62.0 + 6.0 * math.cos(t / 18 + self.phase), 3)
        alt = round(520 + 6 * math.sin(t / 12 + self.phase), 1)   # ~520 km (LEO)
        return {"lat": lat, "lon": lon, "altitude_km": alt, "sensor": "GNSS"}


class PowerSystem:
    """Sistema de energia — bateria e geração dos painéis solares."""

    def __init__(self):
        self.battery = random.uniform(85, 100)

    def read(self, active: bool) -> dict:
        # Consome durante a observação, recarrega quando ocioso (sob o sol)
        self.battery += (-0.6 if active else 0.4) + random.uniform(-0.1, 0.1)
        self.battery = max(40.0, min(100.0, self.battery))
        solar = round(random.uniform(8, 14) if active else random.uniform(12, 18), 1)
        return {"battery_pct": round(self.battery, 1), "solar_w": solar, "sensor": "EPS"}


# ─── Região Florestal Observada ───────────────────────────────────────────────
class ForestRegion:
    """Modela a floresta como uma grade de células com NDVI próprio.

    Ao longo da simulação, um evento de desmatamento/queimada é injetado em uma
    célula aleatória para que o sistema de IA tenha algo relevante para detectar.
    """

    SECTORS = ["A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2"]

    def __init__(self):
        # Floresta inicialmente preservada (NDVI alto em todas as células)
        self.cells = {s: random.uniform(0.72, 0.88) for s in self.SECTORS}
        self.fire_cells: set[str] = set()
        self._tick = 0
        self._event_sector = None

    def step(self):
        """Evolui o estado da floresta a cada ciclo de telemetria."""
        self._tick += 1

        # Injeta um evento de degradação após algumas leituras (demonstração)
        if self._tick == 8 and self._event_sector is None:
            self._event_sector = random.choice(self.SECTORS)
            self.fire_cells.add(self._event_sector)

        # A célula sob evento perde vegetação progressivamente (queimada se alastrando)
        if self._event_sector:
            self.cells[self._event_sector] = max(
                0.05, self.cells[self._event_sector] - random.uniform(0.04, 0.09)
            )

    def observe(self, sector: str) -> tuple[float, bool]:
        """Retorna o NDVI base e se há fogo ativo na célula observada."""
        ndvi = self.cells.get(sector, 0.7)
        fire = sector in self.fire_cells
        return ndvi, fire


# ─── Minissatélite ────────────────────────────────────────────────────────────
class MiniSatellite:
    """Um CubeSat da constelação, com sua carga útil de sensores."""

    def __init__(self, index: int):
        self.index = index
        self.id = f"NVSAT-{index + 1:02d}"
        self.name = f"Nexus Verde Sat {index + 1}"
        self.camera = MultispectralCamera()
        self.thermal = ThermalSensor()
        self.gps = GPSModule(phase=index * (2 * math.pi / NUM_SATELLITES))
        self.power = PowerSystem()

    def capture(self, region: ForestRegion, sector: str, active: bool) -> dict:
        ndvi_base, fire = region.observe(sector)
        cam = self.camera.read(ndvi_base)
        thr = self.thermal.read(fire)
        gps = self.gps.read(time.time())
        eps = self.power.read(active)

        status, severity = classify_vegetation(cam["ndvi"], thr["surface_temp_c"])
        alerts = build_alerts(sector, cam["ndvi"], thr["surface_temp_c"], status)

        return {
            "timestamp":        datetime.now().isoformat(),
            "satellite_id":     self.id,
            "satellite_name":   self.name,
            "region":           REGION_NAME,
            "sector":           sector,
            "lat":              gps["lat"],
            "lon":              gps["lon"],
            "altitude_km":      gps["altitude_km"],
            "battery_pct":      eps["battery_pct"],
            "solar_w":          eps["solar_w"],
            "signal_dbm":       round(random.uniform(-95, -70), 1),
            "ndvi":             cam["ndvi"],
            "band_red":         cam["band_red"],
            "band_nir":         cam["band_nir"],
            "surface_temp_c":   thr["surface_temp_c"],
            "vegetation_status": status,
            "severity":         severity,
            "alerts":           alerts,
        }


# ─── Lógica de Classificação e Alertas ────────────────────────────────────────
def classify_vegetation(ndvi: float, temp: float) -> tuple[str, str]:
    """Classifica o estado da vegetação a partir do NDVI e da temperatura."""
    if temp >= FIRE_TEMP_THRESHOLD and ndvi < NDVI_HEALTHY:
        return "Queimada", "critico"
    if ndvi < NDVI_DEGRADED:
        return "Desmatamento", "critico"
    if ndvi < NDVI_HEALTHY:
        return "Degradação", "atencao"
    return "Floresta Preservada", "ok"


def build_alerts(sector: str, ndvi: float, temp: float, status: str) -> list[str]:
    """Gera mensagens de alerta acionáveis para a célula observada."""
    alerts = []
    if status == "Queimada":
        alerts.append(f"🔥 Foco de calor no setor {sector}: {temp}°C / NDVI {ndvi}")
    elif status == "Desmatamento":
        alerts.append(f"🪓 Possível desmatamento no setor {sector}: NDVI {ndvi}")
    elif status == "Degradação":
        alerts.append(f"⚠ Degradação da vegetação no setor {sector}: NDVI {ndvi}")
    return alerts


# ─── Constelação (Orquestrador Round-Robin) ───────────────────────────────────
class Constellation:
    """Coordena o revezamento dos satélites sobre a região monitorada."""

    def __init__(self, n: int = NUM_SATELLITES):
        self.satellites = [MiniSatellite(i) for i in range(n)]
        self.region = ForestRegion()
        self.active_index = 0
        self.pass_started = time.time()
        self.history: list[dict] = []

    @property
    def active(self) -> MiniSatellite:
        return self.satellites[self.active_index]

    def _handoff_if_needed(self):
        """Passa a observação para o próximo satélite ao fim da janela."""
        elapsed = time.time() - self.pass_started
        if elapsed >= PASS_DURATION_SECONDS:
            prev = self.active.id
            self.active_index = (self.active_index + 1) % len(self.satellites)
            self.pass_started = time.time()
            print(f"\n  ↻ Handoff: {prev} → {self.active.id} "
                  f"assume o monitoramento de {REGION_NAME}\n")

    def push_to_dashboard(self, telemetry: dict):
        try:
            requests.post(DASHBOARD_URL, json=telemetry, timeout=2)
        except Exception:
            pass  # Dashboard pode não estar ativo; não interrompe a constelação

    def run(self, interval: float = PUBLISH_INTERVAL_SECONDS):
        print("=" * 60)
        print("  NEXUS VERDE IOT — Constelação de Minissatélites")
        print(f"  {len(self.satellites)} satélites · Região: {REGION_NAME}")
        print(f"  Revisita alvo: ~{REAL_MINUTES_PER_PASS} min  (janela sim: {PASS_DURATION_SECONDS}s)")
        print("=" * 60)
        print("  Ctrl+C para encerrar\n")

        try:
            while True:
                self._handoff_if_needed()
                self.region.step()

                sat = self.active
                sector = random.choice(ForestRegion.SECTORS)
                tlm = sat.capture(self.region, sector, active=True)

                # Contexto da constelação na telemetria
                elapsed = time.time() - self.pass_started
                tlm["active_index"] = self.active_index
                tlm["total_satellites"] = len(self.satellites)
                tlm["next_satellite"] = self.satellites[
                    (self.active_index + 1) % len(self.satellites)
                ].id
                tlm["pass_progress_pct"] = round(min(100, 100 * elapsed / PASS_DURATION_SECONDS), 1)
                tlm["revisit_minutes"] = REAL_MINUTES_PER_PASS

                self.history.append(tlm)

                ts = tlm["timestamp"][11:19]
                icon = {"ok": "🌳", "atencao": "⚠", "critico": "🚨"}[tlm["severity"]]
                print(f"  [{ts}] {sat.id} setor {sector} {icon} "
                      f"NDVI {tlm['ndvi']:.2f}  {tlm['surface_temp_c']}°C  "
                      f"bat {tlm['battery_pct']}%  → {tlm['vegetation_status']}")

                for alert in tlm["alerts"]:
                    print(f"        {alert}")

                self.push_to_dashboard(tlm)

                with open("logs/telemetry_history.json", "w", encoding="utf-8") as f:
                    json.dump(self.history[-200:], f, ensure_ascii=False, indent=2)

                time.sleep(interval)

        except KeyboardInterrupt:
            print("\n  Constelação encerrada.")
            print(f"  {len(self.history)} leituras salvas em logs/telemetry_history.json")


# ─── Entrada ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    os.makedirs("logs", exist_ok=True)
    Constellation(NUM_SATELLITES).run()
