import datetime as dt
import json
import re

import oracledb
import pandas as pd
import streamlit as st
from pymongo.errors import PyMongoError

from truck.conexion import (
    coleccion,
    coleccion_mantenimiento,
    error_mongo,
    error_oracle,
    fetch,
    guardar_en_mongo,
    mongo_uri,
    oracle,
    probar_conexiones,
)
from truck.config import GARANTIA_POR_DEFECTO, TIPOS_MULTA, cargar_por_defecto
from truck.consultas import (
    SQL_ARRIENDOS_CAMION,
    SQL_CAMIONES,
    SQL_CLIENTES,
    SQL_COBRANZA,
    SQL_COMUNAS,
    SQL_EMPLEADOS,
    SQL_ESTADOS_CIVILES,
    SQL_MARCAS,
    SQL_TIPOS_CAMION,
    SQL_TIPOS_CLIENTE,
    fetch_arriendos,
)
from truck.estilos import inyectar_estilos, logo
from truck.pipelines import (
    PIPE_CLIENTES_PEND,
    PIPE_DETALLE_PEND,
    PIPE_DIAS_MARCA,
    PIPE_FACET,
    PIPE_GARANTIAS,
    PIPE_LISTA_CLIENTES,
    PIPE_LOOKUP,
    PIPE_MULTAS_PEND,
    PIPE_RENTABILIDAD,
    PIPE_TIPO_CLIENTE,
    PIPE_TOTAL_MULTAS,
)
from truck.sync import multa_doc, sincronizar_todo, sincronizar_uno
from truck.texto import (
    PATRON_NOMBRE,
    clp,
    detalle_multa,
    fecha,
    formato_rut,
    iniciales,
    limpiar_texto,
    nombre_cliente,
    nombre_titulo,
    partir_rut,
    sin_tildes,
    telefono_o_error,
)
from truck.ui import (
    a_df,
    chip,
    chip_estado,
    encabezado,
    esc,
    grafico_barras,
    grafico_dona,
    mostrar_grafico,
    mostrar_pipeline,
    paginar,
    separador,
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


def dv_oracle(conn, numero):
    """Dígito verificador calculado por la función pkg_truck_rental.fn_dv_rut de Oracle."""
    return conn.cursor().callfunc("pkg_truck_rental.fn_dv_rut", str, [int(numero)])


def pagina_nuevo_cliente():
    encabezado("Nuevo cliente", "Registrar un cliente",
               "Se guarda en Oracle con el procedimiento sp_registrar_cliente. En MongoDB aparecerá junto con su primer "
               "arriendo, porque ahí el cliente va embebido.")
    if "cliente_creado" in st.session_state:
        st.success(st.session_state.pop("cliente_creado"))
    with oracle() as conn:
        tipos = {t["id_tipo_cli"]: t["nombre_tipo_cli"] for t in fetch(conn, SQL_TIPOS_CLIENTE)}
        estados = {e["id_estado_civil"]: e["nombre_estado_civil"] for e in fetch(conn, SQL_ESTADOS_CIVILES)}
        comunas = {c["id_comuna"]: c["nombre_comuna"] for c in fetch(conn, SQL_COMUNAS)}

    v = st.session_state.get("version_cliente", 0)  # cambia al guardar, para dejar el formulario vacío
    with st.container(border=True):
        with st.form(f"form_cliente_{v}", border=False):
            separador("usuario", "Datos personales")
            a, b = st.columns(2)
            rut = a.text_input("RUT con dígito verificador", placeholder="12.345.678-5", key=f"nc_rut_{v}")
            nacimiento = b.date_input("Fecha de nacimiento (opcional)", value=None, key=f"nc_nac_{v}",
                                      min_value=dt.date(1900, 1, 1), max_value=dt.date.today(), format="DD/MM/YYYY")
            c, d = st.columns(2)
            pnombre = c.text_input("Primer nombre", max_chars=30, key=f"nc_pn_{v}")
            snombre = d.text_input("Segundo nombre (opcional)", max_chars=30, key=f"nc_sn_{v}")
            e, f = st.columns(2)
            appaterno = e.text_input("Apellido paterno", max_chars=30, key=f"nc_ap_{v}")
            apmaterno = f.text_input("Apellido materno", max_chars=30, key=f"nc_am_{v}")

            separador("documento", "Contacto")
            direccion = st.text_input("Dirección", max_chars=60, key=f"nc_dir_{v}")
            g, h, i = st.columns(3)
            comuna = g.selectbox("Comuna (opcional)", [None] + list(comunas), key=f"nc_com_{v}",
                                 format_func=lambda x: "Sin comuna" if x is None else comunas[x])
            celular = h.text_input("Celular (opcional)", placeholder="56912345678", max_chars=16, key=f"nc_cel_{v}")
            fono = i.text_input("Teléfono fijo (opcional)", placeholder="224567890", max_chars=16, key=f"nc_fono_{v}")

            separador("moneda", "Datos comerciales")
            j, k, m = st.columns(3)
            renta = j.number_input("Renta mensual (CLP)", min_value=0, max_value=9999999, value=None, step=10000,
                                   placeholder="300000", key=f"nc_renta_{v}")
            tipo = k.selectbox("Tipo de cliente", list(tipos), index=None, placeholder="Elige una opción",
                               key=f"nc_tipo_{v}", format_func=lambda x: tipos[x].title())
            estado = m.selectbox("Estado civil", list(estados), index=None, placeholder="Elige una opción",
                                 key=f"nc_ec_{v}", format_func=lambda x: estados[x].capitalize())
            guardar = st.form_submit_button("Registrar cliente", type="primary")

    if not guardar:
        return

    errores = []
    numrun = dv = None
    try:
        numrun, dv = partir_rut(rut)
    except ValueError as e:
        errores.append(str(e))
    datos = {}
    for clave, valor, etiqueta in [("pn", pnombre, "Primer nombre"), ("ap", appaterno, "Apellido paterno"),
                                   ("am", apmaterno, "Apellido materno")]:
        limpio = limpiar_texto(valor)
        if not limpio:
            errores.append(f"{etiqueta}: es obligatorio.")
        elif not PATRON_NOMBRE.fullmatch(limpio):
            errores.append(f"{etiqueta}: usa solo letras.")
        datos[clave] = limpio
    datos["sn"] = limpiar_texto(snombre) or None
    if datos["sn"] and not PATRON_NOMBRE.fullmatch(datos["sn"]):
        errores.append("Segundo nombre: usa solo letras.")
    datos["dir"] = limpiar_texto(direccion)
    if not datos["dir"]:
        errores.append("Dirección: es obligatoria.")
    if renta is None or int(renta) <= 0:
        errores.append("Renta mensual: escribe un monto mayor a 0.")
    if tipo is None:
        errores.append("Tipo de cliente: elige una opción.")
    if estado is None:
        errores.append("Estado civil: elige una opción.")
    cel = telefono_o_error(celular, "Celular", errores)
    fijo = telefono_o_error(fono, "Teléfono fijo", errores)

    try:
        with oracle() as conn:
            if numrun is not None:  # primero se revisa si el RUT ya existe, y recién después su dígito
                previo = fetch(conn, "SELECT pnombre_cli, snombre_cli, appaterno_cli FROM cliente "
                                     "WHERE numrun_cli = :p_run", {"p_run": numrun})
                if previo:
                    errores.append(f"Ya existe un cliente con el RUT {formato_rut(numrun)}: {nombre_cliente(previo[0])}.")
                else:
                    correcto = dv_oracle(conn, numrun)
                    if dv != correcto:
                        errores.append(f"El dígito verificador no corresponde: para {formato_rut(numrun)} "
                                       f"debería ser {correcto}.")
            if errores:
                st.error("**Revisa estos datos antes de guardar:**\n\n" + "\n".join(f"- {t}" for t in errores))
                return
            cur = conn.cursor()
            cur.callproc("pkg_truck_rental.sp_registrar_cliente", [
                numrun, dv, datos["ap"], datos["am"], datos["pn"], datos["sn"], datos["dir"], cel, fijo,
                int(renta), dt.datetime.combine(nacimiento, dt.time.min) if nacimiento else None,
                comuna, tipo, estado])
            conn.commit()
    except oracledb.Error as e:
        st.error(error_oracle(e))
        return
    nombre = nombre_cliente({"pnombre_cli": datos["pn"], "snombre_cli": datos["sn"], "appaterno_cli": datos["ap"]})
    st.session_state["cliente_creado"] = (
        f"Cliente {nombre} (RUT {formato_rut(numrun)}-{dv}) guardado en Oracle. Ya puedes elegirlo en "
        "Nuevo arriendo; en MongoDB aparecerá con su primer arriendo.")
    st.session_state["version_cliente"] = v + 1
    st.rerun()


def pagina_nuevo_camion():
    encabezado("Nuevo camión", "Registrar un camión",
               "Se guarda en Oracle con el procedimiento sp_registrar_camion. En MongoDB aparecerá junto con su primer "
               "arriendo, porque ahí el camión va embebido.")
    if "camion_creado" in st.session_state:
        st.success(st.session_state.pop("camion_creado"))
    with oracle() as conn:
        marcas = {m["id_marca"]: m["nombre_marca"] for m in fetch(conn, SQL_MARCAS)}
        tipos = {t["id_tipo_camion"]: t["nombre_tipo_camion"] for t in fetch(conn, SQL_TIPOS_CAMION)}
        empleados = {int(e["numrun_emp"]): e for e in fetch(conn, SQL_EMPLEADOS)}

    v = st.session_state.get("version_camion", 0)  # cambia al guardar, para dejar el formulario vacío
    with st.container(border=True):
        with st.form(f"form_camion_{v}", border=False):
            separador("camion", "Datos del camión")
            a, b, c = st.columns(3)
            patente = a.text_input("Patente", placeholder="AB1234", max_chars=6, key=f"ncam_pat_{v}")
            marca = b.selectbox("Marca", list(marcas), index=None, placeholder="Elige una opción",
                                key=f"ncam_marca_{v}", format_func=lambda x: marcas[x])
            tipo = c.selectbox("Tipo de camión", list(tipos), index=None, placeholder="Elige una opción",
                               key=f"ncam_tipo_{v}", format_func=lambda x: tipos[x])
            d, e, f = st.columns(3)
            color = d.text_input("Color", placeholder="Rojo", max_chars=15, key=f"ncam_color_{v}")
            motor = e.text_input("Motor (litros)", placeholder="2.6", max_chars=5, key=f"ncam_motor_{v}")
            anio = f.number_input("Año (opcional)", min_value=1980, max_value=dt.date.today().year + 1, value=None,
                                  step=1, placeholder=str(dt.date.today().year - 3), key=f"ncam_anio_{v}")

            separador("moneda", "Valores")
            g, h = st.columns(2)
            valor = g.number_input("Valor de arriendo por día (CLP)", min_value=0, max_value=9999999, value=None,
                                   step=1000, placeholder="30000", key=f"ncam_valor_{v}")
            garantia = h.number_input("Garantía por día (CLP, opcional)", min_value=0, max_value=999999, value=None,
                                      step=10000, placeholder="Vacío: garantía por defecto", key=f"ncam_gar_{v}")
            responsable = st.selectbox("Empleado responsable (opcional)", [None] + list(empleados),
                                       key=f"ncam_emp_{v}", format_func=lambda x: "Sin empleado" if x is None else
                                       f"{nombre_titulo(empleados[x]['pnombre_emp'] + ' ' + empleados[x]['appaterno_emp'])}"
                                       f" · {formato_rut(x)}-{empleados[x]['dvrun_emp']}")
            st.caption("Si dejas la garantía vacía, el camión usa la garantía por defecto de "
                       f"{clp(GARANTIA_POR_DEFECTO)} (regla de la Evaluación 2).")
            guardar = st.form_submit_button("Registrar camión", type="primary")

    if not guardar:
        return

    errores = []
    pat = re.sub(r"\s", "", patente or "").upper()
    if not re.fullmatch(r"[A-Z0-9]{6}", pat):
        errores.append("Patente: escribe 6 letras o números, por ejemplo AB1234.")
    if marca is None:
        errores.append("Marca: elige una opción.")
    if tipo is None:
        errores.append("Tipo de camión: elige una opción.")
    col_limpio = limpiar_texto(color)
    if not col_limpio:
        errores.append("Color: es obligatorio.")
    elif not PATRON_NOMBRE.fullmatch(col_limpio):
        errores.append("Color: usa solo letras.")
    mot = re.sub(r"\s", "", motor or "").replace(",", ".")
    if not mot:
        errores.append("Motor: es obligatorio.")
    elif not re.fullmatch(r"\d{1,2}(\.\d)?", mot):
        errores.append("Motor: escribe los litros, por ejemplo 2.6.")
    if valor is None or int(valor) <= 0:
        errores.append("Valor de arriendo por día: escribe un monto mayor a 0.")
    if garantia is not None and int(garantia) <= 0:
        errores.append("Garantía por día: déjala vacía o escribe un monto mayor a 0.")

    try:
        with oracle() as conn:
            if re.fullmatch(r"[A-Z0-9]{6}", pat):  # primero se revisa si la patente ya existe
                previo = fetch(conn, "SELECT m.nombre_marca, t.nombre_tipo_camion FROM camion c "
                                     "JOIN marca m ON m.id_marca = c.id_marca "
                                     "JOIN tipo_camion t ON t.id_tipo_camion = c.id_tipo_camion "
                                     "WHERE c.nro_patente = :p_pat", {"p_pat": pat})
                if previo:
                    errores.append(f"Ya existe el camión {pat}: {previo[0]['nombre_marca']} · "
                                   f"{previo[0]['nombre_tipo_camion']}.")
            if errores:
                st.error("**Revisa estos datos antes de guardar:**\n\n" + "\n".join(f"- {t}" for t in errores))
                return
            cur = conn.cursor()
            cur.callproc("pkg_truck_rental.sp_registrar_camion", [
                pat, col_limpio.capitalize(), mot, int(anio) if anio is not None else None, int(valor),
                int(garantia) if garantia is not None else None, tipo, responsable, marca])
            conn.commit()
    except oracledb.Error as e:
        st.error(error_oracle(e))
        return
    st.session_state["camion_creado"] = (
        f"Camión {pat} ({marcas[marca]}) guardado en Oracle. Ya puedes elegirlo en Nuevo arriendo; "
        "en MongoDB aparecerá con su primer arriendo.")
    st.session_state["version_camion"] = v + 1
    st.rerun()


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
                res = col.update_one({"id_oracle": int(id_arr)}, {"$push": {"multas": nueva}})
                if res.matched_count == 0:  # el arriendo aun no estaba en Mongo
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
                                        value=10000 * pendiente["dias"], key="monto_retraso"))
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


