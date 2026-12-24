import html
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from truck.estilos import APAGADO, BORDE, ESTADO_TONO, PALETA, TARJETA, TEXTO, TINTA, svg


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


class Crudo(str):
    """Texto que ya es HTML seguro (no se vuelve a escapar)."""


def esc(valor):
    return html.escape(str(valor)).replace("$", "&#36;")


def chip(texto, tono):
    return Crudo(f'<span class="tr-chip c-{tono}"><i></i>{esc(texto)}</span>')


def chip_estado(estado):
    return chip(estado.capitalize(), ESTADO_TONO.get(estado, "gris"))


def tabla_html(columnas, filas, derecha=()):
    """Tabla con el estilo de la app. Cada celda es texto (se escapa) o un Crudo (chip)."""
    if not filas:
        return '<div class="tr-vacio">Sin resultados.</div>'
    cab = "".join(f'<th class="{"r" if c in derecha else ""}">{esc(c)}</th>' for c in columnas)
    cuerpo = "".join(
        "<tr>" + "".join(
            f'<td class="{"r" if c in derecha else ""}">{v if isinstance(v, Crudo) else esc(v)}</td>'
            for c, v in zip(columnas, fila)) + "</tr>"
        for fila in filas)
    return (f'<div class="tr-tabla-wrap"><table class="tr-tabla"><thead><tr>{cab}</tr></thead>'
            f'<tbody>{cuerpo}</tbody></table></div>')


def encabezado(seccion, titulo, descripcion=""):
    st.markdown(f'<div class="tr-migas">Truck Rental<span>/</span><b>{esc(seccion)}</b></div>', unsafe_allow_html=True)
    st.title(titulo)
    if descripcion:
        st.caption(descripcion)


def titulo_tarjeta(titulo, subtitulo=""):
    sub = f'<div class="tr-card-s">{esc(subtitulo)}</div>' if subtitulo else ""
    st.markdown(f'<div class="tr-card-t">{esc(titulo)}</div>{sub}', unsafe_allow_html=True)


def separador(icono, texto):
    st.markdown(f'<div class="tr-sep">{svg(icono, 16)}<span>{esc(texto)}</span></div>', unsafe_allow_html=True)


def estilo_grafico(fig, leyenda=False, alto=300):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=alto, showlegend=leyenda,
        margin=dict(l=4, r=4, t=6, b=4), font=dict(family="Inter, Segoe UI, sans-serif", color=APAGADO, size=12),
        hoverlabel=dict(bgcolor="#1E1E1E", font_color=TEXTO, bordercolor="#1E1E1E"),
        legend=dict(font=dict(color="#D6D6D6"), bgcolor="rgba(0,0,0,0)"),
    )
    fig.update_xaxes(title=None, showgrid=False, linecolor=BORDE, tickfont=dict(color=APAGADO), automargin=True)
    fig.update_yaxes(title=None, gridcolor="rgba(255,255,255,0.07)", zeroline=False, tickfont=dict(color=APAGADO),
                     automargin=True, tickformat="~s")
    return fig


def grafico_barras(df, x, y, formato=".3s"):
    fig = px.bar(df, x=x, y=y, color=x, color_discrete_sequence=PALETA, text_auto=formato)
    fig.update_traces(marker_cornerradius=10, textposition="outside", cliponaxis=False,
                      textfont=dict(color=APAGADO, size=11))
    return estilo_grafico(fig)


def grafico_meses(df):
    """Barras por mes. Los meses sin arriendos quedan en cero para que se note el vacío."""
    meses = pd.period_range(df["Mes"].min(), df["Mes"].max(), freq="M")
    df = df.set_index(pd.PeriodIndex(df["Mes"], freq="M")).reindex(meses)[["Ingresos", "Arriendos"]].fillna(0)
    fig = px.bar(x=[f"{MESES[m.month - 1]} {m.year}" for m in meses], y=df["Ingresos"],
                 custom_data=[df["Arriendos"].astype(int)])
    fig.update_traces(marker_color=PALETA[0], marker_cornerradius=8, cliponaxis=False, textposition="outside",
                      text=[f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}k" if v else "" for v in df["Ingresos"]],
                      textfont=dict(color=APAGADO, size=11),
                      hovertemplate="%{x}<br>$%{y:,.0f}<br>%{customdata[0]} arriendo(s)<extra></extra>")
    return estilo_grafico(fig)


def grafico_dona(df, nombres, valores):
    fig = px.pie(df, names=nombres, values=valores, hole=0.64, color=nombres,
                 color_discrete_map={"REAL": "#35B8A5", "POR DEFECTO": "#FFD23F"},
                 color_discrete_sequence=PALETA)
    fig.update_traces(textinfo="percent", textfont=dict(color=TINTA, size=12), sort=False,
                      marker=dict(line=dict(color=TARJETA, width=4)))
    fig = estilo_grafico(fig, leyenda=True)
    fig.update_layout(legend=dict(orientation="v", x=1.0, y=0.5, font=dict(color="#D6D6D6")))
    return fig


def mostrar_grafico(fig):
    st.plotly_chart(fig, theme=None, width="stretch", config={"displayModeBar": False})


def mostrar_pipeline(titulo, pipeline):
    with st.expander(f"Ver la consulta de MongoDB · {titulo}"):
        st.code(json.dumps(pipeline, indent=2, ensure_ascii=False), language="json")


def paginar(filas, por_pagina=10, clave="pagina_tabla"):
    """Devuelve (filas de la pagina actual, pagina). Dibuja los numeros de pagina como chips."""
    n_pag = max(1, -(-len(filas) // por_pagina))
    pag = 1
    if n_pag > 1:
        with st.container(key=f"paginas_{clave}"):
            elegida = st.segmented_control("Página", list(range(1, n_pag + 1)), default=1, key=clave,
                                           label_visibility="collapsed")
        pag = elegida or 1
    ini = (pag - 1) * por_pagina
    return filas[ini:ini + por_pagina], pag, n_pag


def a_df(cursor):
    return pd.DataFrame(list(cursor))
