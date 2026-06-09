"""
NEXUS VERDE IOT - Análise de Imagens de Satélite com IA (Visão Computacional)
Global Solution 2026 · Economia Espacial · Monitoramento de Florestas com IA
FIAP 2026

Descrição:
    Recebe as imagens capturadas pela câmera multiespectral dos minissatélites
    e as analisa automaticamente para identificar mudanças na cobertura vegetal:

        - Verde saudável            → floresta preservada
        - Marrom / amarelo / solo   → possível desmatamento
        - Preto / vermelho quente   → possível queimada (área carbonizada)

    A imagem é dividida em uma grade de células. Para cada célula é calculado
    um índice de vegetação por cor (VARI — Visible Atmospherically Resistant
    Index) e a fração de pixels de fogo/solo, classificando-a e desenhando uma
    caixa sobre as áreas suspeitas (HUD), além de enviar um resumo ao dashboard.

    Sem uma imagem real, o script gera imagens sintéticas de floresta com focos
    de desmatamento/queimada para demonstração (modo simulação automático).
"""

import cv2
import numpy as np
import time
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
DASHBOARD_URL = "http://127.0.0.1:5000/api/vision"
GRID_COLS = 8                 # divisão da imagem em células para análise
GRID_ROWS = 6
VARI_HEALTHY = 0.12           # >= 0.12 → vegetação saudável
VARI_DEGRADED = 0.02          # 0.02–0.12 → vegetação em estresse / solo parcial
#                               < 0.02 → solo exposto / desmatamento
FIRE_FRACTION = 0.18          # fração de pixels "quentes" para sinalizar queimada

# Cores de visualização (BGR)
COLORS = {
    "healthy":  (0, 200, 80),
    "degraded": (0, 200, 255),
    "deforest": (0, 120, 200),
    "fire":     (0, 0, 255),
    "info":     (255, 255, 255),
    "panel":    (35, 35, 35),
    "accent":   (120, 220, 120),
}

STATUS_META = {
    "healthy":  ("Floresta Preservada", COLORS["healthy"]),
    "degraded": ("Degradacao",          COLORS["degraded"]),
    "deforest": ("Desmatamento",        COLORS["deforest"]),
    "fire":     ("Queimada",            COLORS["fire"]),
}


# ─── Índices e Classificação ──────────────────────────────────────────────────
def vegetation_index(cell_bgr: np.ndarray) -> float:
    """Calcula o VARI médio da célula a partir das bandas visíveis (RGB).

    VARI = (G - R) / (G + R - B + eps)
    Aproxima o NDVI usando apenas a câmera visível; valores altos indicam
    vegetação verde e saudável.
    """
    b, g, r = cv2.split(cell_bgr.astype(np.float32))
    denom = (g + r - b) + 1e-6
    vari = (g - r) / denom
    return float(np.clip(np.mean(vari), -1.0, 1.0))


def fire_fraction(cell_bgr: np.ndarray) -> float:
    """Fração de pixels com assinatura de fogo / área carbonizada.

    Detecta tons quentes (vermelho/laranja) e regiões muito escuras (carvão).
    """
    hsv = cv2.cvtColor(cell_bgr, cv2.COLOR_BGR2HSV)
    # Vermelho/laranja intenso (fogo)
    hot1 = cv2.inRange(hsv, (0, 120, 120), (25, 255, 255))
    hot2 = cv2.inRange(hsv, (160, 120, 120), (180, 255, 255))
    # Áreas muito escuras (queimado)
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 255, 45))
    mask = cv2.bitwise_or(cv2.bitwise_or(hot1, hot2), dark)
    return float(np.count_nonzero(mask)) / mask.size


def classify_cell(vari: float, fire_frac: float) -> str:
    """Decide a classe de uma célula a partir dos índices calculados."""
    if fire_frac >= FIRE_FRACTION:
        return "fire"
    if vari < VARI_DEGRADED:
        return "deforest"
    if vari < VARI_HEALTHY:
        return "degraded"
    return "healthy"


