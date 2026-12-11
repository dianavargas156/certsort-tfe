"""
app.py — CertSort
Sistema de Certificación de Integridad para Sorteos y Tiquetes (Coljuegos)
Prototipo funcional — TFE UNIR 2026

Pantallas:
  1. Certificar sorteo      (CSV o ingreso manual; confirmación explícita antes de sellar)
  2. Verificar integridad   (recalcula el hash y lo compara con el registrado; verifica el sello .ots)
  3. Dashboard              (log maestro con filtros y exportación a Excel y CSV)

Ejecución:  streamlit run app.py
"""
import base64
import io
import os
from datetime import datetime, time, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

try:  # carga opcional de variables desde .env
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from core import (
    certificar_sorteo, validar_datos, stamp, upgrade, inspeccionar, verificar_en_bitcoin,
    subir_evidencia, generar_qr, guardar_qr,
    cargar_log, guardar_registro, obtener_estadisticas, actualizar_estado_ots, pendientes,
    guardar_copia_local,
)

st.set_page_config(page_title="CertSort — Coljuegos", page_icon="🔐", layout="wide")

TIPOS_JUEGO = ["KENO", "BALOTO", "CHANCE", "LOTERIA", "OTRO"]
AVISO_CAMPOS = "Completa todos los campos obligatorios."

st.markdown("""
<style>
[data-testid="stSidebar"] { background-color: #0f172a; }
[data-testid="stSidebar"] * { color: #e2e8f0 !important; }
[data-testid="stSidebar"] [data-testid="stSelectbox"] [role="group"] { background-color:#1e293b !important; border-color:#475569 !important; }
[data-testid="stSidebar"] [data-testid="stSelectbox"] input { color:#e2e8f0 !important; -webkit-text-fill-color:#e2e8f0 !important; background:transparent !important; }
[data-testid="stSidebar"] [data-testid="stSelectbox"] button { color:#e2e8f0 !important; }
[data-testid="stSidebar"] [data-baseweb="select"] > div { background-color:#1e293b !important; border-color:#475569 !important; }
[data-testid="stSidebar"] [data-baseweb="select"] * { color:#e2e8f0 !important; -webkit-text-fill-color:#e2e8f0 !important; }
[data-testid="stSidebar"] [data-baseweb="select"] svg { fill:#e2e8f0 !important; }
[data-testid="stSidebar"] [data-testid="stSelectbox"] input { caret-color: transparent !important; cursor: pointer !important; }
[data-testid="metric-container"] { background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:16px; }
.hash-box { font-family:monospace; font-size:13px; background:#1e293b; color:#7dd3fc; padding:12px 16px; border-radius:8px; word-break:break-all; }
.resultado-valido   { background:#dcfce7; border-left:4px solid #16a34a; padding:16px; border-radius:0 8px 8px 0; }
.resultado-invalido { background:#fee2e2; border-left:4px solid #dc2626; padding:16px; border-radius:0 8px 8px 0; }
.resultado-neutro   { background:#fef9c3; border-left:4px solid #ca8a04; padding:16px; border-radius:0 8px 8px 0; }
.resultado-valido, .resultado-valido * { color:#14532d !important; }
.resultado-invalido, .resultado-invalido * { color:#7f1d1d !important; }
.resultado-neutro, .resultado-neutro * { color:#713f12 !important; }
[data-testid="metric-container"], [data-testid="metric-container"] * { color:#0f172a !important; }
.badge-confirmado { background:#dcfce7; color:#166534; padding:3px 10px; border-radius:12px; font-size:12px; }
.badge-pendiente  { background:#fef9c3; color:#854d0e; padding:3px 10px; border-radius:12px; font-size:12px; }
.badge-simulado   { background:#e0f2fe; color:#075985; padding:3px 10px; border-radius:12px; font-size:12px; }
#MainMenu { visibility:hidden; } footer { visibility:hidden; }
</style>
""", unsafe_allow_html=True)


