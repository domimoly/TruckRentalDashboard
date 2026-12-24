import oracledb
import streamlit as st
from pymongo.errors import PyMongoError

from truck.conexion import error_mongo, error_oracle, mongo_uri, probar_conexiones
from truck.config import cargar_por_defecto
from truck.estilos import inyectar_estilos, logo
from truck.paginas.arriendos import pagina_arriendos
from truck.paginas.clientes import pagina_clientes
from truck.paginas.dashboard import pagina_dashboard
from truck.paginas.mantenimiento import pagina_mantenimiento
from truck.paginas.multas import pagina_multas
from truck.paginas.nuevo_arriendo import pagina_nuevo_arriendo
from truck.paginas.nuevo_camion import pagina_nuevo_camion
from truck.paginas.nuevo_cliente import pagina_nuevo_cliente
from truck.paginas.sincronizacion import pagina_sincronizacion
from truck.ui import esc, separador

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


main()