def analyze_image(img: np.ndarray) -> dict:
    """Analisa a imagem inteira célula a célula e retorna o laudo agregado."""
    h, w = img.shape[:2]
    ch, cw = h // GRID_ROWS, w // GRID_COLS
    cells = []
    counts = {"healthy": 0, "degraded": 0, "deforest": 0, "fire": 0}

    for row in range(GRID_ROWS):
        for col in range(GRID_COLS):
            y, x = row * ch, col * cw
            cell = img[y:y + ch, x:x + cw]
            if cell.size == 0:
                continue
            vari = vegetation_index(cell)
            ff = fire_fraction(cell)
            status = classify_cell(vari, ff)
            counts[status] += 1
            cells.append({
                "row": row, "col": col, "box": (x, y, cw, ch),
                "vari": round(vari, 3), "fire": round(ff, 3), "status": status,
                "sector": f"{chr(65 + row)}{col + 1}",
            })

    total = max(1, len(cells))
    preserved_pct = round(100 * counts["healthy"] / total, 1)
    return {"cells": cells, "counts": counts, "preserved_pct": preserved_pct, "total": total}


# ─── Geração de Imagem Sintética (modo simulação) ─────────────────────────────
def synthetic_forest(width=720, height=480, frame=0) -> np.ndarray:
    """Gera um tile de floresta com textura verde e focos de dano evoluindo."""
    rng = np.random.default_rng(42)
    # Base de floresta: verde com variação de textura
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:, :, 1] = rng.integers(110, 175, (height, width))   # canal verde forte
    img[:, :, 0] = rng.integers(30, 70, (height, width))     # azul baixo
    img[:, :, 2] = rng.integers(40, 80, (height, width))     # vermelho baixo
    img = cv2.GaussianBlur(img, (7, 7), 0)

    # Foco de desmatamento (solo exposto, tom terroso claro) crescendo com o tempo
    grow = min(1.0, frame / 60.0)
    r = int(40 + 90 * grow)
    cv2.circle(img, (int(width * 0.30), int(height * 0.45)), r, (120, 150, 175), -1)

    # Foco de queimada (carbonizado + brasa) crescendo com o tempo
    rf = int(20 + 70 * grow)
    cv2.circle(img, (int(width * 0.70), int(height * 0.55)), rf, (20, 20, 25), -1)
    cv2.circle(img, (int(width * 0.70), int(height * 0.55)), int(rf * 0.5), (0, 60, 220), -1)

    return cv2.GaussianBlur(img, (5, 5), 0)


# ─── Renderização do HUD ──────────────────────────────────────────────────────
def draw_panel(img, x, y, w, h, color=None, alpha=0.6):
    color = color or COLORS["panel"]
    overlay = img.copy()
    cv2.rectangle(overlay, (x, y), (x + w, y + h), color, -1)
    cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)


