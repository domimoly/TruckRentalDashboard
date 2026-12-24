import oracledb
import streamlit as st

from truck.conexion import coleccion, error_oracle, fetch, guardar_en_mongo, oracle
from truck.config import TIPOS_MULTA
from truck.consultas import SQL_COBRANZA, fetch_arriendos
from truck.pipelines import PIPE_CLIENTES_PEND, PIPE_DETALLE_PEND
from truck.sync import multa_doc, sincronizar_uno
from truck.texto import clp, fecha, formato_rut, nombre_cliente, nombre_titulo
from truck.ui import a_df, chip, encabezado, tabla_html


def registrar_multa(id_arr, tipo, monto, dias_ret, descripcion):
    """Guarda la multa en Oracle con sp_registrar_multa y la refleja en MongoDB con $push.
    Devuelve la lista de mensajes de éxito, o None si Oracle la rechazó."""
    try:
        with oracle() as conn:
            cur = conn.cursor()
            salida = cur.var(int)
            cur.callproc("pkg_truck_rental.sp_registrar_multa",
                         [int(id_arr), tipo, int(monto), dias_ret, descripcion or None, salida])
            id_multa = int(salida.getvalue())
            conn.commit()
            mensajes = [f"Multa #{id_multa} guardada en Oracle."]
            nueva = multa_doc({"id_multa": id_multa, "tipo": tipo, "monto": monto, "estado": "PENDIENTE",
                               "dias_retraso": dias_ret, "descripcion": descripcion})

            def reflejar():
                col = coleccion()
                res = col.update_one({"id_oracle": int(id_arr), "multas.id_multa": {"$ne": id_multa}},
                                     {"$push": {"multas": nueva}})
                if res.matched_count == 0:
                    sincronizar_uno(conn, col, int(id_arr))
            if guardar_en_mongo(reflejar):
                mensajes.append("Reflejada en MongoDB ($push).")
            return mensajes
    except oracledb.Error as e:
        st.error(error_oracle(e))
    return None


