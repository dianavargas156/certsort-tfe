"""
qr_generator.py
Código QR de verificación: embebe el hash SHA-256, el CID de IPFS y la URL de verificación.
Librería: qrcode[pil] (sin dependencias de sistema).

Advertencia (memoria, sección 10.3): el QR es solo un vehículo de conveniencia. La confianza
reside en la matemática del hash y del sello, no en el QR: hay que verificar el hash, el sello
.ots y que la URL pertenezca al dominio oficial del operador o del regulador.
"""
import io
import os
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw

QR_DIR = Path(__file__).resolve().parent.parent / "qr"


def _base_url() -> str:
    return os.environ.get("VERIFY_BASE_URL", "https://verify.opentimestamps.org").rstrip("/")


def generar_qr(hash_sha256: str, cid_ipfs: str, sorteo_id: str) -> bytes:
    url = f"{_base_url()}/?hash={hash_sha256}"
    contenido = f"SORTEO:{sorteo_id}|HASH:{hash_sha256}|IPFS:{cid_ipfs or 'sin_cid'}|VERIFY:{url}"
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=8, border=3)
    qr.add_data(contenido)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#00566C", back_color="white").convert("RGB")
    ancho, alto = img.size
    final = Image.new("RGB", (ancho, alto + 36), "white")
    final.paste(img, (0, 0))
    ImageDraw.Draw(final).text((ancho // 2, alto + 14), f"Sorteo: {sorteo_id}",
                               fill="#00566C", anchor="mm")
    buf = io.BytesIO()
    final.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def guardar_qr(png: bytes, sorteo_id: str) -> str:
    """Guarda el PNG y devuelve su ruta relativa (campo qr_path del esquema)."""
    QR_DIR.mkdir(exist_ok=True)
    seguro = "".join(c if c.isalnum() or c in "-_" else "_" for c in sorteo_id)
    ruta = QR_DIR / f"qr_{seguro}.png"
    ruta.write_bytes(png)
    return f"qr/{ruta.name}"