# ── Lógica compartida ────────────────────────────────────────────────────────
def actualizar_pendientes() -> int:
    """Upgrade de los sellos PENDIENTE; devuelve cuántos pasaron a CONFIRMADO."""
    confirmados = 0
    for _, fila in pendientes().iterrows():
        try:
            ots = base64.b64decode(fila["ots_receipt_b64"])
            r = upgrade(ots)
            if r["estado"] == "CONFIRMADO":
                actualizar_estado_ots(fila["sorteo_id"], fila["hash_sha256"], fila["ots_receipt_b64"],
                                      "CONFIRMADO", r["ots_bytes"], r["bitcoin_block"])
                confirmados += 1
        except Exception:
            continue
    return confirmados


@st.cache_resource
def iniciar_scheduler():
    """APScheduler automatiza el upgrade de los sellos tras la confirmación del bloque."""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        return None
    sch = BackgroundScheduler(daemon=True)
    sch.add_job(actualizar_pendientes, "interval", minutes=15, id="upgrade_ots", max_instances=1)
    sch.start()
    return sch


def certificar_y_registrar(datos: dict) -> dict:
    """Flujo completo: hash -> sello OTS -> IPFS -> QR -> log maestro. Lanza ValueError si los datos no son válidos."""
    r_hash = certificar_sorteo(datos)
    hash_hex = r_hash["hash_sha256"]
    r_ots = stamp(hash_hex)
    r_ipfs = subir_evidencia(r_ots["ots_bytes"], {**datos, "hash_sha256": hash_hex})
    guardar_copia_local(datos["sorteo_id"], r_ots["ots_bytes"])
    qr_png = generar_qr(hash_hex, r_ipfs.get("cid", ""), datos["sorteo_id"])
    qr_path = guardar_qr(qr_png, datos["sorteo_id"])
    registro = {
        **{k: str(datos[k]).strip() for k in ("sorteo_id", "operador_id", "region", "tipo_juego")},
        "fecha_sorteo": r_hash["cadena_canonica"].split("|")[3],
        "numeros_ganadores": ",".join(r_hash["cadena_canonica"].split("|")[5:]),
        "hash_sha256": hash_hex, "cadena_canonica": r_hash["cadena_canonica"],
        "ots_receipt_b64": base64.b64encode(r_ots["ots_bytes"]).decode(),
        "estado_ots": r_ots["estado"], "bitcoin_block": "",
        "ipfs_cid": r_ipfs.get("cid", ""), "qr_path": qr_path,
        "timestamp_certificacion": r_hash["timestamp_certificacion"],
    }
    guardar_registro(registro)
    return {"registro": registro, "ots_bytes": r_ots["ots_bytes"], "qr_png": qr_png,
            "avisos": [m for m in ((f"Sello enviado a: {r_ots.get('calendario_usado')}" if r_ots["estado"] == "PENDIENTE"
                                    else r_ots.get("error")), r_ipfs.get("error")) if m],
            "url_ipfs": r_ipfs.get("url_ipfs", "")}


def parsear_qr(texto: str) -> dict:
    """Lee el contenido del QR (SORTEO:...|HASH:...|IPFS:...|VERIFY:...). Devuelve {} si no tiene ese formato."""
    campos = {}
    for parte in (texto or "").strip().split("|"):
        if ":" in parte:
            clave, valor = parte.split(":", 1)
            campos[clave.strip().upper()] = valor.strip()
    return campos if campos.get("HASH") else {}


def mostrar_hash(hash_hex: str):
    st.markdown(f'<div class="hash-box">{hash_hex}</div>', unsafe_allow_html=True)


