"""Pasa los cambios de Oracle a MongoDB sin abrir la app.

python cargar.py             carga lo pendiente y termina
python cargar.py --cada 30   queda cargando cada 30 segundos
python cargar.py --todo      copia completa

Usa los datos de config_local.json. Las contraseñas se piden, o se leen de
TRUCK_ORACLE_CLAVE y TRUCK_MONGO_CLAVE.
"""
import argparse
import datetime as dt
import os
import time
from contextlib import closing
from getpass import getpass

import oracledb
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from truck.carga import cargar_cambios, cargar_todo, registro_activo
from truck.conexion import abrir_oracle, error_mongo, error_oracle, mongo_uri
from truck.config import COLECCION, cargar_por_defecto


def clave(variable, texto):
    return os.environ.get(variable) or getpass(texto)


def carga(cfg, col, todo):
    with closing(abrir_oracle(cfg)) as conn:
        if todo:
            r = cargar_todo(conn, col)
            return f"{r['total']} arriendos copiados, {r['huerfanos']} eliminados"
        if not registro_activo(conn):
            raise SystemExit("Falta ejecutar sql/05_cambios.sql en Oracle.")
        r = cargar_cambios(conn, col)
    return f"{r['cambios']} cambios: {r['guardados']} guardados, {r['eliminados']} eliminados" if r else "sin cambios"


def main():
    p = argparse.ArgumentParser(description="Pasa los cambios de Oracle a MongoDB")
    p.add_argument("--cada", type=int, metavar="SEGUNDOS", help="repite la carga cada tantos segundos")
    p.add_argument("--todo", action="store_true", help="copia completa en vez de solo los cambios")
    args = p.parse_args()

    cfg = cargar_por_defecto()
    cfg["o_pass"] = clave("TRUCK_ORACLE_CLAVE", f"Contraseña de Oracle ({cfg['o_user']}): ")
    uri = mongo_uri(cfg["m_user"], clave("TRUCK_MONGO_CLAVE", f"Contraseña de MongoDB ({cfg['m_user']}): "),
                    cfg["m_host"])
    col = MongoClient(uri, serverSelectionTimeoutMS=8000)[cfg["m_db"]][COLECCION]

    while True:
        try:
            texto, bien = carga(cfg, col, args.todo), True
        except oracledb.Error as e:
            texto, bien = "Oracle: " + error_oracle(e), False
        except PyMongoError as e:
            texto, bien = "MongoDB: " + error_mongo(e), False
        print(f"{dt.datetime.now():%H:%M:%S}  {texto}", flush=True)
        if not args.cada:
            raise SystemExit(0 if bien else 1)
        args.todo = args.todo and not bien
        time.sleep(args.cada)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
