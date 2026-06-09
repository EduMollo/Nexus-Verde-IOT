# 🛰️ NEXUS VERDE IOT — Monitoramento de Florestas com IA e Minissatélites
### FIAP · Global Solution 2026 · 1º Semestre · Economia Espacial

---

## 📌 Sobre o Projeto

O **NEXUS VERDE IOT** é um sistema de **monitoramento ambiental** que combina
**Inteligência Artificial (IA)** e uma **constelação de 6 a 8 minissatélites
(CubeSats)** para a identificação rápida de **desmatamentos e queimadas** em
grandes áreas florestais, como a Amazônia.

### O problema
Hoje, muitos sistemas de monitoramento por satélite levam de **1 a 3 dias** para
atualizar as imagens de uma mesma região. Esse intervalo é tempo suficiente para
que um foco de desmatamento ou queimada avance sem ser detectado.

### Nossa proposta
Reduzir esse tempo de revisita para **cerca de 1 hora** por meio de um sistema em
**loop (revezamento)** entre os satélites:

1. Um satélite monitora a região por aproximadamente **1 hora**;
2. Ao fim da sua janela, o **próximo satélite assume** a observação;
3. Quando o **último** termina, o **primeiro volta** a monitorar — e o ciclo recomeça.

Assim, a região fica sob observação **praticamente constante**.

A **IA analisa as imagens automaticamente**, identificando diferenças nas cores e
nos índices de vegetação:

| Assinatura na imagem | Interpretação |
|---|---|
| 🌳 Verde saudável (NDVI alto) | Floresta preservada |
| 🟫 Marrom / solo exposto (NDVI baixo) | Possível desmatamento |
| ⬛🔥 Preto / foco de calor (térmico alto) | Possível queimada |

Quando uma mudança suspeita é encontrada, o sistema **gera alertas rápidos** no
centro de controle para apoiar a proteção ambiental.

> **Objetivo:** mostrar como **programação, IA e tecnologia espacial** podem ser
> usadas para preservar as florestas de forma mais **rápida e eficiente**.

---

## 🗂️ Estrutura do Repositório

```
Nexus-Verde-IOT/
├── satellite_constellation.py   # Constelação de minissatélites (revezamento + telemetria IoT)
├── forest_vision.py             # IA de visão computacional (análise das imagens de satélite)
├── dashboard_server.py          # Servidor Flask do centro de controle (SSE em tempo real)
├── requirements.txt             # Dependências Python
├── templates/
│   └── dashboard.html           # Interface web (mission control)
├── wokwi/
│   ├── diagram.json             # Circuito do payload (ESP32) no Wokwi
│   ├── sketch.ino               # Firmware do minissatélite (ESP32)
│   └── libraries.txt            # Bibliotecas Wokwi
└── logs/                        # Gerado automaticamente em execução
```

---

## 🛠️ Tecnologias Utilizadas

| Camada | Tecnologia | Finalidade |
|---|---|---|
| Constelação / IoT (software) | Python | Revezamento dos satélites e telemetria simulada |
| IA / Visão Computacional | Python + OpenCV + NumPy | Análise das imagens e cálculo de índices de vegetação |
| Hardware IoT | ESP32 + Wokwi | Payload do minissatélite (sensores reais simulados) |
| Centro de Controle | Flask + Chart.js | Dashboard em tempo real via SSE |
| Protocolo | HTTP (REST + SSE) | Comunicação satélite → dashboard |

---

## 🔬 Como a IA Detecta Desmatamento e Queimadas

A análise usa dois indicadores complementares, célula a célula sobre a imagem:

- **NDVI / VARI (Índice de Vegetação):**
  `NDVI = (NIR − RED) / (NIR + RED)` — calculado pela câmera multiespectral.
  Quando só há a câmera visível, usamos o **VARI = (G − R) / (G + R − B)**.
  Valores altos = vegetação densa e saudável; valores baixos = solo exposto.
- **Temperatura de superfície (sensor térmico IR):** focos de calor acima de
  ~45 °C combinados a NDVI baixo indicam **queimada**.

| Classe | Critério | Severidade |
|---|---|---|
| Floresta Preservada | NDVI ≥ 0,60 | ✅ ok |
| Degradação | 0,30 ≤ NDVI < 0,60 | ⚠ atenção |
| Desmatamento | NDVI < 0,30 | 🚨 crítico |
| Queimada | Temp ≥ 45 °C **e** NDVI < 0,60 | 🚨 crítico |

---

## 🚀 Como Executar

### Pré-requisitos
```bash
python -m pip install -r requirements.txt
```

