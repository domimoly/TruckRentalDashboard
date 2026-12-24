import datetime as dt
import re

import oracledb
import streamlit as st

from truck.conexion import error_oracle, fetch, oracle
from truck.config import GARANTIA_POR_DEFECTO
from truck.consultas import SQL_EMPLEADOS, SQL_MARCAS, SQL_TIPOS_CAMION
from truck.texto import PATRON_NOMBRE, clp, formato_rut, limpiar_texto, nombre_titulo
from truck.ui import encabezado, separador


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