PAGINAS = {
    "Dashboard": (pagina_dashboard, "panel"),
    "Clientes": (pagina_clientes, "usuario"),
    "Nuevo cliente": (pagina_nuevo_cliente, "usuario_mas"),
    "Nuevo camión": (pagina_nuevo_camion, "camion_mas"),
    "Nuevo arriendo": (pagina_nuevo_arriendo, "camion"),
    "Multas": (pagina_multas, "alerta"),
    "Arriendos": (pagina_arriendos, "lista"),
    "Mantenimiento": (pagina_mantenimiento, "herramienta"),
    "Sincronización": (pagina_sincronizacion, "sync"),
}


def pantalla_login():
    v = cargar_por_defecto()
    with st.container(key="login"):
        st.markdown(
            f'<div class="tr-login-cab">{logo(54)}<h2>Iniciar sesión</h2>'
            '<p>Conecta Oracle y MongoDB para entrar a Truck Rental</p></div>', unsafe_allow_html=True)
        with st.form("form_conexion", border=False):
            separador("base", "Oracle")
            o_user = st.text_input("Usuario Oracle", v["o_user"], autocomplete="off")
            o_pass = st.text_input("Contraseña Oracle", type="password", autocomplete="new-password")
            separador("base", "MongoDB Atlas")
            m_user = st.text_input("Usuario MongoDB", v["m_user"], autocomplete="off")
            m_pass = st.text_input("Contraseña MongoDB", type="password", autocomplete="new-password")
            with st.expander("Ajustes de conexión"):
                o_host = st.text_input("Host de Oracle", v["o_host"])
                o_port = st.text_input("Puerto de Oracle", v["o_port"])
                o_serv = st.text_input("Servicio de Oracle", v["o_serv"])
                m_host = st.text_input("Servidor de MongoDB", v["m_host"])
                m_db = st.text_input("Base de datos de MongoDB", v["m_db"])
            enviar = st.form_submit_button("Conectar", type="primary", width="stretch")
        st.markdown('<p class="tr-nota">Las contraseñas solo viven en esta sesión: no se guardan en ningún archivo.</p>',
                    unsafe_allow_html=True)
    if enviar:
        if not o_pass or not m_pass:
            st.error("Escribe las dos contraseñas.")
            return
        if not o_user or not m_user:
            st.error("Escribe el usuario de Oracle y el usuario de MongoDB.")
            return
        uri = mongo_uri(m_user, m_pass, m_host)
        with st.spinner("Probando conexiones..."):
            errores = probar_conexiones(o_host, o_port, o_serv, o_user, o_pass, uri)
        if errores:
            for e in errores:
                st.error(e)
            return
        st.session_state["cfg"] = {
            "o_host": o_host, "o_port": o_port, "o_serv": o_serv, "o_user": o_user,
            "o_pass": o_pass, "m_uri": uri, "m_db": m_db, "m_user": m_user,
        }
        st.rerun()


