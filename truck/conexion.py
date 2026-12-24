import re
from contextlib import contextmanager
from urllib.parse import quote_plus

import oracledb
import streamlit as st
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from truck.config import COLECCION, COLECCION_MANT


def error_oracle(e):
    txt = str(e)
    if "ORA-20001" in txt:
        msg = txt.split("ORA-20001:", 1)[1].split("\n")[0].strip()
        return f"El trigger de Oracle rechazó el registro: {msg}"
    codigo = re.search(r"ORA-(200[1-2]\d):\s*([^\n]*)", txt)
    if codigo:  # mensajes propios del paquete PKG_TRUCK_RENTAL (ORA-20010 a ORA-20029)
        return codigo.group(2).strip()
    if "PLS-00201" in txt or "PLS-00905" in txt or "ORA-04063" in txt:
        return ("Falta el paquete PKG_TRUCK_RENTAL en Oracle (o no compiló). Ejecuta sql/04_paquete.sql "
                "en SQL Developer, conectado como alumno.")
    if "ORA-01017" in txt:
        return "Usuario o contraseña de Oracle incorrectos."
    if "ORA-00001" in txt:
        return "Ya existe un registro con esa clave en Oracle (por ejemplo, un RUT repetido)."
    if "ORA-02291" in txt:
        return "Un dato elegido (camión, cliente, comuna, tipo o estado civil) no existe en Oracle."
    if "ORA-12899" in txt or "ORA-01438" in txt:
        return "Un valor es demasiado largo o demasiado grande para su columna en Oracle. Revisa los datos."
    if "ORA-00942" in txt:
        return "Falta una tabla en Oracle (¿ejecutaste los scripts de la carpeta sql?). Detalle: " + txt
    if "DPY-6005" in txt or "ORA-12541" in txt or "DPY-6001" in txt:
        return ("No se pudo conectar con Oracle. Revisa que el servicio de Oracle XE "
                "esté encendido y que host, puerto y servicio sean correctos.")
    return txt


def error_mongo(e):
    txt = str(e)
    low = txt.lower()
    if "authentication failed" in low or "bad auth" in low:
        return "Usuario o contraseña de MongoDB incorrectos."
    if "ssl" in low or "timed out" in low or "timeout" in low or "no replica set members" in low:
        return ("MongoDB Atlas no respondió. Revisa tu internet y que tu IP esté "
                "autorizada en Network Access.")
    return txt


@st.cache_resource(show_spinner=False)
def cliente_mongo(uri):
    return MongoClient(uri, serverSelectionTimeoutMS=8000)


def limpiar_host_mongo(host):
    """Deja solo el servidor: quita espacios, el prefijo mongodb+srv:// y todo lo que va desde la primera /."""
    host = (host or "").strip()
    if "://" in host:
        host = host.split("://", 1)[1]
    if "@" in host:  # por si pegan la cadena completa usuario:clave@servidor
        host = host.rsplit("@", 1)[1]
    return host.split("/", 1)[0].split("?", 1)[0]


def mongo_uri(usuario, clave, host):
    host = limpiar_host_mongo(host)
    return (f"mongodb+srv://{quote_plus(usuario)}:{quote_plus(clave)}@{host}/"
            "?retryWrites=true&w=majority&appName=TruckRental")


def coleccion():
    cfg = st.session_state["cfg"]
    return cliente_mongo(cfg["m_uri"])[cfg["m_db"]][COLECCION]


def coleccion_mantenimiento():
    cfg = st.session_state["cfg"]
    return cliente_mongo(cfg["m_uri"])[cfg["m_db"]][COLECCION_MANT]


def abrir_oracle(cfg):
    return oracledb.connect(user=cfg["o_user"], password=cfg["o_pass"],
                            dsn=f'{cfg["o_host"]}:{cfg["o_port"]}/{cfg["o_serv"]}')


@contextmanager
def oracle():
    conn = abrir_oracle(st.session_state["cfg"])
    try:
        yield conn
    finally:
        conn.close()


def fetch(conn, sql, binds=None):
    """Ejecuta un SELECT y devuelve una lista de dicts con claves en minuscula."""
    cur = conn.cursor()
    cur.execute(sql, binds or {})
    cols = [d[0].lower() for d in cur.description]
    filas = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close()
    return filas


def probar_conexiones(o_host, o_port, o_serv, o_user, o_pass, m_uri):
    errores = []
    try:
        conn = abrir_oracle({"o_host": o_host, "o_port": o_port, "o_serv": o_serv, "o_user": o_user, "o_pass": o_pass})
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM dual")
        cur.fetchone()
        cur.execute("SELECT status FROM user_objects WHERE object_name = 'PKG_TRUCK_RENTAL' "
                    "AND object_type = 'PACKAGE BODY'")
        paquete = cur.fetchone()
        conn.close()
        if not paquete or paquete[0] != "VALID":
            errores.append("Oracle: falta el paquete PKG_TRUCK_RENTAL (o tiene errores de compilación). "
                           "Ejecuta sql/04_paquete.sql en SQL Developer, conectado como alumno, y vuelve a conectar.")
    except oracledb.Error as e:
        errores.append("Oracle: " + error_oracle(e))
    try:
        cliente_mongo(m_uri).admin.command("ping")
    except PyMongoError as e:
        errores.append("MongoDB: " + error_mongo(e))
    return errores


def guardar_en_mongo(accion):
    """Ejecuta la escritura en Mongo; si falla, avisa sin perder lo ya guardado en Oracle."""
    try:
        accion()
        return True
    except PyMongoError as e:
        st.warning("Se guardó en Oracle, pero MongoDB no respondió "
                   f"({error_mongo(e)}). Si no se actualiza solo en un minuto, usa **Sincronización → "
                   "Sincronizar todo**.")
        return False
