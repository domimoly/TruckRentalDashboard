import datetime as dt

import streamlit as st

from truck import calidad
from truck.conexion import coleccion, oracle
from truck.config import MULTA_POR_DIA
from truck.sync import armar_docs
from truck.texto import clp, fecha
from truck.ui import chip, encabezado, paginar, tabla_html, titulo_tarjeta


def pagina_calidad():
    encabezado("Calidad de datos", "Calidad de datos",
               "Revisa los arriendos guardados y muestra lo que habría que corregir o cobrar.")
    docs = list(coleccion().find({"origen": "oracle"}).sort("id_oracle", 1))
    if not docs:
        st.info("Todavía no hay arriendos en MongoDB. Ve a **Sincronización** y "
                "presiona *Sincronizar todo* para copiar los datos desde Oracle.")
        return
    with oracle() as conn:
        en_oracle = armar_docs(conn)

    tarde = calidad.tarde(docs)
    sin_multa = calidad.tarde_sin_multa(docs)
    pares = calidad.cruces(docs)
    cruzados = {d["_id"] for a, b, _ in pares for d in (a, b)}

    with st.container(key="sync_kpis"):
        a, b, c, d = st.columns(4)
        a.metric("Arriendos revisados", len(docs))
        b.metric("Devueltos tarde", len(tarde))
        c.metric("Tarde y sin multa", len(sin_multa))
        d.metric("Con fechas cruzadas", len(cruzados))

    hoy = dt.datetime.combine(dt.date.today(), dt.time.min)
    revisiones = [
        ("Oracle y MongoDB guardan lo mismo en cada arriendo", len(calidad.distintos(en_oracle, docs))),
        ("La devolución no es anterior al inicio", len(calidad.devueltos_antes_de_partir(docs))),
        ("El total es el valor por día multiplicado por los días", len(calidad.total_distinto(docs))),
        ("Los días de la multa por retraso son los reales", len(calidad.multa_con_otros_dias(docs))),
        ("No hay arriendos vencidos sin devolver", len(calidad.sin_devolver(docs, hoy))),
        ("Todo arriendo devuelto tarde tiene su multa", len(sin_multa)),
        ("Un camión no está en dos arriendos a la vez", len(cruzados)),
    ]
    with st.container(border=True):
        titulo_tarjeta("Revisiones", "Cada regla se comprueba en todos los arriendos")
        st.markdown(tabla_html(
            ["Regla", "Arriendos por revisar", "Resultado"],
            [[r, n, chip("Revisar", "naranja") if n else chip("Se cumple", "verde")] for r, n in revisiones],
            derecha=("Arriendos por revisar",)), unsafe_allow_html=True)

    t1, t2 = st.tabs(["Retrasos sin multa", "Fechas cruzadas"])
    with t1:
        retrasos(sin_multa)
    with t2:
        fechas_cruzadas(pares)


def retrasos(docs):
    if not docs:
        st.success("Todos los arriendos devueltos tarde tienen su multa.")
        return
    dias = sum(calidad.atraso(d) for d in docs)
    st.caption(f"Suman {dias} días de atraso. A {clp(MULTA_POR_DIA)} por día, serían {clp(dias * MULTA_POR_DIA)} sin cobrar.")
    filas = [[d["_id"], d["cliente"]["nombre"], d["camion"]["patente"], fecha(calidad.plazo(d)),
              fecha(d["fechas"]["devolucion"]), calidad.atraso(d), clp(calidad.atraso(d) * MULTA_POR_DIA)]
             for d in sorted(docs, key=calidad.atraso, reverse=True)]
    with st.container(border=True):
        pagina, n_pag, total_pag = paginar(filas, 10, "pag_retrasos")
        st.markdown(tabla_html(["Arriendo", "Cliente", "Patente", "Debía volver", "Volvió", "Días de atraso",
                                "Multa sugerida"], pagina, derecha=("Días de atraso", "Multa sugerida")),
                    unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")


def fechas_cruzadas(pares):
    if not pares:
        st.success("Ningún camión tiene arriendos con fechas cruzadas.")
        return
    st.caption("La app no deja registrar arriendos que se crucen: estos vienen del script del taller o se "
               "ingresaron directo en Oracle.")

    def rango(d):
        return f"{fecha(d['fechas']['inicio'])} al {fecha(d['fechas']['devolucion'] or calidad.plazo(d))}"
    filas = [[a["camion"]["patente"], a["_id"], rango(a), b["_id"], rango(b), dias] for a, b, dias in pares]
    with st.container(border=True):
        pagina, n_pag, total_pag = paginar(filas, 10, "pag_cruces")
        st.markdown(tabla_html(["Patente", "Arriendo", "Fechas", "Se cruza con", "Fechas del otro", "Días en común"],
                               pagina, derecha=("Días en común",)), unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")
