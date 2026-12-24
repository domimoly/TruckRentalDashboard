import datetime as dt

import oracledb
import streamlit as st

from truck.conexion import error_oracle, fetch, oracle
from truck.consultas import SQL_COMUNAS, SQL_ESTADOS_CIVILES, SQL_TIPOS_CLIENTE
from truck.texto import PATRON_NOMBRE, formato_rut, limpiar_texto, nombre_cliente, partir_rut, telefono_o_error
from truck.ui import encabezado, separador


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
