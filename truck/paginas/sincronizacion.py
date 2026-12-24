import streamlit as st

from truck.carga import SQL_CARGAS, SQL_PENDIENTES, cargar_todo, registro_activo
from truck.conexion import coleccion, fetch, oracle
from truck.pipelines import PIPE_TOTAL_MULTAS
from truck.ui import chip, encabezado, paginar, tabla_html, titulo_tarjeta


def pagina_sincronizacion():
    col = coleccion()
    encabezado("Sincronización", "Sincronización Oracle → MongoDB",
               "Oracle es la fuente de verdad. Aquí puedes revisar si ambas bases coinciden, ver las últimas cargas "
               "y volver a copiar todo.")
    if "resultado_sync" in st.session_state:
        st.success(st.session_state.pop("resultado_sync"))
    with oracle() as conn:
        n_or = fetch(conn, "SELECT COUNT(*) AS n FROM arriendo_camion")[0]["n"]
        m_or = fetch(conn, "SELECT COUNT(*) AS n FROM multa")[0]["n"]
        registro = registro_activo(conn)
        pendientes = len(fetch(conn, SQL_PENDIENTES)) if registro else 0
        cargas = fetch(conn, SQL_CARGAS) if registro else []
    n_mo = col.count_documents({"origen": "oracle"})
    tot = list(col.aggregate(PIPE_TOTAL_MULTAS))
    m_mo = tot[0]["n"] if tot else 0
    pruebas = col.count_documents({"origen": {"$ne": "oracle"}})

    with st.container(key="sync_kpis"):
        a, b, c, d = st.columns(4)
        a.metric("Arriendos en Oracle", int(n_or))
        b.metric("Arriendos en MongoDB", n_mo + pruebas)
        c.metric("Multas en Oracle", int(m_or))
        d.metric("Multas en MongoDB", m_mo)
    if pendientes:
        st.warning(f"Hay **{pendientes}** cambio(s) de Oracle esperando pasar a MongoDB. Se reintenta cada 30 segundos.")
    elif int(n_or) == n_mo and pruebas == 0 and int(m_or) == m_mo:
        st.success("Ambas bases están en sincronía.")
    else:
        st.warning("Las bases no coinciden todavía. Presiona *Sincronizar todo*.")

    borrar = False
    if pruebas:
        st.info(f"Hay **{pruebas}** documento(s) en MongoDB que no vienen de Oracle "
                "(datos de prueba de la evaluación anterior).")
        borrar = st.checkbox("Eliminar esos documentos de prueba al sincronizar")
    if st.button("Sincronizar todo", type="primary"):
        with st.spinner("Copiando desde Oracle a MongoDB..."):
            with oracle() as conn:
                r = cargar_todo(conn, col, borrar)
        st.session_state["resultado_sync"] = (
            f"Listo: {r['total']} arriendos desde Oracle · {r['nuevos']} nuevos · "
            f"{r['actualizados']} actualizados · {r['huerfanos']} ya no existían en Oracle · "
            f"{r['pruebas']} datos de prueba eliminados.")
        st.rerun()

    if not registro:
        st.info("Para que los cambios hechos directo en Oracle pasen solos a MongoDB, ejecuta **sql/05_cambios.sql** "
                "en SQL Developer, conectado como alumno.")
        return
    with st.container(border=True):
        titulo_tarjeta("Historial de cargas", "Cada vez que Oracle pasó datos a MongoDB")
        if not cargas:
            st.info("Todavía no hay cargas registradas.")
            return
        filas = [[int(c["id_carga"]), c["fecha"].strftime("%d-%m-%Y %H:%M:%S"),
                  "Copia completa" if c["tipo"] == "COMPLETA" else "Solo cambios", int(c["cambios"]),
                  int(c["guardados"]), int(c["eliminados"]), f"{c['segundos']:.2f} s".replace(".", ","),
                  chip("Correcta", "verde") if c["estado"] == "OK" else chip(c["detalle"] or "Error", "naranja")]
                 for c in cargas]
        pagina, n_pag, total_pag = paginar(filas, 8, "pag_cargas")
        st.markdown(tabla_html(["N°", "Fecha", "Tipo", "Cambios", "Guardados", "Eliminados", "Duración", "Resultado"],
                               pagina, derecha=("Cambios", "Guardados", "Eliminados", "Duración")),
                    unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")
