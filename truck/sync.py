import datetime as dt
from collections import defaultdict

from pymongo import ReplaceOne

from truck.config import GARANTIA_POR_DEFECTO
from truck.consultas import fetch_arriendos, fetch_multas
from truck.texto import nombre_cliente


def multa_doc(m):
    """Una multa de Oracle como subdocumento. Cada tipo guarda solo sus campos."""
    d = {
        "id_multa": int(m["id_multa"]),
        "tipo": m["tipo"],
        "monto": int(m["monto"]),
        "estado": m["estado"],
    }
    detalles = {}
    if m.get("dias_retraso") is not None:
        detalles["dias_retraso"] = int(m["dias_retraso"])
    if m.get("descripcion"):
        detalles["descripcion"] = m["descripcion"]
    if detalles:
        d["detalles"] = detalles
    return d


def build_doc(a, multas):
    """Arma el documento de arriendos_historicos a partir de las filas de Oracle."""
    ini = a["fecha_ini_arriendo"]
    dias = int(a["dias_solicitados"] or 0)
    valor_dia = int(a["valor_arriendo_dia"])
    garantia_real = a["valor_garantia_dia"] is not None
    id_arr = int(a["id_arriendo"])
    return {
        "_id": f"ARR-{ini.year}-{id_arr:04d}",
        "id_oracle": id_arr,
        "anno_proceso": int(ini.year),
        "camion": {
            "patente": a["nro_patente"],
            "marca": a["nombre_marca"],
            "tipo_camion": a["nombre_tipo_camion"],
        },
        "cliente": {
            "rut": str(int(a["numrun_cli"])),
            "nombre": nombre_cliente(a),
            "tipo_cliente": a["nombre_tipo_cli"],
        },
        "fechas": {
            "inicio": ini,
            "devolucion": a["fecha_devolucion"],
            "dias_solicitados": dias,
        },
        "finanzas": {
            "valor_arriendo_dia": valor_dia,
            "total_arriendo": valor_dia * dias,
            "garantia_aplicada": "REAL" if garantia_real else "POR DEFECTO",
            "monto_garantia": int(a["valor_garantia_dia"]) if garantia_real else GARANTIA_POR_DEFECTO,
        },
        "multas": [multa_doc(m) for m in multas],
        "origen": "oracle",
        "sincronizado": dt.datetime.now(dt.timezone.utc),
    }


def sincronizar_uno(conn, col, id_arriendo):
    """Deja el documento del arriendo igual a Oracle. Devuelve False si allá ya no existe."""
    filas = fetch_arriendos(conn, id_arriendo)
    if not filas:
        col.delete_many({"id_oracle": int(id_arriendo)})
        return False
    doc = build_doc(filas[0], fetch_multas(conn, id_arriendo))
    col.delete_many({"id_oracle": doc["id_oracle"], "_id": {"$ne": doc["_id"]}})  # el _id lleva el año de inicio
    col.replace_one({"_id": doc["_id"]}, doc, upsert=True)
    return True


def armar_docs(conn):
    por_arriendo = defaultdict(list)
    for m in fetch_multas(conn):
        por_arriendo[int(m["id_arriendo"])].append(m)
    return [build_doc(a, por_arriendo[int(a["id_arriendo"])]) for a in fetch_arriendos(conn)]


def sincronizar_todo(conn, col, borrar_pruebas=False):
    """Copia TODO Oracle a Mongo (equivale al JOIN de 5 tablas, hecho una sola vez)."""
    docs = armar_docs(conn)
    nuevos = actualizados = 0
    if docs:
        res = col.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs])
        nuevos, actualizados = res.upserted_count, res.modified_count
    ids = [d["_id"] for d in docs]
    huerfanos = col.delete_many({"origen": "oracle", "_id": {"$nin": ids}}).deleted_count
    pruebas = 0
    if borrar_pruebas:
        pruebas = col.delete_many({"origen": {"$ne": "oracle"}}).deleted_count
    return {"total": len(docs), "nuevos": nuevos, "actualizados": actualizados,
            "huerfanos": huerfanos, "pruebas": pruebas}
