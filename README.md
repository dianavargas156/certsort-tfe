# CertSort — Sistema de Certificación de Integridad para Sorteos y Tiquetes

Prototipo web del Trabajo Fin de Estudio *«Sistema de Certificación de Integridad para Sorteos y Tiquetes
mediante Sellado Temporal Blockchain y Prototipo Web Funcional con OpenTimestamps e IPFS»*
(UNIR, 2026). Autores: Diana Catalina Vargas Duque y Henry Hernández Gómez. Director: Yeray Mezquita Martín.

Este README es la versión operativa del Anexo B de la memoria. Licencia: MIT (ver `LICENSE`).

## Requisitos previos
Python 3.10 o superior, `pip` y acceso a internet para instalar las dependencias. El **modo demo** no necesita
credenciales; el **modo real** necesita una cuenta de Pinata y su token JWT.

## Instalación y ejecución
1. Clonar el repositorio.
2. Crear y activar un entorno virtual: `python -m venv .venv` y `source .venv/bin/activate`.
3. Instalar las dependencias: `pip install -r requirements.txt`.
4. Copiar `.env.example` como `.env`. Para el modo real, asignar el token en `PINATA_JWT`; para el modo demo,
   dejar la variable vacía (o poner `OTS_MODE=demo` para no contactar con los calendarios de OpenTimestamps).
5. Lanzar la aplicación: `streamlit run app.py` (abre la interfaz en el navegador local).

También puede publicarse en Streamlit Community Cloud conectando este repositorio, sin instalación local.

## Uso de las tres pantallas
- **Certificar sorteo (pantalla 1).** Cargar `data/sorteos_keno_demo.csv` o introducir manualmente los seis campos.
  Se revisan los datos en el paso de confirmación (cadena canónica y hash), se confirma y se comprueba en pantalla
  el hash, el estado del sello, el CID y el código QR descargable. El registro se añade al log maestro.
- **Verificar integridad (pantalla 2).** Introducir los datos del sorteo (o el contenido del QR); el sistema recalcula
  el hash, lo compara con el registrado y muestra *SORTEO ÍNTEGRO* o *INTEGRIDAD COMPROMETIDA*. El sello `.ots` también
  puede comprobarse en <https://verify.opentimestamps.org>.
- **Dashboard (pantalla 3).** Consulta del log maestro con filtros por estado, tipo de juego y operador, y exportación
  a Excel o CSV. El botón «Actualizar sellos pendientes» completa los sellos que ya están anclados en Bitcoin.

## Formato de los datos de entrada
El CSV debe contener `sorteo_id`, `operador_id`, `region`, `fecha_sorteo` (ISO 8601, UTC), `tipo_juego` y
`numeros_ganadores` (esquema de la Tabla 7 y canonicalización de la sección 6.3 de la memoria). Cadena canónica de ejemplo:

```
KENO-2026-04-23-001|OP-KENO-R1|REGION_1|2026-04-23T15:00:00Z|KENO|02|07|11|24|31|38
```

## Pruebas (escenarios TC01–TC09)
```
python pruebas/test_escenarios.py
```
Se ejecutan sin red ni credenciales. Reproducen los resultados del Capítulo 9, salvo los identificadores dependientes
del entorno (rutas y marcas de tiempo). Los hashes reales de la cadena de ejemplo son los que imprime la prueba
(por ejemplo, `563c3576781ef738…` para TC01); ver la fe de erratas de la Tabla 12.

## Estructura
| Ruta | Descripción |
| --- | --- |
| `app.py` | Aplicación web Streamlit |
| `core/hasher.py` | Cadena canónica y hash SHA-256 |
| `core/timestamper.py` | Sellado OpenTimestamps y ciclo asíncrono (sellar, esperar, completar) |
| `core/ipfs_client.py` | Subida de evidencias a IPFS mediante Pinata |
| `core/qr_generator.py` | Códigos QR verificables |
| `core/log_manager.py` | Log maestro en Excel |
| `data/sorteos_keno_demo.csv` | Datos simulados de ejemplo |
| `pruebas/test_escenarios.py` | Suite de los nueve escenarios |

## Modo demo y modo real
Sin `PINATA_JWT`, el CID se simula con formato válido; con `OTS_MODE=demo`, el sello también. El campo `estado_ots`
(`PENDIENTE`, `CONFIRMADO`, `SIMULADO`, `ERROR`) permite distinguir qué se demostró en condiciones reales y qué en simulación.
