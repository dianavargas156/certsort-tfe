# CertSort — prototipo alineado con la memoria del TFE

Sistema de Certificación de Integridad para Sorteos y Tiquetes mediante sellado temporal Blockchain
(SHA-256 + OpenTimestamps/Bitcoin + IPFS/Pinata + QR + log maestro en Excel).

Esta versión sigue la memoria depositada: cadena canónica de 6 campos separados por `|`, fecha ISO 8601 UTC,
números en orden ascendente con dos dígitos, esquema de 14 campos del log (Tabla 7), estados
PENDIENTE / CONFIRMADO / SIMULADO / ERROR y protocolo de verificación en tres comprobaciones.

## Instalación y ejecución
```
pip install -r requirements.txt
cp .env.example .env        # opcional: PINATA_JWT para IPFS real; OTS_MODE=demo para trabajar sin red
streamlit run app.py
```
## Pruebas (sin red ni credenciales)
```
python pruebas/test_escenarios.py     # TC01–TC09
```
## Estructura
- `app.py` — 3 pantallas: Certificar, Verificar integridad, Dashboard
- `core/hasher.py` — canonicalización y SHA-256
- `core/timestamper.py` — sello, upgrade y verificación OpenTimestamps
- `core/ipfs_client.py` — evidencia en IPFS (Pinata, JWT)
- `core/qr_generator.py`, `core/log_manager.py`
- `data/sorteos_keno_demo.csv` — datos de demostración (el primero es el ejemplo de la memoria)

## Alcance de las pruebas
Verificado localmente: hash, validaciones, log, QR, interfaz y el ciclo stamp/upgrade contra un calendario simulado.
No verificado desde el entorno de desarrollo: calendarios OpenTimestamps reales, consulta al explorador de bloques y Pinata.
