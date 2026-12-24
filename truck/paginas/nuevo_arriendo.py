import datetime as dt

import oracledb
import streamlit as st

from truck.conexion import coleccion, error_oracle, fetch, guardar_en_mongo, oracle
from truck.consultas import SQL_ARRIENDOS_CAMION, SQL_CAMIONES, SQL_CLIENTES
from truck.sync import sincronizar_uno
from truck.texto import clp, fecha, nombre_cliente
from truck.ui import encabezado


def arriendo_que_choca(arriendos, inicio, termino):
    """Primer arriendo del camion que se cruza con esas fechas, o None.
    Si todavia no lo devuelven, el camion sigue ocupado al menos hoy."""
    dia = dt.timedelta(days=1)
    manana = dt.datetime.combine(dt.date.today(), dt.time.min) + dia
    termino = max(termino, inicio + dia)
    for a in arriendos:
        desde = a["fecha_ini_arriendo"]
        hasta = a["fecha_devolucion"] or max(desde + dia * int(a["dias_solicitados"] or 0), manana)
        if desde < termino and inicio < hasta:
            return a
    return None


def pagina_nuevo_arriendo():
    encabezado("Nuevo arriendo", "Registrar un arriendo",
               "Se guarda en Oracle con el procedimiento sp_registrar_arriendo (el trigger valida las fechas) y se refleja al tiro en MongoDB.")
    with oracle() as conn:
        camiones = fetch(conn, SQL_CAMIONES)
        clientes = fetch(conn, SQL_CLIENTES)
    cam = {c["nro_patente"]: c for c in camiones}
    cli = {int(c["numrun_cli"]): c for c in clientes}

    with st.container(border=True):
        a, b = st.columns(2)
        patente = a.selectbox("Camión", list(cam), format_func=lambda p:
                              f"{p} · {cam[p]['nombre_marca']} · {cam[p]['nombre_tipo_camion']}")
        run = b.selectbox("Cliente", list(cli), format_func=lambda r:
                          f"{r}-{cli[r]['dvrun_cli']} · {nombre_cliente(cli[r])}")
        with oracle() as conn_deuda:
            deuda = int(conn_deuda.cursor().callfunc("pkg_truck_rental.fn_deuda_cliente", int, [int(run)]))
        if deuda:
            st.warning(f"Este cliente tiene **{clp(deuda)}** en multas pendientes "
                       "(consultado en Oracle con la función fn_deuda_cliente).")
        c, d, e = st.columns(3)
        inicio = c.date_input("Fecha de inicio", dt.date.today())
        dias = int(d.number_input("Días solicitados", min_value=1, max_value=365, value=3, step=1))
        sin_dev = e.checkbox("Aún no devuelto (sin fecha de devolución)")
        devolucion = None
        if not sin_dev:
            devolucion = st.date_input("Fecha de devolución", inicio + dt.timedelta(days=dias))

        sel = cam[patente]
        garantia = "REAL" if sel["valor_garantia_dia"] is not None else "POR DEFECTO (sin garantía propia)"
        st.info(f"Total estimado: **{clp(int(sel['valor_arriendo_dia']) * dias)}** "
                f"({clp(sel['valor_arriendo_dia'])} por día) · Garantía: **{garantia}**")
        registrar = st.button("Registrar arriendo", type="primary")

    if registrar:
        desde = dt.datetime.combine(inicio, dt.time.min)
        hasta = dt.datetime.combine(devolucion, dt.time.min) if devolucion else None
        try:
            with oracle() as conn:
                choque = arriendo_que_choca(fetch(conn, SQL_ARRIENDOS_CAMION, {"p_patente": patente}),
                                            desde, hasta or desde + dt.timedelta(days=dias))
                if choque:
                    st.error(f"El camión {patente} ya está arrendado en esas fechas (arriendo "
                             f"#{int(choque['id_arriendo'])}, desde el {fecha(choque['fecha_ini_arriendo'])}). "
                             "Elige otro camión u otras fechas.")
                    return
                cur = conn.cursor()
                salida = cur.var(int)
                cur.callproc("pkg_truck_rental.sp_registrar_arriendo", [
                    patente, int(run), desde, dias, hasta, salida])
                nuevo_id = int(salida.getvalue())
                conn.commit()
                st.success(f"Arriendo #{nuevo_id} guardado en Oracle.")
                if guardar_en_mongo(lambda: sincronizar_uno(conn, coleccion(), nuevo_id)):
                    st.success("Reflejado en MongoDB (ya aparece en el dashboard).")
        except oracledb.Error as e:
            st.error(error_oracle(e))