def mostrar_resultado_certificacion(res: dict):
    reg, estado = res["registro"], res["registro"]["estado_ots"]
    st.success("✅ Sorteo certificado correctamente")
    st.divider()
    col_info, col_qr = st.columns([3, 1])
    with col_info:
        st.markdown("**Hash SHA-256**")
        mostrar_hash(reg["hash_sha256"])
        st.markdown("**Cadena canónica**")
        st.code(reg["cadena_canonica"], language=None)
        col_a, col_b = st.columns(2)
        with col_a:
            badge = {"CONFIRMADO": "badge-confirmado", "PENDIENTE": "badge-pendiente"}.get(estado, "badge-simulado")
            etiqueta = {"CONFIRMADO": "⛓️ Confirmado en Bitcoin", "PENDIENTE": "⏳ Pendiente (~60 min)",
                        "SIMULADO": "🔵 SIMULADO (modo demo)"}.get(estado, "⚠️ Error")
            st.markdown(f'**Estado del sello:** <span class="{badge}">{etiqueta}</span>', unsafe_allow_html=True)
        with col_b:
            st.markdown("**CID IPFS:**")
            st.code(reg["ipfs_cid"] or "—", language=None)
        for aviso in res["avisos"]:
            st.caption(aviso)
        st.download_button("⬇️ Descargar sello .ots", data=res["ots_bytes"],
                           file_name=f"sorteo_{reg['sorteo_id']}.ots", mime="application/octet-stream",
                           key=f"ots_{reg['sorteo_id']}_{reg['hash_sha256'][:8]}")
    with col_qr:
        st.markdown("**Código QR**")
        st.image(res["qr_png"], caption="Escanear para verificar", width=200)
        st.download_button("⬇️ Descargar QR", data=res["qr_png"], file_name=f"qr_{reg['sorteo_id']}.png",
                           mime="image/png", key=f"qr_{reg['sorteo_id']}_{reg['hash_sha256'][:8]}")
    with st.expander("Ver registro completo"):
        st.json({k: v for k, v in reg.items() if k != "ots_receipt_b64"})


def procesar_lote(df: pd.DataFrame):
    barra = st.progress(0, text="Certificando...")
    resultados, errores = [], []
    for i, (_, fila) in enumerate(df.iterrows()):
        datos = fila.to_dict()
        if validar_datos(datos):
            errores.append(f"Fila {i + 1}: {AVISO_CAMPOS}")
        else:
            try:
                resultados.append(certificar_y_registrar(datos)["registro"])
            except ValueError as e:
                errores.append(f"Fila {i + 1} ({datos.get('sorteo_id', '?')}): {e}")
        barra.progress((i + 1) / len(df), text=f"Certificando {i + 1}/{len(df)}...")
    if resultados:
        st.success(f"✅ {len(resultados)} sorteo(s) certificado(s)")
        st.dataframe(pd.DataFrame(resultados)[["sorteo_id", "hash_sha256", "estado_ots", "ipfs_cid"]],
                     use_container_width=True, hide_index=True)
    for e in errores:
        st.error(e)


# ── Sidebar ──────────────────────────────────────────────────────────────────
iniciar_scheduler()
with st.sidebar:
    st.markdown("### 🔐 CertSort")
    st.markdown("**Certificación de Integridad de Sorteos**")
    st.markdown("*Coljuegos — Prototipo TFE UNIR 2026*")
    st.divider()
    pantalla = st.selectbox("Pantalla", ["Certificar sorteo", "Verificar integridad", "Dashboard"],
                            label_visibility="collapsed")
    st.divider()
    st.markdown("**Stack**")
    st.markdown("- SHA-256 (hashlib, FIPS 180-4)\n- Bitcoin vía OpenTimestamps\n- IPFS vía Pinata\n- QR (qrcode[pil])\n- pandas + Excel")
    st.divider()
    stats = obtener_estadisticas()
    st.markdown(f"**Sorteos certificados:** {stats['total']}")
    st.markdown(f"**Confirmados en BTC:** {stats['confirmados']}")
    st.markdown(f"**Pendientes:** {stats['pendientes']}")