def barra_lateral():
    cfg = st.session_state["cfg"]
    with st.sidebar:
        st.markdown(f'<div class="tr-marca">{logo(38)}<b>Truck Rental</b></div>', unsafe_allow_html=True)
        st.markdown('<div class="tr-seccion">Menú</div>', unsafe_allow_html=True)
        pagina = st.radio("Menú", list(PAGINAS), label_visibility="collapsed")
        st.markdown(
            '<div class="tr-conexion">'
            f'<div><span class="tr-punto"></span>Oracle<small>{esc(cfg["o_user"])} · {esc(cfg["o_serv"])}</small></div>'
            f'<div><span class="tr-punto"></span>MongoDB<small>{esc(cfg["m_db"])}</small></div></div>',
            unsafe_allow_html=True)
        if st.button("Desconectar", width="stretch"):
            del st.session_state["cfg"]
            st.rerun()
    return pagina


def main():
    st.set_page_config(page_title="Truck Rental", page_icon=":material/local_shipping:", layout="wide")
    autenticado = "cfg" in st.session_state
    inyectar_estilos([icono for _, icono in PAGINAS.values()], autenticado)
    if not autenticado:
        pantalla_login()
        return
    pagina = barra_lateral()
    try:
        PAGINAS[pagina][0]()
    except oracledb.Error as e:
        st.error("Oracle: " + error_oracle(e))
    except PyMongoError as e:
        st.error("MongoDB: " + error_mongo(e))


if __name__ == "__main__":
    main()
