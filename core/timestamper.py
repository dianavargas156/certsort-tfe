"""
timestamper.py
Sellado temporal sobre Bitcoin con el protocolo OpenTimestamps (Todd, 2016).

Gestiona el ciclo asíncrono completo con la librería de OpenTimestamps
(opentimestamps-client / python-opentimestamps):
    stamp()    -> envía el hash a los calendarios y devuelve el recibo parcial (PENDIENTE)
    upgrade()  -> pasado el bloque (~60 min) completa el recibo con la atestación de Bitcoin (CONFIRMADO)
    verificar_en_bitcoin() -> comprueba el sello contra la cabecera del bloque

Si los calendarios no están disponibles, o si OTS_MODE=demo, el sellado cae a modo demo de forma
EXPLÍCITA (estado SIMULADO) para que ninguna evidencia simulada se confunda con una real.
"""
import os
import urllib.request
from datetime import datetime, timezone

try:
    from opentimestamps.core.timestamp import Timestamp, DetachedTimestampFile
    from opentimestamps.core.op import OpSHA256, OpAppend
    from opentimestamps.core.notary import PendingAttestation, BitcoinBlockHeaderAttestation
    from opentimestamps.core.serialize import BytesSerializationContext, BytesDeserializationContext
    from opentimestamps.calendar import RemoteCalendar, CommitmentNotFoundError
    HAY_OTS = True
except ImportError:  # la app sigue funcionando en modo demo si falta la librería
    HAY_OTS = False

ESTADOS = ("PENDIENTE", "CONFIRMADO", "SIMULADO", "ERROR")
CALENDARIOS_POR_DEFECTO = [
    "https://alice.btc.calendar.opentimestamps.org",
    "https://bob.btc.calendar.opentimestamps.org",
    "https://finney.calendar.eternitywall.com",
]
URI_SIMULADA = "https://simulado.invalid/modo-demo"
BLOCK_EXPLORER = "https://blockstream.info/api"


def _calendarios() -> list:
    env = os.environ.get("OTS_CALENDAR_URL", "").strip()
    if env:
        return [c.strip() for c in env.split(",") if c.strip()]
    return CALENDARIOS_POR_DEFECTO


def _ahora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _serializar(detached) -> bytes:
    ctx = BytesSerializationContext()
    detached.serialize(ctx)
    return ctx.getbytes()


def _deserializar(ots_bytes: bytes):
    return DetachedTimestampFile.deserialize(BytesDeserializationContext(ots_bytes))


def _recorrer(timestamp):
    yield timestamp
    for sub in timestamp.ops.values():
        yield from _recorrer(sub)


def _construir(hash_hex: str):
    """Estructura OTS: hash -> (+nonce) -> SHA-256. Devuelve (archivo, punta del árbol)."""
    detached = DetachedTimestampFile(OpSHA256(), Timestamp(bytes.fromhex(hash_hex)))
    con_nonce = detached.timestamp.ops.add(OpAppend(os.urandom(16)))
    punta = con_nonce.ops.add(OpSHA256())
    return detached, punta


def _simulado(hash_hex: str, motivo: str) -> dict:
    if HAY_OTS:
        detached, punta = _construir(hash_hex)
        punta.attestations.add(PendingAttestation(URI_SIMULADA))
        ots = _serializar(detached)
    else:
        ots = b"\x00OpenTimestamps\x00\x00Proof\x00" + bytes.fromhex(hash_hex)
    return {"estado": "SIMULADO", "calendario_usado": "modo_demo", "ots_bytes": ots,
            "timestamp_envio": _ahora(), "error": motivo}


def stamp(hash_hex: str) -> dict:
    """Envía el hash a los calendarios OTS. Devuelve el recibo parcial (estado PENDIENTE)."""
    if os.environ.get("OTS_MODE", "").strip().lower() == "demo":
        return _simulado(hash_hex, "Modo demo configurado (OTS_MODE=demo).")
    if not HAY_OTS:
        return _simulado(hash_hex, "Librería opentimestamps no instalada. Modo demo activado.")

    detached, punta = _construir(hash_hex)
    usados, errores = [], []
    for url in _calendarios():
        try:
            punta.merge(RemoteCalendar(url).submit(punta.msg, timeout=15))
            usados.append(url)
        except Exception as e:  # calendario caído o respuesta inválida: se prueba el siguiente
            errores.append(f"{url}: {e}")
    if not usados:
        return _simulado(hash_hex, "Calendarios no disponibles (" + "; ".join(errores)
                         + "). Modo demo activado; el registro queda marcado para reintento.")
    return {"estado": "PENDIENTE", "calendario_usado": ", ".join(usados),
            "ots_bytes": _serializar(detached), "timestamp_envio": _ahora(),
            "error": ("; ".join(errores) or None)}


def _bloques(timestamp) -> list:
    return sorted(a.height for _, a in timestamp.all_attestations()
                  if isinstance(a, BitcoinBlockHeaderAttestation))


