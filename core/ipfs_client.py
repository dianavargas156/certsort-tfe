"""
ipfs_client.py
Sube la evidencia (.ots) a IPFS mediante la API de Pinata (petición multipart/form-data).
Credencial: variable de entorno PINATA_JWT (nunca en el código fuente).
Sin credencial el módulo genera un CID simulado con formato válido y estado SIMULADO.
"""
import hashlib
import json
import os

import requests

PINATA_URL = "https://api.pinata.cloud/pinning/pinFileToIPFS"
IPFS_GATEWAY = "https://gateway.pinata.cloud/ipfs/"
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _base58(datos: bytes) -> str:
    n = int.from_bytes(datos, "big")
    out = ""
    while n > 0:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(datos) - len(datos.lstrip(b"\0"))) + out


def cid_simulado(contenido: bytes) -> str:
    """CIDv0 con formato válido (multihash SHA-256 en base58, empieza por 'Qm')."""
    return _base58(b"\x12\x20" + hashlib.sha256(contenido).digest())


def subir_evidencia(ots_bytes: bytes, metadata: dict, jwt: str = None) -> dict:
    jwt = jwt or os.environ.get("PINATA_JWT", "").strip()
    nombre = f"sorteo_{metadata.get('sorteo_id', 'desconocido')}.ots"
    if not jwt:
        cid = cid_simulado(ots_bytes)
        return {"cid": cid, "url_ipfs": f"{IPFS_GATEWAY}{cid}", "nombre_archivo": nombre,
                "estado": "SIMULADO", "error": "Sin PINATA_JWT: CID simulado (modo demo)."}
    try:
        meta = json.dumps({"name": nombre, "keyvalues": {
            k: str(metadata.get(k, "")) for k in ("sorteo_id", "hash_sha256", "fecha_sorteo", "operador_id")}})
        r = requests.post(PINATA_URL,
                          files={"file": (nombre, ots_bytes, "application/octet-stream")},
                          data={"pinataMetadata": meta},
                          headers={"Authorization": f"Bearer {jwt}"}, timeout=30)
        if r.status_code == 200:
            cid = r.json().get("IpfsHash")
            return {"cid": cid, "url_ipfs": f"{IPFS_GATEWAY}{cid}", "nombre_archivo": nombre,
                    "estado": "SUBIDO", "error": None}
        return {"cid": "", "url_ipfs": "", "nombre_archivo": nombre, "estado": "ERROR",
                "error": f"HTTP {r.status_code}: {r.text[:200]}"}
    except Exception as e:
        return {"cid": "", "url_ipfs": "", "nombre_archivo": nombre, "estado": "ERROR", "error": str(e)}