def draw_hud(img: np.ndarray, report: dict, fps: float, satellite: str) -> np.ndarray:
    h, w = img.shape[:2]

    # Realça as células suspeitas
    for cell in report["cells"]:
        if cell["status"] == "healthy":
            continue
        x, y, cw, ch = cell["box"]
        _, color = STATUS_META[cell["status"]]
        cv2.rectangle(img, (x, y), (x + cw, y + ch), color, 2)
        tag = f"{cell['sector']} {cell['vari']:.2f}"
        cv2.putText(img, tag, (x + 4, y + 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)

    # Cabeçalho
    draw_panel(img, 0, 0, w, 46)
    cv2.putText(img, "NEXUS VERDE IOT  |  Analise de Cobertura Florestal por IA",
                (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.62, COLORS["accent"], 2)
    ts = datetime.now().strftime("%d/%m/%Y  %H:%M:%S")
    cv2.putText(img, ts, (w - 230, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, COLORS["info"], 1)

    # Painel de estatísticas
    c = report["counts"]
    lines = [
        ("Satelite",      satellite,                          COLORS["accent"]),
        ("Preservada",    f"{report['preserved_pct']}%",      COLORS["healthy"]),
        ("Degradacao",    str(c["degraded"]),                 COLORS["degraded"]),
        ("Desmatamento",  str(c["deforest"]),                 COLORS["deforest"]),
        ("Queimada",      str(c["fire"]),                     COLORS["fire"]),
        ("FPS",           f"{fps:.1f}",                       COLORS["info"]),
    ]
    px, py, pw = 8, 54, 210
    draw_panel(img, px, py, pw, 26 + len(lines) * 26, alpha=0.7)
    for i, (k, v, col) in enumerate(lines):
        yy = py + 24 + i * 26
        cv2.putText(img, f"{k}:", (px + 8, yy), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (180, 180, 180), 1)
        cv2.putText(img, v, (px + 130, yy), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)

    # Banner de alerta global
    if c["fire"] or c["deforest"]:
        msg = []
        if c["fire"]:
            msg.append(f"{c['fire']} foco(s) de queimada")
        if c["deforest"]:
            msg.append(f"{c['deforest']} area(s) de desmatamento")
        banner = "ALERTA: " + "  +  ".join(msg)
        draw_panel(img, 0, h - 34, w, 34, color=(0, 0, 70), alpha=0.85)
        cv2.putText(img, banner, (12, h - 11),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (80, 120, 255), 2)
    else:
        draw_panel(img, 0, h - 34, w, 34, color=(0, 50, 0), alpha=0.8)
        cv2.putText(img, "Cobertura florestal estavel — sem anomalias", (12, h - 11),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 220, 120), 1)

    return img


# ─── Publicação e Log ─────────────────────────────────────────────────────────
def push_to_dashboard(report: dict, satellite: str):
    payload = {
        "timestamp":     datetime.now().isoformat(),
        "satellite_id":  satellite,
        "preserved_pct": report["preserved_pct"],
        "counts":        report["counts"],
        "alerts":        build_vision_alerts(report),
    }
    try:
        requests.post(DASHBOARD_URL, json=payload, timeout=2)
    except Exception:
        pass


def build_vision_alerts(report: dict) -> list[str]:
    alerts = []
    for cell in report["cells"]:
        if cell["status"] == "fire":
            alerts.append(f"🔥 Queimada detectada no setor {cell['sector']} (VARI {cell['vari']})")
        elif cell["status"] == "deforest":
            alerts.append(f"🪓 Desmatamento no setor {cell['sector']} (VARI {cell['vari']})")
    return alerts


# ─── Pipeline Principal ───────────────────────────────────────────────────────
def run(source=None):
    print("=" * 60)
    print("  NEXUS VERDE IOT — Análise de Imagens por IA  |  FIAP 2026")
    print("=" * 60)

    cap = None
    static_img = None
    if source is not None:
        if str(source).isdigit():
            cap = cv2.VideoCapture(int(source))
        elif source.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
            static_img = cv2.imread(source)
        else:
            cap = cv2.VideoCapture(source)

    if source is None or (cap is not None and not cap.isOpened()):
        print("[INFO] Sem fonte de imagem real — usando modo de simulação (floresta sintética).")
        cap = None

    os.makedirs("logs", exist_ok=True)
    os.makedirs("screenshots", exist_ok=True)

    print("\nControles:  Q/ESC → sair   S → salvar screenshot\n")

    prev = time.time()
    frame_idx = 0
    while True:
        if static_img is not None:
            img = static_img.copy()
        elif cap is not None:
            ret, img = cap.read()
            if not ret:
                break
        else:
            img = synthetic_forest(frame=frame_idx)

        frame_idx += 1
        now = time.time()
        fps = 1.0 / (now - prev + 1e-9)
        prev = now

        report = analyze_image(img)
        sat = f"NVSAT-{(frame_idx // 30) % 6 + 1:02d}"   # acompanha o revezamento
        img = draw_hud(img, report, fps, sat)

        # Publica e registra a cada ~15 frames para não inundar o dashboard
        if frame_idx % 15 == 0:
            push_to_dashboard(report, sat)
            with open("logs/vision_report.json", "w", encoding="utf-8") as f:
                json.dump(report["counts"], f, ensure_ascii=False, indent=2)

        cv2.imshow("NEXUS VERDE IOT — Forest Vision AI", img)
        key = cv2.waitKey(30) & 0xFF
        if key in (ord("q"), 27):
            break
        elif key == ord("s"):
            path = f"screenshots/forest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            cv2.imwrite(path, img)
            print(f"  Screenshot salvo em {path}")

    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()
    print("\n  Análise encerrada.")


# ─── Entrada ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else None
    run(src)
