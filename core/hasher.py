"""
hasher.py
Construcción de la cadena canónica y cálculo del hash SHA-256 (FIPS 180-4).

Criterio de canonicalización (memoria, sección 6.3):
  * seis campos en orden fijo: sorteo_id, operador_id, region, fecha_sorteo,
    tipo_juego y numeros_ganadores;
  * separados por el carácter «|», sin espacios alrededor de los separadores;
  * fecha en ISO 8601 con zona horaria UTC (AAAA-MM-DDTHH:MM:SSZ);
  * números ganadores en orden ascendente, con dos dígitos, separados también por «|».

Ejemplo:
  KENO-2026-04-23-001|OP-KENO-R1|REGION_1|2026-04-23T15:00:00Z|KENO|02|07|11|24|31|38

El criterio es inmutable: cambiarlo rompe la verificabilidad de todo el histórico.
"""
import hashlib
import re
from datetime import datetime, timezone

SEPARADOR = "|"
CAMPOS_TEXTO_ANTES_DE_FECHA = ["sorteo_id", "operador_id", "region"]
CAMPOS_OBLIGATORIOS = ["sorteo_id", "operador_id", "region", "fecha_sorteo",
                       "tipo_juego", "numeros_ganadores"]


def validar_datos(datos: dict) -> list:
    """Devuelve la lista de campos obligatorios vacíos o ausentes."""
    faltantes = []
    for campo in CAMPOS_OBLIGATORIOS:
        valor = datos.get(campo)
        if valor is None or (isinstance(valor, (str, list, tuple)) and len(valor) == 0) \
                or (isinstance(valor, str) and not valor.strip()):
            faltantes.append(campo)
    return faltantes


def normalizar_fecha(valor) -> str:
    """Devuelve la fecha en ISO 8601 UTC. Una fecha sin zona horaria se interpreta como UTC."""
    if isinstance(valor, datetime):
        dt = valor
    else:
        texto = str(valor).strip()
        if texto.endswith(("Z", "z")):
            texto = texto[:-1] + "+00:00"
        dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalizar_numeros(valor) -> list:
    """Números ganadores en orden ascendente y con dos dígitos (p. ej. ['02', '07', '11'])."""
    if isinstance(valor, (list, tuple)):
        partes = [str(v) for v in valor]
    else:
        partes = [p for p in re.split(r"[,;|\s]+", str(valor).strip()) if p]
    if not partes:
        raise ValueError("No hay números ganadores")
    try:
        numeros = [int(p) for p in partes]
    except ValueError:
        raise ValueError("Los números ganadores deben ser enteros separados por comas")
    if any(n < 0 or n > 99 for n in numeros):
        raise ValueError("Los números ganadores deben estar entre 0 y 99")
    if len(set(numeros)) != len(numeros):
        raise ValueError("Hay números ganadores repetidos")
    return [f"{n:02d}" for n in sorted(numeros)]


def _texto(datos: dict, campo: str) -> str:
    valor = str(datos.get(campo, "")).strip()
    if not valor:
        raise ValueError(f"Campo obligatorio vacío: {campo}")
    if SEPARADOR in valor:
        raise ValueError(f"El campo {campo} no puede contener el carácter «{SEPARADOR}»")
    return valor


def construir_cadena_canonica(datos: dict) -> str:
    partes = [_texto(datos, c) for c in CAMPOS_TEXTO_ANTES_DE_FECHA]
    partes.append(normalizar_fecha(datos.get("fecha_sorteo", "")))
    partes.append(_texto(datos, "tipo_juego"))
    partes.extend(normalizar_numeros(datos.get("numeros_ganadores", "")))
    return SEPARADOR.join(partes)


def calcular_hash(cadena_canonica: str) -> str:
    return hashlib.sha256(cadena_canonica.encode("utf-8")).hexdigest()


def certificar_sorteo(datos: dict) -> dict:
    cadena = construir_cadena_canonica(datos)
    return {
        "cadena_canonica": cadena,
        "hash_sha256": calcular_hash(cadena),
        "timestamp_certificacion": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
