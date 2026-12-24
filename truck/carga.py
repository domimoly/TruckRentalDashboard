"""Pasa a MongoDB los cambios que los triggers de sql/05_cambios.sql dejan anotados en Oracle."""
import time

import oracledb
from pymongo.errors import PyMongoError

from truck.conexion import error_mongo, fetch
from truck.sync import sincronizar_todo, sincronizar_uno

SQL_PENDIENTES = """
SELECT id_cambio, id_arriendo
FROM cambio_arriendo
WHERE fecha_carga IS NULL
ORDER BY id_cambio
"""

SQL_CARGAS = """
SELECT id_carga, tipo, fecha, segundos, cambios, guardados, eliminados, estado, detalle
FROM carga_mongo
ORDER BY id_carga DESC
"""


def registro_activo(conn):
    return fetch(conn, "SELECT COUNT(*) AS n FROM user_tables WHERE table_name = 'CARGA_MONGO'")[0]["n"] > 0


def reservar(conn, esperar=False):
    """Bloquea CARGA_MONGO para que haya una sola carga a la vez. Devuelve False si está ocupada."""
    try:
        conn.cursor().execute("LOCK TABLE carga_mongo IN EXCLUSIVE MODE" + ("" if esperar else " NOWAIT"))
    except oracledb.DatabaseError as e:
        if "ORA-00054" in str(e):
            return False
        raise
    return True


def anotar(conn, tipo, inicio, cambios=0, guardados=0, eliminados=0, error=None):
    conn.cursor().execute(
        "INSERT INTO carga_mongo (tipo, segundos, cambios, guardados, eliminados, estado, detalle) "
        "VALUES (:p_tipo, :p_seg, :p_cambios, :p_guardados, :p_eliminados, :p_estado, :p_detalle)",
        {"p_tipo": tipo, "p_seg": round(time.perf_counter() - inicio, 2), "p_cambios": cambios,
         "p_guardados": guardados, "p_eliminados": eliminados, "p_estado": "ERROR" if error else "OK",
         "p_detalle": error[:300] if error else None})


def cerrar(conn, cambios):
    if cambios:
        conn.cursor().executemany("UPDATE cambio_arriendo SET fecha_carga = SYSTIMESTAMP WHERE id_cambio = :p_id",
                                  [{"p_id": c["id_cambio"]} for c in cambios])


def fallo(conn, tipo, inicio, cambios, e):
    """Suelta el bloqueo y anota el error, sin repetirlo si la carga anterior ya había fallado."""
    conn.rollback()
    ultima = fetch(conn, SQL_CARGAS)[:1]
    if not ultima or ultima[0]["estado"] == "OK":
        anotar(conn, tipo, inicio, len(cambios), error=error_mongo(e))
        conn.commit()


def cargar_cambios(conn, col):
    """Actualiza en MongoDB solo los arriendos que cambiaron. Devuelve el resumen, o None si no había nada."""
    if not registro_activo(conn) or not fetch(conn, SQL_PENDIENTES) or not reservar(conn):
        return None
    inicio = time.perf_counter()
    cambios = fetch(conn, SQL_PENDIENTES)
    if not cambios:
        conn.rollback()
        return None
    guardados = eliminados = 0
    try:
        for id_arriendo in dict.fromkeys(int(c["id_arriendo"]) for c in cambios):
            if sincronizar_uno(conn, col, id_arriendo):
                guardados += 1
            else:
                eliminados += 1
    except PyMongoError as e:
        fallo(conn, "CAMBIOS", inicio, cambios, e)
        raise
    cerrar(conn, cambios)
    anotar(conn, "CAMBIOS", inicio, len(cambios), guardados, eliminados)
    conn.commit()
    return {"cambios": len(cambios), "guardados": guardados, "eliminados": eliminados}


def cargar_todo(conn, col, borrar_pruebas=False):
    """Copia completa. Si existe el registro, cierra los cambios pendientes y la anota."""
    if not registro_activo(conn):
        return sincronizar_todo(conn, col, borrar_pruebas)
    reservar(conn, esperar=True)
    inicio = time.perf_counter()
    cambios = fetch(conn, SQL_PENDIENTES)
    try:
        r = sincronizar_todo(conn, col, borrar_pruebas)
    except PyMongoError as e:
        fallo(conn, "COMPLETA", inicio, cambios, e)
        raise
    cerrar(conn, cambios)
    anotar(conn, "COMPLETA", inicio, len(cambios), r["total"], r["huerfanos"])
    conn.commit()
    return r
