import datetime as dt

import streamlit as st
from pymongo.errors import PyMongoError

from truck.conexion import coleccion, coleccion_mantenimiento, error_mongo, fetch, oracle
from truck.consultas import SQL_CAMIONES
from truck.pipelines import PIPE_LOOKUP
from truck.texto import fecha
from truck.ui import chip, encabezado, mostrar_pipeline, paginar, tabla_html


def pagina_mantenimiento():
    col = coleccion()
    mant = coleccion_mantenimiento()
    encabezado("Mantenimiento", "Mantenimiento de camiones",
               "El historial de taller vive en una colección aparte de MongoDB (referenciación) y se une "
               "a los arriendos con $lookup.")
    if "mant_msg" in st.session_state:
        st.success(st.session_state.pop("mant_msg"))
    t1, t2 = st.tabs(["Arriendos con su taller", "Registrar mantenimiento"])
    with t1:
        lookup_mantenimiento(col, mant)
    with t2:
        registrar_mantenimiento(mant)


def lookup_mantenimiento(col, mant):
    st.caption("Cada arriendo se une con el último mantenimiento de su camión. Si el camión no tiene "
               "registro, el arriendo igual aparece (como un LEFT JOIN).")
    docs = list(col.aggregate(PIPE_LOOKUP))
    if not docs:
        st.info("Todavía no hay arriendos en MongoDB. Ve a **Sincronización** y presiona *Sincronizar todo*.")
        return
    con_taller = sum(1 for d in docs if d.get("info_mantenimiento"))
    with st.container(key="sync_kpis"):
        a, b, c = st.columns(3)
        a.metric("Camiones con mantenimiento", mant.count_documents({}))
        b.metric("Arriendos con taller", con_taller)
        c.metric("Arriendos sin registro", len(docs) - con_taller)

    filas = []
    for d in docs:
        info = max(d.get("info_mantenimiento") or [{}], key=lambda x: x.get("ultimo_mantenimiento") or dt.datetime.min)
        filas.append([
            d["_id"], d["camion"]["patente"], d["camion"].get("marca", "—"),
            d.get("cliente", {}).get("nombre", "—"), info.get("taller", "—"),
            fecha(info.get("ultimo_mantenimiento")),
            chip("Con taller", "verde") if info.get("taller") else chip("Sin registro", "gris"),
        ])
    with st.container(border=True):
        pagina, n_pag, total_pag = paginar(filas, 10, clave="pagina_mant")
        st.markdown(tabla_html(["Arriendo", "Patente", "Marca", "Cliente", "Taller", "Último mantenimiento", "Estado"],
                               pagina), unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")
    mostrar_pipeline("$lookup entre arriendos_historicos y mantenimiento_camiones", PIPE_LOOKUP)


def registrar_mantenimiento(mant):
    st.caption("Se guarda solo en MongoDB (no existe en Oracle). Cada camión tiene un registro con su último "
               "mantenimiento: si ya existía, se actualiza.")
    with oracle() as conn:
        cam = {c["nro_patente"]: c for c in fetch(conn, SQL_CAMIONES)}
    v = st.session_state.get("version_mant", 0)  # cambia al guardar, para dejar el formulario vacío
    with st.container(border=True):
        with st.form(f"form_mant_{v}", border=False):
            a, b, c = st.columns(3)
            patente = a.selectbox("Camión", list(cam), index=None, placeholder="Elige una opción", key=f"mant_pat_{v}",
                                  format_func=lambda p: f"{p} · {cam[p]['nombre_marca']} · {cam[p]['nombre_tipo_camion']}")
            taller = b.text_input("Taller", placeholder="Taller Central", max_chars=40, key=f"mant_taller_{v}")
            cuando = c.date_input("Fecha del último mantenimiento", dt.date.today(), max_value=dt.date.today(),
                                  key=f"mant_fecha_{v}")
            guardar = st.form_submit_button("Guardar mantenimiento", type="primary")
    if guardar:
        errores = []
        taller_limpio = " ".join((taller or "").split())  # respeta mayúsculas y minúsculas del nombre
        if patente is None:
            errores.append("Camión: elige una opción.")
        if len(taller_limpio) < 3:
            errores.append("Taller: escribe el nombre del taller (mínimo 3 letras).")
        if cuando is None:
            errores.append("Fecha: elige una fecha.")
        if errores:
            st.error("**Revisa estos datos antes de guardar:**\n\n" + "\n".join(f"- {t}" for t in errores))
        else:
            try:
                existia = mant.count_documents({"patente": patente}) > 0
                mant.update_one({"patente": patente},
                                {"$set": {"ultimo_mantenimiento": dt.datetime.combine(cuando, dt.time.min),
                                          "taller": taller_limpio}}, upsert=True)
            except PyMongoError as e:
                st.error(error_mongo(e))
            else:
                st.session_state["mant_msg"] = (
                    f"Mantenimiento del camión {patente} {'actualizado' if existia else 'guardado'} en MongoDB: "
                    f"{taller_limpio}, {fecha(cuando)}.")
                st.session_state["version_mant"] = v + 1
                st.rerun()

    registros = {d["patente"]: d for d in mant.find().sort("patente", 1)}
    if registros:
        with st.expander("Eliminar un registro de mantenimiento"):
            st.warning("Borra el registro de esa patente en MongoDB (deleteOne). Los arriendos no se tocan.")
            a_borrar = st.selectbox("Camión", list(registros), key="mant_borrar",
                                    format_func=lambda p: f"{p} · {registros[p].get('taller', '—')}")
            ok = st.checkbox("Confirmo que quiero eliminarlo", key="mant_borrar_ok")
            if st.button("Eliminar mantenimiento", disabled=not ok):
                try:
                    mant.delete_one({"patente": a_borrar})
                except PyMongoError as e:
                    st.error(error_mongo(e))
                else:
                    st.session_state["mant_msg"] = f"Registro de mantenimiento del camión {a_borrar} eliminado."
                    st.rerun()
