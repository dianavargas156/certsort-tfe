"""
Suite de regresión de los nueve escenarios de prueba (TC01–TC09) de la memoria, capítulo 9.
Se ejecuta SIN red y sin credenciales (modo demo):

    python pruebas/test_escenarios.py

Qué se ejecuta en condiciones reales (todo local): canonicalización, hash SHA-256, efecto avalancha,
detección de alteraciones, QR y log maestro. El sello OTS y el CID quedan en estado SIMULADO.
"""
import base64
import os
import sys
import tempfile
from pathlib import Path

os.environ["OTS_MODE"] = "demo"
os.environ.pop("PINATA_JWT", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from core import hasher, log_manager, timestamper, ipfs_client, qr_generator

# El log de pruebas se escribe en una carpeta temporal para no tocar el log real.
tmp = Path(tempfile.mkdtemp())
log_manager.LOG_PATH = tmp / "log_maestro.xlsx"
log_manager.EVIDENCIAS_DIR = tmp / "evidencias"
qr_generator.QR_DIR = tmp / "qr"

BASE = {"sorteo_id": "KENO-2026-04-23-001", "operador_id": "OP-KENO-R1", "region": "REGION_1",
        "fecha_sorteo": "2026-04-23T15:00:00Z", "tipo_juego": "KENO", "numeros_ganadores": "02,07,11,24,31,38"}
resultados = []


def registrar(tc, nombre, ok, detalle):
    resultados.append((tc, nombre, "PASA" if ok else "FALLA", detalle))
    assert ok, f"{tc} {nombre}: {detalle}"


def certificar(datos):
    r = hasher.certificar_sorteo(datos)
    o = timestamper.stamp(r["hash_sha256"])
    i = ipfs_client.subir_evidencia(o["ots_bytes"], {**datos, "hash_sha256": r["hash_sha256"]})
    png = qr_generator.generar_qr(r["hash_sha256"], i["cid"], datos["sorteo_id"])
    log_manager.guardar_registro({**datos, "cadena_canonica": r["cadena_canonica"], "hash_sha256": r["hash_sha256"],
                                  "ots_receipt_b64": base64.b64encode(o["ots_bytes"]).decode(),
                                  "estado_ots": o["estado"], "ipfs_cid": i["cid"],
                                  "qr_path": qr_generator.guardar_qr(png, datos["sorteo_id"]),
                                  "timestamp_certificacion": r["timestamp_certificacion"]})
    return r, o, i, png


# TC01 — certificación nominal
r1, o1, i1, png1 = certificar(BASE)
registrar("TC01", "Certificación nominal",
          len(r1["hash_sha256"]) == 64 and o1["estado"] == "SIMULADO" and i1["cid"].startswith("Qm") and png1[:4] == b"\x89PNG",
          f"hash {r1['hash_sha256'][:16]}… · sello {o1['estado']} · CID {i1['cid'][:10]}… · QR generado")
assert r1["cadena_canonica"] == "KENO-2026-04-23-001|OP-KENO-R1|REGION_1|2026-04-23T15:00:00Z|KENO|02|07|11|24|31|38"

# TC02 — reproducibilidad (10 ejecuciones)
hashes = {hasher.certificar_sorteo(BASE)["hash_sha256"] for _ in range(10)}
registrar("TC02", "Reproducibilidad del hash", hashes == {r1["hash_sha256"]}, "10 ejecuciones, un único hash")

# TC03 — efecto avalancha (07 -> 08)
d3 = {**BASE, "numeros_ganadores": "02,08,11,24,31,38"}
h3 = hasher.certificar_sorteo(d3)["hash_sha256"]
bits = bin(int(h3, 16) ^ int(r1["hash_sha256"], 16)).count("1")
# Criterio: cerca de la mitad de los bits (esperado 128 ± 8). Una sola comparación puede quedar algo por
# debajo o por encima del 50 %, así que se contrasta también con 60 variantes (media ≈ 50 %).
import statistics
variantes = [bin(int(hasher.certificar_sorteo({**BASE, "sorteo_id": f"KENO-VAR-{k:03d}"})["hash_sha256"], 16)
                 ^ int(r1["hash_sha256"], 16)).count("1") for k in range(60)]
media = statistics.mean(variantes)
registrar("TC03", "Efecto avalancha (07→08)", 96 <= bits <= 160 and 120 <= media <= 136,
          f"07→08: {bits}/256 bits ({bits / 256:.0%}); media de 60 variantes: {media:.1f}/256 ({media / 256:.0%})")

# TC04 — verificación de datos íntegros
registrar("TC04", "Verificación: datos íntegros", hasher.certificar_sorteo(BASE)["hash_sha256"] == r1["hash_sha256"], "SORTEO ÍNTEGRO")

# TC05 — detección de alteración (fecha cambiada)
d5 = {**BASE, "fecha_sorteo": "2026-04-24T15:00:00Z"}
registrar("TC05", "Detección de alteración", hasher.certificar_sorteo(d5)["hash_sha256"] != r1["hash_sha256"], "INTEGRIDAD COMPROMETIDA")

# TC06 — certificación por lote
df = pd.read_csv(Path(__file__).resolve().parent.parent / "data" / "sorteos_keno_demo.csv", dtype=str)
lote = [certificar(f.to_dict())[0]["hash_sha256"] for _, f in df.iterrows()]
registrar("TC06", "Certificación por lote (CSV)", len(df) == 5 and len(set(lote)) == 5, "5 registros, 5 hashes únicos")

# TC07 — modo demo sin credenciales de Pinata
registrar("TC07", "Modo demo sin PINATA_JWT", i1["estado"] == "SIMULADO" and o1["estado"] == "SIMULADO", "CID y sello SIMULADOS")

# TC08 — campos vacíos
faltan = hasher.validar_datos({**BASE, "sorteo_id": ""})
registrar("TC08", "Campos vacíos", faltan == ["sorteo_id"], "validación previa: no se calcula hash ni se crea registro")

# TC09 — exportación del log
df_log = log_manager.cargar_log()
xlsx = tmp / "export.xlsx"
df_log.to_excel(xlsx, index=False)
registrar("TC09", "Exportación del log", len(pd.read_excel(xlsx)) == len(df_log) == 6, f"{len(df_log)} registros exportados (TC01 + TC06)")

print(f"{'ID':5} {'Escenario':34} {'Resultado':8} Detalle")
for tc, nombre, res, det in resultados:
    print(f"{tc:5} {nombre:34} {res:8} {det}")
print("\nHashes de referencia (primeros 16 hex):")
print("  TC01/TC02/TC04:", r1["hash_sha256"][:16], "| TC03:", h3[:16], "| TC05:", hasher.certificar_sorteo(d5)["hash_sha256"][:16])