# ═════════════════════════════════════════════════════════════════════════════
# PANTALLA 1 — CERTIFICAR
# ═════════════════════════════════════════════════════════════════════════════
if pantalla == "Certificar sorteo":
    st.title("Certificar sorteo")
    st.markdown("Carga el archivo CSV del sorteo o ingresa los datos manualmente. "
                "La fecha se expresa siempre en **UTC**.")
    st.warning("Un sello anclado en Bitcoin **no puede eliminarse**. Verifica los datos antes de certificar.")
    tab_csv, tab_manual = st.tabs(["📂 Cargar CSV", "✏️ Ingreso manual"])

    with tab_csv:
        st.markdown("**Formato esperado:**")
        st.dataframe(pd.DataFrame([{
            "sorteo_id": "KENO-2026-04-23-001", "operador_id": "OP-KENO-R1", "region": "REGION_1",
            "fecha_sorteo": "2026-04-23T15:00:00Z", "tipo_juego": "KENO",
            "numeros_ganadores": "02,07,11,24,31,38"}]), use_container_width=True, hide_index=True)
        archivo = st.file_uploader("Sube el CSV del sorteo", type=["csv"])
        if archivo:
            df_csv = pd.read_csv(archivo, dtype=str).fillna("")
            st.success(f"✓ {len(df_csv)} sorteo(s) detectado(s)")
            st.dataframe(df_csv, use_container_width=True, hide_index=True)
            confirma_csv = st.checkbox("Confirmo que los datos son correctos y autorizo el sellado",
                                       key="confirma_csv")
            if st.button("🔐 Certificar todos", type="primary", disabled=not confirma_csv):
                procesar_lote(df_csv)

    with tab_manual:
        c1, c2 = st.columns(2)
        with c1:
            sorteo_id = st.text_input("ID del sorteo *", value="KENO-2026-04-23-001")
            operador_id = st.text_input("Operador (código) *", value="OP-KENO-R1")
            region = st.text_input("Región *", value="REGION_1")
            tipo_juego = st.selectbox("Tipo de juego *", TIPOS_JUEGO)
        with c2:
            fecha = st.date_input("Fecha del sorteo (UTC) *", value=datetime(2026, 4, 23))
            hora = st.time_input("Hora del sorteo (UTC) *", value=time(15, 0))
            numeros = st.text_input("Números ganadores * (separados por coma)", value="02,07,11,24,31,38")
        st.divider()
        if st.button("📝 Revisar datos", type="primary", use_container_width=True):
            datos = {"sorteo_id": sorteo_id, "operador_id": operador_id, "region": region,
                     "fecha_sorteo": datetime.combine(fecha, hora).replace(tzinfo=timezone.utc).isoformat(),
                     "tipo_juego": tipo_juego, "numeros_ganadores": numeros}
            st.session_state.pop("pendiente_sellado", None)
            if validar_datos(datos):
                st.error(AVISO_CAMPOS)          # no se genera hash ni registro (TC08)
            else:
                try:
                    st.session_state["pendiente_sellado"] = {"datos": datos, "previo": certificar_sorteo(datos)}
                except ValueError as e:
                    st.error(f"Datos no válidos: {e}")
        pendiente = st.session_state.get("pendiente_sellado")
        if pendiente:
            st.markdown("### Confirmación")
            st.info("Revisa la cadena canónica y su hash. Una vez sellado en Bitcoin, el registro **no puede eliminarse**.")
            st.markdown("**Cadena canónica que se va a certificar**")
            st.code(pendiente["previo"]["cadena_canonica"], language=None)
            st.markdown("**Hash SHA-256**")
            mostrar_hash(pendiente["previo"]["hash_sha256"])
            confirma = st.checkbox("Confirmo que los datos son correctos y autorizo el sellado", key="confirma_manual")
            col_ok, col_no = st.columns(2)
            sellar = col_ok.button("🔐 Confirmar y sellar", type="primary", disabled=not confirma, use_container_width=True)
            if col_no.button("Cancelar", use_container_width=True):
                st.session_state.pop("pendiente_sellado", None)
                st.rerun()
            if sellar:
                try:
                    with st.spinner("Procesando certificación..."):
                        res = certificar_y_registrar(pendiente["datos"])
                    st.session_state.pop("pendiente_sellado", None)
                    mostrar_resultado_certificacion(res)
                except ValueError as e:
                    st.error(f"Datos no válidos: {e}")

