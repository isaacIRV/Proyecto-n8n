# Automatización RPA con n8n, Python y PostgreSQL (ATY1102)

Flujo de Automatización Robótica de Procesos (RPA) orquestado en **n8n** con dos disparadores desacoplados:
1. **Flujo Principal Programado (Cron 09:00):** Extrae registros de ventas mediante **Selenium**, consulta el valor del dólar en tiempo real vía API, cruza datos con `Inventario_Maestro.xlsx`, actualiza PostgreSQL (`ventas_inventario`), genera reportes en Excel (`Reporte_Ventas_Dolar.xlsx`) y HTML, y envía el reporte adjunto por correo electrónico (Gmail SMTP).
2. **Flujo Secundario por Eventos (Email Trigger IMAP):** Monitorea correos entrantes en `INBOX`, los clasifica automáticamente por palabras clave (`REPORTE`, `INCIDENCIA`, `OTRO`, `CONSULTA`) y persiste la bitácora en PostgreSQL (`rpa_correos_clasificados`).

---

## Requisitos Previos

* **Python 3.12+** (probado en Python 3.15)
* **Node.js** y **n8n** instalado globalmente (`npm install -g n8n`)
* **PostgreSQL** corriendo en `localhost:5432`
* **Mozilla Firefox** (para la ejecución de Selenium)
* Cuenta de Gmail con **Verificación en 2 pasos** y una **Contraseña de Aplicación** generada.

---

## Instalación y Configuración

### 1. Clonar el repositorio e instalar dependencias de Python
```bash
git clone <URL_DE_TU_REPOSITORIO>
cd proyecto
pip install selenium pandas openpyxl psycopg2-binary requests python-dotenv


## Creacion BD

CREATE DATABASE ecommerce_rpa;

-- Conectado a ecommerce_rpa:
CREATE TABLE IF NOT EXISTS ventas_inventario (
    id SERIAL PRIMARY KEY,
    producto VARCHAR(150),
    cantidad INTEGER,
    precio_usd NUMERIC(10, 2),
    valor_dolar NUMERIC(10, 2),
    total_clp NUMERIC(12, 2),
    fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS rpa_correos_clasificados (
    id SERIAL PRIMARY KEY,
    message_id VARCHAR(255),
    remitente VARCHAR(255),
    asunto TEXT,
    categoria VARCHAR(50),
    fecha_clasificacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