### 1. Centro de Controle / Dashboard (inicie primeiro)
```bash
python dashboard_server.py
# Acesse: http://localhost:5000
```

### 2. Constelação de Minissatélites (telemetria IoT)
```bash
python satellite_constellation.py
# Os satélites se revezam observando a região e publicam telemetria no dashboard
```

### 3. IA de Análise de Imagens de Satélite
```bash
# Modo simulação (gera floresta sintética com focos de dano) — padrão
python forest_vision.py

# Analisar uma imagem de satélite real (.png/.jpg)
python forest_vision.py caminho/imagem.png

# Usar webcam como fonte de "imageamento"
python forest_vision.py 0
```
> Controles na janela de vídeo: **Q/ESC** sair · **S** salvar screenshot.

### 4. Payload do Minissatélite no Wokwi (hardware ESP32)
1. Acesse [wokwi.com](https://wokwi.com) e crie um **New Project → ESP32**;
2. Importe o arquivo `wokwi/diagram.json`;
3. Cole o conteúdo de `wokwi/sketch.ino` no editor;
4. Clique em **Play ▶** para iniciar a simulação.

---

## 🔌 Payload do Minissatélite (Circuito ESP32)

O ESP32 representa a **carga útil (payload)** de um CubeSat: ele "observa" os
setores em sequência, deriva o NDVI, mede a temperatura de superfície, classifica
a área e transmite a telemetria (downlink em JSON via Serial).

| Componente | Pino ESP32 | Função |
|---|---|---|
| DHT22 | D4 | Temperatura de superfície (sensor térmico) |
| LDR (fotoresistor) | D34 (A0) | Refletância → índice NDVI |
| LED verde | D2 | Floresta preservada / downlink ativo |
| LED vermelho | D15 | Alerta de desmatamento / queimada |
| LCD I2C 16×2 | SDA=D21, SCL=D22 | Telemetria (satélite, setor, NDVI, status) |
| Buzzer | D5 | Alerta sonoro de queimada |

---

## 📊 Resultados Parciais

- ✅ Constelação de 6 satélites em **revezamento (round-robin)** com handoff automático;
- ✅ Telemetria IoT publicada a cada 2 s (NDVI, térmico, GPS orbital, bateria, sinal);
- ✅ IA classificando cobertura florestal por **NDVI/VARI + térmico**, com detecção
  de **desmatamento e queimada** em imagens reais ou sintéticas;
- ✅ Dashboard em tempo real (SSE) com status da constelação, mapa de setores,
  gráfico histórico de NDVI/temperatura e log de alertas ambientais;
- ✅ Payload ESP32 funcional no Wokwi (DHT22 + LDR + LCD + LEDs + buzzer).

---

## 🔭 Evolução e Integrações Futuras

> Esta versão evoluiu a partir da entrega anterior, **ampliando as funcionalidades
> e abrindo caminho para integrações futuras** — exatamente os pontos de melhoria
> apontados no feedback da banca.

**Funcionalidades já ampliadas nesta entrega:**
- Constelação com **revezamento orquestrado** e tempo de revisita configurável (~1 h);
- Combinação de **dois sensores** (multiespectral + térmico) para reduzir falsos positivos;
- **Mapa de setores** e **severidade** dos alertas (ok / atenção / crítico);
- Telemetria orbital completa (posição, bateria, geração solar, sinal de downlink).

**Próximos passos / integrações:**
- 📡 **MQTT / LoRaWAN** para downlink em estações terrenas reais;
- 🌐 Integração com APIs públicas (**INPE/DETER**, **NASA FIRMS**) para validação cruzada de focos;
- 🔔 Notificações automáticas (WhatsApp/e-mail) a órgãos como **IBAMA** e brigadas;
- 🧠 Modelo de IA treinado (CNN / segmentação semântica) substituindo a heurística de cor;
- 🗺️ Georreferenciamento dos alertas em mapa (GeoJSON) e histórico em banco de dados;
- ☁️ Persistência em nuvem e API REST pública para consumo por terceiros.

---

## 🎥 Vídeo de Demonstração

> Link do YouTube: *https://youtu.be/SEU-LINK-AQUI*

---

## 🔗 Repositório

> Link do GitHub: *https://github.com/SEU-USUARIO/Nexus-Verde-IOT*

---

## 👥 Integrantes

| Nome | RM |
|---|---|
| *Carlos Alberto Guedes* | *566022* |
| *Eduardo Novaes Mollo* | *561515* |
| *Filippo Dal Medico Tolone* | *562329* |
| *Luan Peixoto Marins* | *562258* |
| *Mathaus Victor Souza Marcelino* | *564146* |