# ═════════════════════════════════════════════════════════════════════════════
# PANTALLA 2 — VERIFICAR
# ═════════════════════════════════════════════════════════════════════════════
elif pantalla == "Verificar integridad":
    st.title("Verificar integridad de sorteo")
    st.markdown("Comprueba que los datos de un sorteo certificado no han sido modificados desde su sellado.")
    st.info("**Protocolo de verificación completa** (no basta con escanear el QR): "
            "① el hash recalculado a partir de los datos publicados coincide con el registrado; "
            "② el sello .ots es válido contra Bitcoin; "
            "③ la URL de verificación pertenece al dominio oficial del operador o del regulador.")
    tab_datos, tab_ots = st.tabs(["🔎 Verificar datos del sorteo", "📄 Verificar sello .ots"])
    df_log = cargar_log()

    with tab_datos:
        if df_log.empty:
            st.info("No hay sorteos certificados en el log todavía.")
        else:
            etiquetas = [f"{r.sorteo_id} · {r.hash_sha256[:10]}… · {r.timestamp_certificacion}"
                         for r in df_log.itertuples()]
            texto_qr = st.text_area("Contenido del QR (opcional)", height=70,
                                    placeholder="SORTEO:...|HASH:...|IPFS:...|VERIFY:...  (pega el texto que lee el escáner)")
            qr = parsear_qr(texto_qr)
            idx_qr = 0
            if texto_qr.strip() and not qr:
                st.warning("El contenido pegado no tiene el formato del QR del sistema.")
            elif qr:
                coincidencias = df_log.index[df_log["hash_sha256"] == qr["HASH"]].tolist()
                if coincidencias:
                    idx_qr = int(df_log.index.get_loc(coincidencias[0]))
                    st.success(f"El hash del QR corresponde al registro {df_log.iloc[idx_qr]['sorteo_id']}. "
                               "Falta comprobar que los datos publicados dan ese mismo hash.")
                else:
                    st.error("El hash del QR no figura en el log maestro.")
            idx = st.selectbox("Registro certificado", range(len(etiquetas)), index=idx_qr,
                               format_func=lambda i: etiquetas[i])
            reg = df_log.iloc[idx].to_dict()
            st.markdown("**Hash SHA-256 registrado en el log maestro:**")
            mostrar_hash(reg["hash_sha256"])
            st.markdown("**Datos a verificar** (precargados desde el log; edítalos o pega los datos publicados del sorteo):")
            c1, c2 = st.columns(2)
            with c1:
                v_id = st.text_input("ID del sorteo", value=reg["sorteo_id"], key=f"vid{idx}")
                v_op = st.text_input("Operador (código)", value=reg["operador_id"], key=f"vop{idx}")
                v_reg = st.text_input("Región", value=reg["region"], key=f"vre{idx}")
            with c2:
                v_fecha = st.text_input("Fecha (ISO 8601, UTC)", value=reg["fecha_sorteo"], key=f"vfe{idx}")
                v_tipo = st.text_input("Tipo de juego", value=reg["tipo_juego"], key=f"vti{idx}")
                v_nums = st.text_input("Números ganadores", value=reg["numeros_ganadores"], key=f"vnu{idx}")
            if st.button("🔍 Recalcular y verificar", type="primary"):
                try:
                    r = certificar_sorteo({"sorteo_id": v_id, "operador_id": v_op, "region": v_reg,
                                           "fecha_sorteo": v_fecha, "tipo_juego": v_tipo,
                                           "numeros_ganadores": v_nums})
                    st.divider()
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown("**Hash recalculado ahora:**")
                        mostrar_hash(r["hash_sha256"])
                    with c2:
                        st.markdown("**Hash registrado originalmente:**")
                        mostrar_hash(reg["hash_sha256"])
                    if r["hash_sha256"] == reg["hash_sha256"]:
                        st.markdown('<div class="resultado-valido"><h4 style="margin:0">✅ SORTEO ÍNTEGRO</h4>'
                                    '<p style="margin:4px 0 0">Los datos coinciden con los certificados.</p></div>',
                                    unsafe_allow_html=True)
                    else:
                        st.markdown('<div class="resultado-invalido"><h4 style="margin:0">❌ INTEGRIDAD COMPROMETIDA</h4>'
                                    '<p style="margin:4px 0 0">El hash recalculado difiere del registrado: '
                                    'los datos no coinciden con los certificados.</p></div>', unsafe_allow_html=True)
                    st.markdown(f"- Estado del sello: **{reg['estado_ots'] or '—'}**\n"
                                f"- CID IPFS: `{reg['ipfs_cid'] or '—'}`\n"
                                f"- Certificado: `{reg['timestamp_certificacion'] or '—'}`")
                    st.caption("Esta comprobación valida los datos contra el hash del log. "
                               "La prueba de que el hash existía en un momento dado es el sello .ots (pestaña siguiente).")
                except ValueError as e:
                    st.error(f"Datos no válidos: {e}")

    with tab_ots:
        origen = st.radio("Origen del sello", ["Sello guardado en el log", "Subir archivo .ots"], horizontal=True)
        ots_bytes, hash_ots = None, ""
        if origen == "Sello guardado en el log":
            if df_log.empty:
                st.info("No hay sorteos en el log.")
            else:
                etiquetas2 = [f"{r.sorteo_id} · {r.hash_sha256[:10]}… · {r.estado_ots}" for r in df_log.itertuples()]
                i2 = st.selectbox("Registro", range(len(etiquetas2)), format_func=lambda i: etiquetas2[i], key="sel_ots")
                fila = df_log.iloc[i2]
                hash_ots = fila["hash_sha256"]
                if fila["ots_receipt_b64"]:
                    ots_bytes = base64.b64decode(fila["ots_receipt_b64"])
        else:
            hash_ots = st.text_input("Hash SHA-256 del sorteo", placeholder="64 caracteres hexadecimales")
            arch = st.file_uploader("Archivo .ots", type=["ots"])
            ots_bytes = arch.read() if arch else None
        if ots_bytes and hash_ots and st.button("Verificar sello", type="primary"):
            with st.spinner("Verificando..."):
                res = verificar_en_bitcoin(ots_bytes, hash_ots)
            if res["valido"] is True:
                st.markdown(f'<div class="resultado-valido"><strong>✅ SELLO VÁLIDO</strong> — Bloque de Bitcoin '
                            f'{res["bloque_bitcoin"]} ({res.get("timestamp_bloque", "")})</div>', unsafe_allow_html=True)
            elif res["valido"] is None:
                st.markdown(f'<div class="resultado-neutro"><strong>⚠️ NO CONCLUYENTE</strong> — {res["error"]}</div>',
                            unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="resultado-invalido"><strong>❌ SELLO NO VERIFICADO</strong> — {res["error"]}</div>',
                            unsafe_allow_html=True)
            st.markdown("Verificación independiente: [verify.opentimestamps.org](https://verify.opentimestamps.org)")