def pagina_multas():
    encabezado("Multas", "Gestión de multas",
               "Cada acción se guarda en Oracle y se refleja en MongoDB con los operadores $push y arrayFilters.")
    t1, t2, t3, t4 = st.tabs(["Registrar multa", "Cambiar estado", "Condonar por cliente", "Cobranza en Oracle"])

    with t1:
        with oracle() as conn:
            arriendos = fetch_arriendos(conn)
        if not arriendos:
            st.info("No hay arriendos en Oracle.")
        else:
            arr = {int(a["id_arriendo"]): a for a in arriendos}
            id_arr = st.selectbox("Arriendo", list(arr), format_func=lambda i:
                                  f"#{i} · {arr[i]['nro_patente']} · {nombre_cliente(arr[i])} · "
                                  f"{fecha(arr[i]['fecha_ini_arriendo'])}")
            c1, c2 = st.columns(2)
            tipo = c1.selectbox("Tipo de multa", TIPOS_MULTA)
            monto = int(c2.number_input("Monto (CLP)", min_value=1000, value=10000, step=1000))
            dias_ret = None
            descripcion = None
            if tipo == "RETRASO":
                dias_ret = int(st.number_input("Días de retraso", min_value=1, max_value=365, value=1))
            else:
                descripcion = st.text_input("Detalle", "Traslado a corralón" if tipo == "GRUA" else "")
            if st.button("Registrar multa", type="primary"):
                for m in registrar_multa(id_arr, tipo, monto, dias_ret, descripcion) or []:
                    st.success(m)

    with t2:
        pend = a_df(coleccion().aggregate(PIPE_DETALLE_PEND))
        if pend.empty:
            st.success("No hay multas pendientes.")
        else:
            filas_multa = {int(r["id_multa"]): r for r in pend.to_dict("records")}
            id_multa = st.selectbox("Multa pendiente", list(filas_multa), format_func=lambda i:
                                    f"#{i} · {filas_multa[i]['tipo']} · {clp(filas_multa[i]['monto'])} · "
                                    f"{filas_multa[i]['cliente']} · {filas_multa[i]['patente']}")
            nuevo = st.radio("Nuevo estado", ["PAGADA", "CONDONADA"], horizontal=True)
            if st.button("Actualizar estado", type="primary"):
                try:
                    with oracle() as conn:
                        cur = conn.cursor()
                        cur.execute("UPDATE multa SET estado = :p_e WHERE id_multa = :p_id",
                                    {"p_e": nuevo, "p_id": id_multa})
                        conn.commit()
                    st.success(f"Multa #{id_multa} marcada como {nuevo} en Oracle.")
                    if guardar_en_mongo(lambda: coleccion().update_one(
                        {"multas.id_multa": id_multa},
                        {"$set": {"multas.$[m].estado": nuevo}},
                        array_filters=[{"m.id_multa": id_multa}],
                    )):
                        st.success("Reflejado en MongoDB (arrayFilters).")
                except oracledb.Error as e:
                    st.error(error_oracle(e))

    with t3:
        cp = a_df(coleccion().aggregate(PIPE_CLIENTES_PEND))
        if cp.empty:
            st.success("No hay clientes con multas pendientes.")
        else:
            filas_cliente = {r["_id"]: r for r in cp.to_dict("records")}
            rut = st.selectbox("Cliente con multas pendientes", list(filas_cliente), format_func=lambda r:
                               f"{filas_cliente[r]['nombre']} · {filas_cliente[r]['cantidad']} multa(s) · "
                               f"{clp(filas_cliente[r]['total'])}")
            st.caption("Esto condona **todas** las multas pendientes de ese cliente.")
            if st.button("Condonar multas pendientes", type="primary"):
                try:
                    with oracle() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "UPDATE multa SET estado = 'CONDONADA' WHERE estado = 'PENDIENTE' "
                            "AND id_arriendo IN (SELECT id_arriendo FROM arriendo_camion "
                            "WHERE numrun_cli = :p_run)", {"p_run": int(rut)})
                        n = cur.rowcount
                        conn.commit()
                    st.success(f"{n} multa(s) condonada(s) en Oracle.")
                    if guardar_en_mongo(lambda: coleccion().update_many(
                        {"cliente.rut": rut},
                        {"$set": {"multas.$[m].estado": "CONDONADA"}},
                        array_filters=[{"m.estado": "PENDIENTE"}],
                    )):
                        st.success("Reflejado en MongoDB (updateMany + arrayFilters).")
                except oracledb.Error as e:
                    st.error(error_oracle(e))


    with t4:
        st.caption("Oracle calcula la cobranza por cliente con el procedimiento sp_generar_resumen_cobranza "
                   "(tres loops anidados con cursores con parámetros) y guarda el resultado en la tabla RESUMEN_COBRANZA.")
        if st.button("Calcular cobranza en Oracle", type="primary"):
            try:
                with oracle() as conn:
                    conn.cursor().callproc("pkg_truck_rental.sp_generar_resumen_cobranza")
                    conn.commit()
                st.success("Cobranza calculada en Oracle.")
            except oracledb.Error as e:
                st.error(error_oracle(e))
        with oracle() as conn:
            filas = fetch(conn, SQL_COBRANZA)
            total_oracle = int(conn.cursor().callfunc("pkg_truck_rental.fn_total_pendiente", int, []))
        if not filas:
            st.info("Todavía no hay una cobranza calculada. Presiona *Calcular cobranza en Oracle*.")
        else:
            pend = a_df(coleccion().aggregate(PIPE_DETALLE_PEND))
            total_mongo = int(pend["monto"].sum()) if not pend.empty else 0
            with st.container(key="sync_kpis"):
                a, b = st.columns(2)
                a.metric("Por cobrar según Oracle", clp(total_oracle))
                b.metric("Por cobrar según MongoDB", clp(total_mongo))
            if total_oracle == total_mongo:
                st.success("Oracle y MongoDB informan el mismo total por cobrar.")
            else:
                st.warning("Los totales no coinciden. Revisa la página Sincronización.")
            st.caption(f"Cobranza calculada el {filas[0]['fecha_calculo']:%d-%m-%Y %H:%M}.")
            tabla = [[nombre_titulo(f["nombre_cliente"]), formato_rut(f["numrun_cli"]), int(f["arriendos"]),
                      int(f["multas_pendientes"]), clp(f["monto_pendiente"]),
                      chip("Pendiente", "naranja") if f["monto_pendiente"] else chip("Al día", "verde")]
                     for f in filas]
            with st.container(border=True):
                st.markdown(tabla_html(["Cliente", "RUT", "Arriendos", "Multas pendientes", "Por cobrar", "Estado"],
                                       tabla, derecha=("Arriendos", "Multas pendientes", "Por cobrar")),
                            unsafe_allow_html=True)
