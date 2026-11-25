"""
log_manager.py
Log maestro de certificaciones en Excel (pandas + openpyxl). Esquema de la Tabla 7 de la memoria.

El log es un registro de eventos de certificación: cada certificación añade una fila y nunca se
sobrescribe ninguna. Certificar un registro corregido (fe de erratas) añade una fila nueva y el
registro original se conserva, porque lo anclado en Bitcoin no puede eliminarse.
"""
import base64
import threading
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_PATH = BASE_DIR / "data" / "log_maestro.xlsx"
EVIDENCIAS_DIR = BASE_DIR / "evidencias"
LOG_COLUMNS = [
    "sorteo_id", "operador_id", "region", "fecha_sorteo", "tipo_juego", "numeros_ganadores",
    "hash_sha256", "cadena_canonica", "ots_receipt_b64", "estado_ots", "bitcoin_block",
    "ipfs_cid", "qr_path", "timestamp_certificacion",
]
_lock = threading.Lock()


def cargar_log() -> pd.DataFrame:
    if LOG_PATH.exists():
        try:
            df = pd.read_excel(LOG_PATH, dtype=str).fillna("")
            for col in LOG_COLUMNS:
                if col not in df.columns:
                    df[col] = ""
            return df[LOG_COLUMNS]
        except Exception:
            pass
    return pd.DataFrame(columns=LOG_COLUMNS)


def _escribir(df: pd.DataFrame) -> bool:
    try:
        LOG_PATH.parent.mkdir(exist_ok=True)
        df.to_excel(LOG_PATH, index=False)
        return True
    except Exception:
        return False


def guardar_registro(registro: dict) -> bool:
    """Añade una fila al log maestro (nunca sobrescribe)."""
    fila = {c: str(registro.get(c, "")) for c in LOG_COLUMNS}
    with _lock:
        df = pd.concat([cargar_log(), pd.DataFrame([fila])], ignore_index=True)
        return _escribir(df)


def actualizar_estado_ots(sorteo_id: str, hash_sha256: str, ots_previo_b64: str, estado: str,
                          ots_bytes: bytes = None, bitcoin_block="") -> bool:
    """Paso incremental PENDIENTE -> CONFIRMADO tras el upgrade (la fila se identifica por su recibo .ots previo)."""
    with _lock:
        df = cargar_log()
        mask = (df["sorteo_id"] == sorteo_id) & (df["hash_sha256"] == hash_sha256) \
            & (df["ots_receipt_b64"] == ots_previo_b64)
        if not mask.any():
            return False
        df.loc[mask, "estado_ots"] = estado
        if ots_bytes:
            df.loc[mask, "ots_receipt_b64"] = base64.b64encode(ots_bytes).decode()
        if bitcoin_block != "":
            df.loc[mask, "bitcoin_block"] = str(bitcoin_block)
        return _escribir(df)


def pendientes() -> pd.DataFrame:
    df = cargar_log()
    return df[df["estado_ots"] == "PENDIENTE"]


def guardar_copia_local(sorteo_id: str, ots_bytes: bytes) -> str:
    """Segunda copia del .ots en el servidor del operador (política de doble copia)."""
    EVIDENCIAS_DIR.mkdir(exist_ok=True)
    seguro = "".join(c if c.isalnum() or c in "-_" else "_" for c in sorteo_id)
    ruta = EVIDENCIAS_DIR / f"{seguro}.ots"
    ruta.write_bytes(ots_bytes)
    return f"evidencias/{ruta.name}"


def obtener_estadisticas() -> dict:
    df = cargar_log()
    cuenta = lambda e: int((df["estado_ots"] == e).sum())
    return {"total": len(df), "confirmados": cuenta("CONFIRMADO"), "pendientes": cuenta("PENDIENTE"),
            "simulados": cuenta("SIMULADO"), "error": cuenta("ERROR")}