# ═════════════════════════════════════════════════════════════════════════════
# PANTALLA 3 — DASHBOARD
# ═════════════════════════════════════════════════════════════════════════════
elif pantalla == "Dashboard":
    st.title("Dashboard — log maestro de certificaciones")
    if st.button("🔄 Actualizar sellos pendientes ahora"):
        with st.spinner("Consultando calendarios..."):
            n = actualizar_pendientes()
        st.success(f"{n} sello(s) confirmado(s) en Bitcoin" if n else "Ningún sello nuevo confirmado todavía.")
    df_log, stats = cargar_log(), obtener_estadisticas()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total certificados", stats["total"])
    c2.metric("Confirmados en Bitcoin", stats["confirmados"])
    c3.metric("Pendientes", stats["pendientes"])
    c4.metric("Modo demo (SIMULADO)", stats["simulados"])
    st.divider()
    if df_log.empty:
        st.info("No hay sorteos certificados. Ve a **Certificar sorteo** para empezar.")
    else:
        f1, f2, f3 = st.columns(3)
        fe = f1.multiselect("Estado del sello", ["PENDIENTE", "CONFIRMADO", "SIMULADO", "ERROR"])
        ft = f2.multiselect("Tipo de juego", sorted(df_log["tipo_juego"].unique()))
        fo = f3.multiselect("Operador", sorted(df_log["operador_id"].unique()))
        df_m = df_log.drop(columns=["ots_receipt_b64"])
        if fe: df_m = df_m[df_m["estado_ots"].isin(fe)]
        if ft: df_m = df_m[df_m["tipo_juego"].isin(ft)]
        if fo: df_m = df_m[df_m["operador_id"].isin(fo)]
        st.markdown(f"**{len(df_m)} de {len(df_log)} registros**")
        st.dataframe(df_m, use_container_width=True, hide_index=True)
        st.divider()
        e1, e2 = st.columns(2)
        with e1:
            buf = io.BytesIO()
            df_log.loc[df_m.index].to_excel(buf, index=False)
            st.download_button("⬇️ Exportar a Excel", data=buf.getvalue(),
                               file_name=f"log_{datetime.today():%Y%m%d}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               use_container_width=True)
        with e2:
            st.download_button("⬇️ Exportar a CSV", data=df_log.loc[df_m.index].to_csv(index=False).encode("utf-8"),
                               file_name=f"log_{datetime.today():%Y%m%d}.csv", mime="text/csv",
                               use_container_width=True)
