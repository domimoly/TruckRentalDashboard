import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

COLECCION = "arriendos_historicos"
COLECCION_MANT = "mantenimiento_camiones"  # coleccion referenciada (Evaluacion 3)
MULTA_POR_DIA = 10000
GARANTIA_POR_DEFECTO = 100000  # regla de la Evaluacion 2: NVL(garantia, 100000)
TIPOS_MULTA = ["RETRASO", "DAÑO", "GRUA"]

POR_DEFECTO = {
    "o_host": "localhost", "o_port": "1521", "o_serv": "XEPDB1", "o_user": "alumno",
    "m_host": "cluster0.xxxxx.mongodb.net", "m_user": "", "m_db": "truck_rental_db",
}


def cargar_por_defecto():
    valores = dict(POR_DEFECTO)
    try:
        valores.update(json.loads((RAIZ / "config_local.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return valores
