import pandas as pd
import streamlit as st

from truck.conexion import coleccion
from truck.pipelines import (
    PIPE_DETALLE_PEND,
    PIPE_DIAS_MARCA,
    PIPE_FACET,
    PIPE_GARANTIAS,
    PIPE_INGRESOS_MES,
    PIPE_MULTAS_PEND,
    PIPE_RENTABILIDAD,
    PIPE_TIPO_CLIENTE,
)
from truck.texto import clp
from truck.ui import (
    a_df,
    chip_estado,
    encabezado,
    grafico_barras,
    grafico_dona,
    grafico_meses,
    mostrar_grafico,
    mostrar_pipeline,
    tabla_html,
    titulo_tarjeta,
)


def pagina_dashboard():
    col = coleccion()
    encabezado("Dashboard", "Dashboard ejecutivo",
               "Todo se calcula en MongoDB Atlas con pipelines de agregación, sin JOIN y en una sola pasada de lectura.")
    total = col.count_documents({})
    if total == 0:
        st.info("Todavía no hay arriendos en MongoDB. Ve a **Sincronización** y "
                "presiona *Sincronizar todo* para copiar los datos desde Oracle.")
        return

    facet = list(col.aggregate(PIPE_FACET))[0]
    ingresos = sum(x["ingresos"] for x in facet["IngresosPorTipoCliente"])
    pend = facet["MultasPendientes"][0] if facet["MultasPendientes"] else {"monto_total": 0, "cantidad": 0}
    with st.container(key="kpis"):
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Arriendos consolidados", f"{total}")
        k2.metric("Ingresos por arriendos", clp(ingresos))
        k3.metric("Multas por cobrar", clp(pend["monto_total"]))
        k4.metric("Multas pendientes", f'{pend["cantidad"]}')
    mostrar_pipeline("Widget 6 · Reporte multi-métrica ($facet): estas 4 tarjetas salen de una sola consulta",
                     PIPE_FACET)

    c1, c2 = st.columns([5, 7])
    with c1:
        with st.container(border=True):
            titulo_tarjeta("Control de garantías", "Arriendos según la garantía aplicada")
            df = a_df(col.aggregate(PIPE_GARANTIAS))
            if not df.empty:
                mostrar_grafico(grafico_dona(df, "Tipo_Garantia", "Cantidad_Arriendos"))
            mostrar_pipeline("Widget 1 · Garantías ($group)", PIPE_GARANTIAS)
    with c2:
        with st.container(border=True):
            titulo_tarjeta("Ingresos por tipo de cliente", "Suma del total de arriendos, en pesos")
            df = a_df(col.aggregate(PIPE_TIPO_CLIENTE)).rename(columns={"_id": "Tipo de cliente"})
            if not df.empty:
                mostrar_grafico(grafico_barras(df, "Tipo de cliente", "Ingresos_Generados"))
            mostrar_pipeline("Widget 3 · Ingresos por segmento ($group)", PIPE_TIPO_CLIENTE)

    c3, c4 = st.columns(2)
    with c3:
        with st.container(border=True):
            titulo_tarjeta("Rentabilidad real por camión", "Top 10 por patente: arriendos más multas sin condonar, en pesos")
            df = a_df(col.aggregate(PIPE_RENTABILIDAD)).rename(columns={"_id": "Patente"}).head(10)
            if not df.empty:
                mostrar_grafico(grafico_barras(df, "Patente", "Ingreso_Total"))
            mostrar_pipeline("Widget 2 · Rentabilidad ($addFields + $group)", PIPE_RENTABILIDAD)
    with c4:
        with st.container(border=True):
            titulo_tarjeta("Días promedio de arriendo por marca", "Promedio de días solicitados")
            df = a_df(col.aggregate(PIPE_DIAS_MARCA)).rename(columns={"_id": "Marca"})
            if not df.empty:
                # un documento antiguo sin fechas.dias_solicitados da promedio nulo: se ignora
                df["PromedioDiasArriendo"] = pd.to_numeric(df["PromedioDiasArriendo"], errors="coerce").round(1)
                df = df.dropna(subset=["PromedioDiasArriendo"])
            if not df.empty:
                mostrar_grafico(grafico_barras(df, "Marca", "PromedioDiasArriendo", formato=True))
            mostrar_pipeline("Widget 5 · Promedio por marca ($avg)", PIPE_DIAS_MARCA)

    with st.container(border=True):
        titulo_tarjeta("Ingresos por mes", "Total de arriendos según su fecha de inicio, en pesos")
        df = a_df(col.aggregate(PIPE_INGRESOS_MES)).rename(columns={"_id": "Mes"})
        if not df.empty:
            mostrar_grafico(grafico_meses(df))
        mostrar_pipeline("Widget 7 · Ingresos por mes ($dateToString + $group)", PIPE_INGRESOS_MES)

    with st.container(border=True):
        titulo_tarjeta("Alerta: multas pendientes de cobro", "Multas que todavía no se pagan ni se condonan")
        det = a_df(col.aggregate(PIPE_DETALLE_PEND))
        if det.empty:
            st.success("No hay multas pendientes de cobro.")
        else:
            filas = [[r["_id"], r["cliente"], r["patente"], int(r["id_multa"]), r["tipo"].capitalize(),
                      clp(r["monto"]), chip_estado("PENDIENTE")] for r in det.to_dict("records")]
            st.markdown(tabla_html(["Arriendo", "Cliente", "Patente", "N° multa", "Tipo", "Monto (CLP)", "Estado"],
                                   filas, derecha=("Monto (CLP)",)), unsafe_allow_html=True)
        mostrar_pipeline("Widget 4 · Multas pendientes ($unwind + $match + $group)", PIPE_MULTAS_PEND)
