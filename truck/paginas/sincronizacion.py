import streamlit as st

from truck.conexion import coleccion, fetch, oracle
from truck.pipelines import PIPE_TOTAL_MULTAS
from truck.sync import sincronizar_todo
from truck.ui import encabezado


def pagina_sincronizacion():
    col = coleccion()
    encabezado("Sincronización", "Sincronización Oracle → MongoDB",
               "Oracle es la fuente de verdad. Aquí puedes revisar si ambas bases coinciden y volver a copiar todo.")
    if "resultado_sync" in st.session_state:
        st.success(st.session_state.pop("resultado_sync"))
    with oracle() as conn:
        n_or = fetch(conn, "SELECT COUNT(*) AS n FROM arriendo_camion")[0]["n"]
        m_or = fetch(conn, "SELECT COUNT(*) AS n FROM multa")[0]["n"]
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
    if int(n_or) == n_mo and pruebas == 0 and int(m_or) == m_mo:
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
                r = sincronizar_todo(conn, col, borrar)
        st.session_state["resultado_sync"] = (
            f"Listo: {r['total']} arriendos desde Oracle · {r['nuevos']} nuevos · "
            f"{r['actualizados']} actualizados · {r['huerfanos']} ya no existían en Oracle · "
            f"{r['pruebas']} datos de prueba eliminados.")
        st.rerun()
