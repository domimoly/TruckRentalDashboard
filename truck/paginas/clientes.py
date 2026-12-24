import re

import streamlit as st

from truck.conexion import coleccion
from truck.pipelines import PIPE_LISTA_CLIENTES
from truck.texto import clp, detalle_multa, fecha, formato_rut, iniciales, sin_tildes
from truck.ui import chip, chip_estado, encabezado, esc, mostrar_pipeline, paginar, tabla_html, titulo_tarjeta


def pagina_clientes():
    col = coleccion()
    encabezado("Clientes", "Ficha del cliente",
               "Busca por nombre o RUT y mira su estado, sus arriendos y sus multas en una sola pantalla.")
    lista = list(col.aggregate(PIPE_LISTA_CLIENTES))
    if not lista:
        st.info("Todavía no hay arriendos en MongoDB. Ve a **Sincronización** y "
                "presiona *Sincronizar todo* para copiar los datos desde Oracle.")
        return

    with st.container(border=True):
        a, b = st.columns(2)
        consulta = a.text_input("Buscar cliente", placeholder="Nombre o RUT, por ejemplo: Uval o 10586995")
        palabras = sin_tildes(consulta).split()
        digitos = re.sub(r"\D", "", consulta)
        coincidencias = [
            c for c in lista
            if (not palabras and not digitos)
            or (palabras and all(p in sin_tildes(c.get("nombre", "")) for p in palabras))
            or (digitos and digitos in str(c["_id"]))
        ]
        if not coincidencias:
            b.selectbox("Cliente", [], disabled=True, placeholder="Sin resultados")
        else:
            rut = b.selectbox(f"Cliente ({len(coincidencias)} coincidencia(s))", [c["_id"] for c in coincidencias],
                              format_func=lambda r: next(f"{c['nombre']} · {formato_rut(r)}"
                                                         for c in coincidencias if c["_id"] == r))
    if not coincidencias:
        st.info("No hay clientes que coincidan con la búsqueda.")
        return

    docs = list(col.find({"cliente.rut": rut}).sort("id_oracle", 1))
    nombre = docs[0]["cliente"].get("nombre", rut)
    tipo = docs[0]["cliente"].get("tipo_cliente", "—")
    multas = [(d, m) for d in docs for m in d.get("multas", [])]
    pendientes = [m for _, m in multas if m.get("estado") == "PENDIENTE"]
    por_cobrar = sum(m["monto"] for m in pendientes)
    total = sum(d["finanzas"]["total_arriendo"] for d in docs)
    en_curso = [d for d in docs if d.get("fechas", {}).get("devolucion") is None]
    inicios = [d["fechas"]["inicio"] for d in docs if d.get("fechas", {}).get("inicio")]

    estado = chip("Con multas pendientes", "naranja") if pendientes else chip("Al día", "verde")
    chips = f"{estado}{chip('Arriendo en curso', 'celeste') if en_curso else ''}{chip('Cliente ' + tipo, 'lila')}"
    with st.container(border=True):
        st.markdown(
            f'<div class="tr-ficha"><div class="tr-avatar">{esc(iniciales(nombre))}</div>'
            f'<div class="tr-ficha-datos"><div class="tr-ficha-nombre">{esc(nombre)}</div>'
            f'<div class="tr-ficha-sub">RUT {esc(formato_rut(rut))}</div>'
            f'<div class="tr-ficha-chips">{chips}</div></div>'
            f'<div class="tr-ficha-saldo"><small>Saldo por cobrar</small>'
            f'<b class="{"deuda" if por_cobrar else ""}">{esc(clp(por_cobrar))}</b></div></div>',
            unsafe_allow_html=True)

    with st.container(key="kpis"):
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Arriendos realizados", f"{len(docs)}")
        k2.metric("Total en arriendos", clp(total))
        k3.metric("Multas pendientes", f"{len(pendientes)}")
        k4.metric("Último arriendo", fecha(max(inicios)) if inicios else "—")

    with st.container(border=True):
        titulo_tarjeta("Arriendos del cliente", "Cada fila es un documento de MongoDB")
        filas = [[d["_id"], d["camion"]["patente"], d["camion"]["marca"], fecha(d["fechas"].get("inicio")),
                  fecha(d["fechas"].get("devolucion")), d["fechas"].get("dias_solicitados", "—"),
                  clp(d["finanzas"]["total_arriendo"]),
                  chip("En curso", "celeste") if d["fechas"].get("devolucion") is None else chip("Finalizado", "verde")]
                 for d in docs]
        pagina, n_pag, total_pag = paginar(filas, 8, "pag_cli_arriendos")
        st.markdown(tabla_html(["Arriendo", "Patente", "Marca", "Inicio", "Devolución", "Días", "Total", "Estado"],
                               pagina, derecha=("Días", "Total")), unsafe_allow_html=True)
        if total_pag > 1:
            st.caption(f"Página {n_pag} de {total_pag}")

    with st.container(border=True):
        titulo_tarjeta("Multas del cliente", "Pendientes, pagadas y condonadas")
        if not multas:
            st.success("Este cliente no tiene multas.")
        else:
            filas = [[m["id_multa"], d["_id"], d["camion"]["patente"], m["tipo"].capitalize(), detalle_multa(m),
                      clp(m["monto"]), chip_estado(m["estado"])] for d, m in multas]
            pagina, n_pag, total_pag = paginar(filas, 8, "pag_cli_multas")
            st.markdown(tabla_html(["N° multa", "Arriendo", "Patente", "Tipo", "Detalle", "Monto (CLP)", "Estado"],
                                   pagina, derecha=("Monto (CLP)",)), unsafe_allow_html=True)
            if total_pag > 1:
                st.caption(f"Página {n_pag} de {total_pag}")
    mostrar_pipeline("Clientes · documentos del cliente ($match)", [{"$match": {"cliente.rut": rut}}])
