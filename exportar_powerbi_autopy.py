import ctypes
import ctypes.wintypes
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

import autopy

BASE_DIR = Path(r"C:\Users\Akerux\OneDrive\Documentos\GitHub\Proyecto-n8n")
PBIX_PATH = BASE_DIR / "Reporte_Ventas.pbix"
PDF_OUTPUT = BASE_DIR / "Reporte_Ventas_Diario.pdf"
COORDS_FILE = BASE_DIR / "coordenadas_autopy.json"

ESPERA_TIMEOUT_ABRIR = 90
ESPERA_ACTUALIZAR = 15
ESPERA_EXPORTAR = 15

# Configuración explícita de tipos Win32 API para evitar truncamiento de punteros en 64 bits
user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = ctypes.wintypes.HWND
user32.GetWindowTextLengthW.argtypes = [ctypes.wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [ctypes.wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [ctypes.wintypes.HWND]
user32.IsWindowVisible.restype = ctypes.wintypes.BOOL
user32.ShowWindow.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = ctypes.wintypes.BOOL
user32.SetForegroundWindow.argtypes = [ctypes.wintypes.HWND]
user32.SetForegroundWindow.restype = ctypes.wintypes.BOOL


def ventana_activa() -> str:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buff = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buff, length + 1)
    return buff.value


def esperar_y_enfocar_pbi(timeout: int = ESPERA_TIMEOUT_ABRIR) -> bool:
    EnumWindowsProc = ctypes.WINFUNCTYPE(
        ctypes.c_bool,
        ctypes.wintypes.HWND,
        ctypes.wintypes.LPARAM,
    )
    ventanas_ignoradas = ("Visual Studio Code", "PowerShell", "Windows Terminal", "Explorador")

    limite = time.time() + timeout
    while time.time() < limite:
        encontrado = {"hwnd": None, "titulo": ""}

        def foreach_window(hwnd, lParam):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    titulo = buff.value

                    if any(ignorada in titulo for ignorada in ventanas_ignoradas):
                        return True

                    if "Power BI Desktop" in titulo or PBIX_PATH.stem in titulo:
                        encontrado["hwnd"] = hwnd
                        encontrado["titulo"] = titulo
                        return False
            return True

        user32.EnumWindows(EnumWindowsProc(foreach_window), 0)
        hwnd = encontrado["hwnd"]

        if hwnd:
            print(f"   Ventana detectada: '{encontrado['titulo']}'")
            # Espera breve para asegurar que termine de renderizar la cinta de opciones
            time.sleep(5)
            # Desbloquea SetForegroundWindow en Windows 10/11 enviando Alt
            autopy.key.tap(autopy.key.Code.ALT)
            time.sleep(0.2)
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
            user32.SetForegroundWindow(hwnd)
            return True

        time.sleep(1)

    return False


def mover_y_clic(x: float, y: float, paso: str):
    print(f"   -> Moviendo cursor a {paso} ({int(x)}, {int(y)})...")
    autopy.mouse.smooth_move(float(x), float(y))
    time.sleep(0.4)
    autopy.mouse.click()


def cerrar_pbi():
    subprocess.run(
        ["taskkill", "/F", "/IM", "PBIDesktop.exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def rescatar_pdf_reciente(inicio_ts: float) -> bool:
    carpetas = [
        Path(os.environ.get("TEMP", "")),
        Path.home() / "Downloads",
        Path.home() / "Documents",
        Path.home() / "OneDrive" / "Documentos",
    ]
    candidatos = []
    for carpeta in carpetas:
        if not carpeta.exists():
            continue
        for pdf in carpeta.rglob("*.pdf"):
            try:
                if pdf.resolve() == PDF_OUTPUT.resolve():
                    continue
                mtime = pdf.stat().st_mtime
                if mtime >= inicio_ts and pdf.stat().st_size > 1000:
                    candidatos.append((mtime, pdf))
            except OSError:
                continue

    if not candidatos:
        return False

    candidatos.sort(reverse=True)
    shutil.copy2(candidatos[0][1], PDF_OUTPUT)
    return True


def ejecutar():
    if not PBIX_PATH.exists():
        raise FileNotFoundError(f"No existe {PBIX_PATH}.")
    if not COORDS_FILE.exists():
        raise FileNotFoundError("Falta coordenadas_autopy.json.")

    with open(COORDS_FILE, "r", encoding="utf-8") as f:
        coords = json.load(f)

    if PDF_OUTPUT.exists():
        PDF_OUTPUT.unlink()

    inicio_ts = time.time()
    print(f"[NUEVO SCRIPT] Abriendo Power BI (espera máxima {ESPERA_TIMEOUT_ABRIR}s)...")
    os.startfile(str(PBIX_PATH))

    if not esperar_y_enfocar_pbi(timeout=ESPERA_TIMEOUT_ABRIR):
        raise RuntimeError(f"No se encontró la ventana de Power BI Desktop abierta tras {ESPERA_TIMEOUT_ABRIR}s.")

    time.sleep(2)
    activa = ventana_activa()
    print(f"   Ventana activa: {activa}")

    if any(x in activa for x in ("Visual Studio Code", "PowerShell", "Windows Terminal")):
        raise RuntimeError("La terminal o VS Code sigue al frente; abortando para evitar clics erróneos.")

    print("Actualizando datos...")
    mover_y_clic(coords["actualizar"][0], coords["actualizar"][1], "Actualizar")
    time.sleep(ESPERA_ACTUALIZAR)

    print("Exportando a PDF...")
    mover_y_clic(coords["archivo"][0], coords["archivo"][1], "Archivo")
    time.sleep(1.5)
    mover_y_clic(coords["exportar"][0], coords["exportar"][1], "Exportar")
    time.sleep(1.5)
    mover_y_clic(coords["exportar_pdf"][0], coords["exportar_pdf"][1], "Exportar a PDF")
    time.sleep(ESPERA_EXPORTAR)

    rescatar_pdf_reciente(inicio_ts)

    activa = ventana_activa()
    if not PDF_OUTPUT.exists() and not any(x in activa for x in ("Visual Studio Code", "PowerShell", "Windows Terminal")):
        autopy.key.toggle(autopy.key.Code.CONTROL, True)
        autopy.key.toggle(autopy.key.Code.SHIFT, True)
        autopy.key.tap("s")
        autopy.key.toggle(autopy.key.Code.SHIFT, False)
        autopy.key.toggle(autopy.key.Code.CONTROL, False)
        time.sleep(2.5)

        autopy.key.type_string(str(PDF_OUTPUT), wpm=240)
        time.sleep(0.5)
        autopy.key.tap(autopy.key.Code.RETURN)
        time.sleep(4)

    print("Cerrando Power BI...")
    cerrar_pbi()

    if not PDF_OUTPUT.exists():
        raise RuntimeError(f"No se generó {PDF_OUTPUT}.")

    print(json.dumps({"status": "ok", "pdf": str(PDF_OUTPUT)}, ensure_ascii=False))


if __name__ == "__main__":
    ejecutar()