def inspeccionar(ots_bytes: bytes) -> dict:
    """Describe el sello: estado, bloques de Bitcoin atestados y calendarios pendientes."""
    if not HAY_OTS:
        return {"estado": "ERROR", "bloques": [], "pendientes": [], "error": "Librería no instalada"}
    try:
        detached = _deserializar(ots_bytes)
    except Exception as e:
        return {"estado": "ERROR", "bloques": [], "pendientes": [], "error": f"Archivo .ots inválido: {e}"}
    pend = [a.uri for _, a in detached.timestamp.all_attestations() if isinstance(a, PendingAttestation)]
    bloques = _bloques(detached.timestamp)
    if bloques:
        estado = "CONFIRMADO"
    elif pend and all(u == URI_SIMULADA for u in pend):
        estado = "SIMULADO"
    else:
        estado = "PENDIENTE"
    return {"estado": estado, "bloques": bloques, "pendientes": pend, "error": None,
            "hash": detached.file_digest.hex()}


def upgrade(ots_bytes: bytes) -> dict:
    """Intenta completar el sello con la atestación del bloque de Bitcoin (operación 'upgrade')."""
    info = inspeccionar(ots_bytes)
    if info["estado"] in ("ERROR", "SIMULADO", "CONFIRMADO"):
        return {"estado": info["estado"], "ots_bytes": ots_bytes,
                "bitcoin_block": (info["bloques"][0] if info["bloques"] else ""), "error": info["error"]}
    detached = _deserializar(ots_bytes)
    errores = []
    for sub in _recorrer(detached.timestamp):
        for att in tuple(sub.attestations):
            if isinstance(att, PendingAttestation) and att.uri != URI_SIMULADA:
                try:
                    sub.merge(RemoteCalendar(att.uri).get_timestamp(sub.msg, timeout=20))
                except CommitmentNotFoundError:
                    errores.append(f"{att.uri}: el bloque aún no está confirmado")
                except Exception as e:
                    errores.append(f"{att.uri}: {e}")
    bloques = _bloques(detached.timestamp)
    if bloques:
        return {"estado": "CONFIRMADO", "ots_bytes": _serializar(detached),
                "bitcoin_block": bloques[0], "error": None}
    return {"estado": "PENDIENTE", "ots_bytes": ots_bytes, "bitcoin_block": "",
            "error": "Bloque aún no confirmado (~60 min desde la certificación)."
                     + (" " + "; ".join(errores) if errores else "")}


def _get(url: str, timeout: int = 15) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "certsort"}),
                                timeout=timeout) as r:
        return r.read().decode().strip()


def verificar_en_bitcoin(ots_bytes: bytes, hash_hex: str) -> dict:
    """
    Verificación del sello. 'valido' puede ser:
      True  -> el sello corresponde al hash y la raíz anclada coincide con la cabecera del bloque;
      False -> el sello no corresponde al hash, es inválido, es simulado o aún está pendiente;
      None  -> no concluyente (p. ej. sin conexión al explorador de bloques): NO se da por válido.
    """
    info = inspeccionar(ots_bytes)
    if info["estado"] == "ERROR":
        return {"valido": False, "estado": "ERROR", "bloque_bitcoin": None, "error": info["error"]}
    if info.get("hash", "").lower() != hash_hex.strip().lower():
        return {"valido": False, "estado": info["estado"], "bloque_bitcoin": None,
                "error": "El sello .ots NO corresponde a este hash."}
    if info["estado"] == "SIMULADO":
        return {"valido": False, "estado": "SIMULADO", "bloque_bitcoin": None,
                "error": "Sello simulado (modo demo): no tiene valor probatorio."}
    if info["estado"] == "PENDIENTE":
        return {"valido": False, "estado": "PENDIENTE", "bloque_bitcoin": None,
                "error": "Sello pendiente: aún no hay atestación de Bitcoin (~60 min). Ejecuta el upgrade."}
    detached = _deserializar(ots_bytes)
    try:
        for msg, att in detached.timestamp.all_attestations():
            if isinstance(att, BitcoinBlockHeaderAttestation):
                bhash = _get(f"{BLOCK_EXPLORER}/block-height/{att.height}")
                cabecera = bytes.fromhex(_get(f"{BLOCK_EXPLORER}/block/{bhash}/header"))
                if msg == cabecera[36:68]:   # raíz de Merkle de la cabecera (80 bytes)
                    ts = datetime.fromtimestamp(int.from_bytes(cabecera[68:72], "little"), timezone.utc)
                    return {"valido": True, "estado": "CONFIRMADO", "bloque_bitcoin": att.height,
                            "timestamp_bloque": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "error": None}
        return {"valido": False, "estado": "CONFIRMADO", "bloque_bitcoin": info["bloques"][0],
                "error": "La raíz anclada no coincide con la cabecera del bloque."}
    except Exception as e:
        return {"valido": None, "estado": "CONFIRMADO", "bloque_bitcoin": info["bloques"][0],
                "error": f"No concluyente (sin acceso al explorador de bloques: {e}). "
                         "Verifica con verify.opentimestamps.org o con un nodo Bitcoin propio."}
