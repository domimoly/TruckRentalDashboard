import datetime as dt
import json
import re

import oracledb
import streamlit as st

from truck.conexion import coleccion, error_oracle, guardar_en_mongo, oracle
from truck.config import MULTA_POR_DIA
from truck.consultas import fetch_arriendos
from truck.paginas.multas import registrar_multa
from truck.sync import sincronizar_uno
from truck.texto import clp, fecha, nombre_cliente
from truck.ui import chip, encabezado, paginar, tabla_html


def pagina_arriendos():
    col = coleccion()
    encabezado("Arriendos", "Arriendos",
               "Consulta en MongoDB, devoluciones registradas en Oracle y auditoría del trigger de sentencia.")
    t1, t2, t3 = st.tabs(["Consulta", "Registrar devolución", "Auditoría de Oracle"])
    with t1:
        consulta_arriendos(col)
    with t2:
        registrar_devolucion(col)
    with t3:
        auditoria_oracle()


def consulta_arriendos(col):
    st.caption("Lectura desde MongoDB: cada fila es un documento autosuficiente.")
    with st.container(border=True):
        f1, f2, f3 = st.columns([2, 2, 2])
        txt = f1.text_input("Patente contiene")
        tipos = f2.multiselect("Tipo de cliente", ["Socio", "VIP", "Nacional", "Extranjero"], placeholder="Todos")
        solo_pend = f3.checkbox("Solo con multas pendientes")

    filtro = {}
    if txt.strip():
        filtro["camion.patente"] = {"$regex": re.escape(txt.strip()), "$options": "i"}
    if tipos:
        filtro["cliente.tipo_cliente"] = {"$in": tipos}
    if solo_pend:
        filtro["multas.estado"] = "PENDIENTE"
    docs = list(col.find(filtro).sort("id_oracle", 1).limit(500))
    st.write(f"**{len(docs)}** arriendo(s) encontrados")
    if not docs:
        return

    filas = []
    for d in docs:
        pend = sum(m["monto"] for m in d.get("multas", []) if m.get("estado") == "PENDIENTE")
        filas.append([
            d["_id"], d["camion"]["patente"],
            d["cliente"].get("nombre", d["cliente"]["rut"]), d["cliente"]["tipo_cliente"],
            fecha(d.get("fechas", {}).get("inicio")), d.get("fechas", {}).get("dias_solicitados", "—"),
            clp(d["finanzas"]["total_arriendo"]), clp(pend) if pend else "—",
            chip("Pendiente", "naranja") if pend else chip("Al día", "verde"),
        ])
    cols = ["Arriendo", "Patente", "Cliente", "Tipo cliente", "Inicio", "Días", "Total arriendo",
            "Por cobrar", "Estado"]
    with st.container(border=True):
        pagina, n_pag, total_pag = paginar(filas, 10)
        st.markdown(tabla_html(cols, pagina, derecha=("Días", "Total arriendo", "Por cobrar")), unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")

    ids = {d["_id"]: d for d in docs}
    elegido = st.selectbox("Ver un arriendo en detalle", list(ids))
    with st.expander("Ver cómo se guarda este arriendo en MongoDB (documento completo)"):
        st.code(json.dumps(ids[elegido], indent=2, ensure_ascii=False, default=str), language="json")

    with st.expander("Eliminar un arriendo"):
        st.warning("Borra el arriendo y sus multas en Oracle y en MongoDB. No se puede deshacer.")
        a_borrar = st.selectbox("Arriendo a eliminar", list(ids), key="borrar")
        ok = st.checkbox("Confirmo que quiero eliminarlo")
        if st.button("Eliminar arriendo", disabled=not ok):
            id_or = ids[a_borrar].get("id_oracle")
            if id_or is None:
                st.error("Este documento no viene de Oracle (dato de prueba). Elimínalo con "
                         "Sincronización → limpiar datos de prueba.")
                return
            try:
                with oracle() as conn:
                    cur = conn.cursor()
                    cur.execute("DELETE FROM multa WHERE id_arriendo = :p_id", {"p_id": int(id_or)})
                    cur.execute("DELETE FROM arriendo_camion WHERE id_arriendo = :p_id", {"p_id": int(id_or)})
                    conn.commit()
                st.success(f"Arriendo #{id_or} eliminado en Oracle.")
                if guardar_en_mongo(lambda: col.delete_one({"_id": a_borrar})):
                    st.success("Eliminado en MongoDB (deleteOne).")
            except oracledb.Error as e:
                st.error(error_oracle(e))


def registrar_devolucion(col):
    """Registra la devolución con sp_registrar_devolucion (Oracle) y la refleja con $set en MongoDB."""
    for m in st.session_state.pop("devolucion_msg", []):
        st.success(m)
    pendiente = st.session_state.get("multa_retraso")
    if pendiente:
        with st.container(border=True):
            st.warning(f"El arriendo #{pendiente['id']} se devolvió con **{pendiente['dias']} día(s) de retraso**. "
                       "¿Quieres registrar la multa por retraso?")
            monto = int(st.number_input("Monto de la multa (CLP)", min_value=1000, step=1000,
                                        value=MULTA_POR_DIA * pendiente["dias"], key="monto_retraso"))
            c1, c2 = st.columns(2)
            if c1.button("Registrar multa por retraso", type="primary"):
                mensajes = registrar_multa(pendiente["id"], "RETRASO", monto, pendiente["dias"], None)
                if mensajes:
                    st.session_state.pop("multa_retraso", None)
                    for m in mensajes:
                        st.success(m)
            if c2.button("Ahora no"):
                st.session_state.pop("multa_retraso", None)
                st.rerun()

    with oracle() as conn:
        abiertos = fetch_arriendos(conn, sin_devolver=True)
    if not abiertos:
        st.success("No hay arriendos pendientes de devolución.")
        return
    arr = {int(a["id_arriendo"]): a for a in abiertos}
    with st.container(border=True):
        id_arr = st.selectbox("Arriendo sin devolver", list(arr), key="dev_arriendo", format_func=lambda i:
                              f"#{i} · {arr[i]['nro_patente']} · {nombre_cliente(arr[i])} · "
                              f"inicio {fecha(arr[i]['fecha_ini_arriendo'])} · {arr[i]['dias_solicitados']} día(s)")
        quita = st.date_input("Fecha de devolución", dt.date.today(), key="dev_fecha", format="DD/MM/YYYY")
        registrar = st.button("Registrar devolución", type="primary")
    if not registrar:
        return
    fecha_dev = dt.datetime.combine(quita, dt.time.min)
    try:
        with oracle() as conn:
            cur = conn.cursor()
            salida = cur.var(int)
            cur.callproc("pkg_truck_rental.sp_registrar_devolucion", [int(id_arr), fecha_dev, salida])
            dias_retraso = int(salida.getvalue() or 0)
            conn.commit()
            mensajes = [f"Devolución del arriendo #{id_arr} registrada en Oracle."]

            def reflejar():
                res = col.update_one({"id_oracle": int(id_arr)}, {"$set": {"fechas.devolucion": fecha_dev}})
                if res.matched_count == 0:  # el arriendo aun no estaba en Mongo
                    sincronizar_uno(conn, col, int(id_arr))
            if guardar_en_mongo(reflejar):
                mensajes.append("Reflejada en MongoDB ($set).")
    except oracledb.Error as e:
        st.error(error_oracle(e))
        return
    st.session_state["devolucion_msg"] = mensajes
    if dias_retraso > 0:
        st.session_state["multa_retraso"] = {"id": int(id_arr), "dias": dias_retraso}
    st.rerun()


def auditoria_oracle():
    st.caption("El trigger de sentencia trg_auditoria_arriendos anota cada INSERT, UPDATE o DELETE sobre "
               "ARRIENDO_CAMION en la tabla AUDITORIA_ARRIENDO (últimos 15 movimientos).")
    with oracle() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id_auditoria, usuario, fecha, accion FROM auditoria_arriendo ORDER BY id_auditoria DESC")
        filas = cur.fetchmany(15)
    if not filas:
        st.info("Todavía no hay movimientos registrados.")
        return
    tono = {"INSERT": "verde", "UPDATE": "celeste", "DELETE": "naranja"}
    tabla = [[int(f[0]), f[1], f[2].strftime("%d-%m-%Y %H:%M:%S"), chip(f[3], tono.get(f[3], "gris"))] for f in filas]
    with st.container(border=True):
        st.markdown(tabla_html(["N°", "Usuario", "Fecha", "Acción"], tabla, derecha=("N°",)), unsafe_allow_html=True)
