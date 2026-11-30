import json
import os
from pathlib import Path
import pandas as pd
import psycopg2
import requests
from dotenv import load_dotenv

load_dotenv()

INVENTARIO_FILE = os.getenv("INVENTARIO_FILE", "Inventario_Maestro.xlsx")
VENTAS_JSON_FILE = os.getenv("VENTAS_JSON_FILE", "datos_ventas.json")
REPORTE_EXCEL_FILE = os.getenv("REPORTE_EXCEL_FILE", "Reporte_Ventas_Dolar.xlsx")
MINDICADOR_URL = os.getenv("MINDICADOR_URL", "https://mindicador.cl/api/dolar")
MINDICADOR_TIMEOUT = int(os.getenv("MINDICADOR_TIMEOUT", "10"))
DOLAR_FALLBACK = float(os.getenv("DOLAR_FALLBACK", "950.00"))


def obtener_dolar():
    try:
        resp = requests.get(MINDICADOR_URL, timeout=MINDICADOR_TIMEOUT)
        resp.raise_for_status()
        payload = resp.json()
        valor = float(payload["serie"][0]["valor"])
        fecha = payload["serie"][0].get("fecha", "")
        print(f"[API] Dólar obtenido desde mindicador.cl: {valor} (fecha: {fecha})")
        return valor, fecha, "API_REAL"
    except Exception as e:
        print(f"[API WARNING] Falló mindicador.cl ({e}). Usando fallback: {DOLAR_FALLBACK}")
        return DOLAR_FALLBACK, "", "FALLBACK"


def cargar_ventas():
    ruta = Path(VENTAS_JSON_FILE)
    if ruta.exists():
        with open(ruta, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and len(data) > 0:
            return data

    # Datos de prueba por si aún no generas datos_ventas.json
    return [
        {
            "cliente": "Ana Morales",
            "email": "ana.morales@ejemplo.cl",
            "ciudad": "Valparaíso",
            "producto": "Sensor LiDAR 3D Industrial v2",
            "cantidad": 2,
        },
        {
            "cliente": "Carlos Soto",
            "email": "carlos.soto@ejemplo.cl",
            "ciudad": "Viña del Mar",
            "producto": "Microcontrolador STM32H7 Dual-Core",
            "cantidad": 3,
        },
    ]


def cargar_inventario():
    ruta = Path(INVENTARIO_FILE)
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo de inventario: {ruta}")

    df_inv = pd.read_excel(ruta)
    # Normalizar nombres de columnas a minúsculas sin espacios
    df_inv.columns = [str(c).strip().lower() for c in df_inv.columns]
    required = {"producto", "stock_inicial", "precio_unitario"}
    if not required.issubset(set(df_inv.columns)):
        raise ValueError(f"El Excel debe tener columnas {required}. Encontradas: {list(df_inv.columns)}")

    inventario = {}
    for _, row in df_inv.iterrows():
        prod = str(row["producto"]).strip()
        inventario[prod.lower()] = {
            "producto": prod,
            "stock_inicial": int(row["stock_inicial"]),
            "precio_unitario": int(row["precio_unitario"]),
        }
    return inventario


def procesar_datos():
    valor_dolar, fecha_api, fuente_dolar = obtener_dolar()
    ventas = cargar_ventas()
    inventario = cargar_inventario()

    filas = []
    for v in ventas:
        cliente = str(v.get("cliente") or v.get("nombre") or "Cliente").strip()
        email = str(v.get("email") or "sin_email@ejemplo.cl").strip()
        ciudad = str(v.get("ciudad") or "Valparaíso").strip()
        prod_raw = str(v.get("producto") or "").strip()
        cant_vendida = int(v.get("cantidad") or v.get("ventas") or 1)

        item_inv = inventario.get(prod_raw.lower())
        if item_inv:
            producto = item_inv["producto"]
            stock_inicial = item_inv["stock_inicial"]
            precio_unit = item_inv["precio_unitario"]
        else:
            producto = prod_raw or "Producto General"
            stock_inicial = max(cant_vendida, 5)
            precio_unit = int(v.get("precio") or 100000)

        stock_final = max(0, stock_inicial - cant_vendida)
        monto_clp = cant_vendida * precio_unit
        monto_usd = round(monto_clp / valor_dolar, 2)
        alerta_recompra = "SÍ (CRÍTICO)" if stock_final <= 2 else "NO"

        filas.append({
            "cliente": cliente,
            "email": email,
            "ciudad": ciudad,
            "producto": producto,
            "stock_inicial": stock_inicial,
            "ventas": cant_vendida,
            "stock_final": stock_final,
            "monto_clp": monto_clp,
            "valor_dolar_ref": round(valor_dolar, 2),
            "monto_usd": monto_usd,
            "alerta_recompra": alerta_recompra,
        })

    df_out = pd.DataFrame(filas)
    df_ref = pd.DataFrame([{
        "fuente": fuente_dolar,
        "endpoint": MINDICADOR_URL,
        "valor_dolar_ref": round(valor_dolar, 2),
        "fecha_indicador": fecha_api,
    }])

    with pd.ExcelWriter(REPORTE_EXCEL_FILE, engine="openpyxl") as writer:
        df_out.to_excel(writer, sheet_name="Ventas_Inventario", index=False)
        df_ref.to_excel(writer, sheet_name="Referencia_Dolar", index=False)

    print(f"[EXCEL] Generado {REPORTE_EXCEL_FILE} con {len(df_out)} filas.")
    return filas


def insertar_postgres(filas):
    conn = psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=int(os.getenv("PG_PORT", "5432")),
        dbname=os.getenv("PG_DB"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD"),
    )
    sql = """
        INSERT INTO ventas_inventario (
            cliente, email, ciudad, producto,
            stock_inicial, ventas, stock_final,
            monto_clp, valor_dolar_ref, monto_usd, alerta_recompra
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    try:
        with conn:
            with conn.cursor() as cur:
                for f in filas:
                    cur.execute(sql, (
                        f["cliente"],
                        f["email"],
                        f["ciudad"],
                        f["producto"],
                        f["stock_inicial"],
                        f["ventas"],
                        f["stock_final"],
                        f["monto_clp"],
                        f["valor_dolar_ref"],
                        f["monto_usd"],
                        f["alerta_recompra"],
                    ))
        print(f"[POSTGRES] Insertados {len(filas)} registros en ventas_inventario.")
    except Exception as e:
        print(f"[POSTGRES ERROR] {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    resultado = procesar_datos()
    insertar_postgres(resultado)