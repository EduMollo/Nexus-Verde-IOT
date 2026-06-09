/*
  NEXUS VERDE IOT - Payload de Minissatélite (CubeSat) — ESP32
  Global Solution 2026 · Economia Espacial · Monitoramento de Florestas

  Este firmware simula a carga útil (payload) de um minissatélite da
  constelação Nexus Verde. A cada ciclo o satélite "observa" um setor da
  floresta, deriva um índice de vegetação (NDVI), mede a temperatura de
  superfície e classifica a área, acionando alertas de desmatamento/queimada.

  Sensores / atuadores:
    - DHT22  (temperatura de superfície / térmico) → pino D4
    - LDR    (refletância p/ NDVI — banda visível)  → pino A0 (GPIO34)
    - LED verde  (floresta preservada / nominal)    → pino D2
    - LED vermelho (alerta desmatamento/queimada)   → pino D15
    - Display LCD I2C 16x2 (telemetria)             → SDA=D21, SCL=D22
    - Buzzer (alerta sonoro de queimada)            → pino D5
  FIAP 2026 — Global Solution
*/

#include <Arduino.h>
#include <DHT.h>
#include <LiquidCrystal_I2C.h>
#include <Wire.h>
#include <math.h>

// ── Pinos ────────────────────────────────────────────────────────────────────
#define DHT_PIN        4
#define DHT_TYPE       DHT22
#define LDR_PIN        34     // entrada analógica (refletância → NDVI)
#define LED_OK_PIN     2      // verde: floresta preservada
#define LED_ALERT_PIN  15     // vermelho: desmatamento / queimada
#define BUZZER_PIN     5

// ── Objetos ──────────────────────────────────────────────────────────────────
DHT dht(DHT_PIN, DHT_TYPE);
LiquidCrystal_I2C lcd(0x27, 16, 2);   // endereço I2C padrão 0x27

// ── Identificação do satélite ─────────────────────────────────────────────────
const char SAT_ID[]   = "NVSAT-01";
const char REGION[]    = "Amazonia";
const char* SECTORS[]  = {"A1", "A2", "B1", "B2", "C1", "C2"};
const int   NUM_SECTORS = 6;

// ── Limiares de classificação ─────────────────────────────────────────────────
const float NDVI_HEALTHY  = 0.60;   // >= 0.60 → preservada
const float NDVI_DEGRADED = 0.30;   // 0.30–0.60 → degradacao
const float FIRE_TEMP     = 45.0;   // °C → suspeita de queimada

// ── Estado ────────────────────────────────────────────────────────────────────
unsigned long lastRead = 0;
unsigned long lastTx   = 0;
int  sectorIdx   = 0;
bool alertActive = false;

// ── Caractere personalizado: folha/árvore ─────────────────────────────────────
byte leafChar[8] = {
  0b00100, 0b00100, 0b01110, 0b11111,
  0b11111, 0b01110, 0b00100, 0b00100
};

// ── Setup do LCD ──────────────────────────────────────────────────────────────
void setupLCD() {
  lcd.init();
  lcd.backlight();
  lcd.createChar(0, leafChar);
  lcd.setCursor(0, 0);
  lcd.print(" NEXUS VERDE IOT");
  lcd.setCursor(0, 1);
  lcd.print("  Iniciando...  ");
  delay(2000);
  lcd.clear();
}

// Converte a leitura do LDR (0–4095) em um NDVI simulado (0.05–0.90)
float readNDVI() {
  int raw = analogRead(LDR_PIN);
  float ndvi = 0.05 + (raw / 4095.0) * 0.85;
  return ndvi;
}

// Classifica a cobertura e devolve um rótulo curto
const char* classify(float ndvi, float temp) {
  if (temp >= FIRE_TEMP && ndvi < NDVI_HEALTHY) return "QUEIMADA";
  if (ndvi < NDVI_DEGRADED) return "DESMATAM.";
  if (ndvi < NDVI_HEALTHY)  return "DEGRADACAO";
  return "PRESERVADA";
}

void updateLCD(const char* sector, float ndvi, float temp, const char* status) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.write(byte(0));                       // ícone de folha
  char line1[17];
  snprintf(line1, sizeof(line1), "%s %s N%.2f", SAT_ID + 6, sector, ndvi);
  lcd.print(line1);

  lcd.setCursor(0, 1);
  char line2[17];
  snprintf(line2, sizeof(line2), "%2.0fC %s", temp, status);
  lcd.print(line2);
}

void setIndicators(const char* status) {
  alertActive = (strcmp(status, "PRESERVADA") != 0);
  digitalWrite(LED_OK_PIN, alertActive ? LOW : HIGH);
  digitalWrite(LED_ALERT_PIN, alertActive ? HIGH : LOW);
  if (strcmp(status, "QUEIMADA") == 0) {
    tone(BUZZER_PIN, 880, 250);             // alerta sonoro de queimada
  }
}

// Downlink: publica a telemetria em JSON via Serial (lido por um gateway/script)
void downlink(const char* sector, float ndvi, float temp, const char* status) {
  Serial.print("{\"satellite_id\":\"");
  Serial.print(SAT_ID);
  Serial.print("\",\"region\":\"");
  Serial.print(REGION);
  Serial.print("\",\"sector\":\"");
  Serial.print(sector);
  Serial.print("\",\"ndvi\":");
  Serial.print(ndvi, 2);
  Serial.print(",\"surface_temp_c\":");
  Serial.print(temp, 1);
  Serial.print(",\"vegetation_status\":\"");
  Serial.print(status);
  Serial.println("\"}");
}

// ── Setup ─────────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);
  dht.begin();
  pinMode(LED_OK_PIN, OUTPUT);
  pinMode(LED_ALERT_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  analogReadResolution(12);
  setupLCD();
  Serial.println("=== NEXUS VERDE IOT — Payload ESP32 iniciado ===");
}

// ── Loop ──────────────────────────────────────────────────────────────────────
void loop() {
  unsigned long now = millis();

  // Observa um setor a cada 3 segundos
  if (now - lastRead >= 3000) {
    lastRead = now;

    const char* sector = SECTORS[sectorIdx];
    sectorIdx = (sectorIdx + 1) % NUM_SECTORS;   // varre os setores em sequência

    float ndvi = readNDVI();
    float temp = dht.readTemperature();
    if (isnan(temp)) temp = 28.0 + random(-30, 200) / 10.0;  // fallback simulado

    const char* status = classify(ndvi, temp);
    updateLCD(sector, ndvi, temp, status);
    setIndicators(status);
    downlink(sector, ndvi, temp, status);
  }

  // Quando preservada, pisca o LED verde indicando downlink/telemetria ativa
  if (!alertActive && now - lastTx >= 1000) {
    lastTx = now;
    digitalWrite(LED_OK_PIN, !digitalRead(LED_OK_PIN));
  }
}
