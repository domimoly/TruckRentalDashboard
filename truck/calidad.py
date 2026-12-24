"""Revisiones sobre los documentos de arriendos_historicos."""
import datetime as dt
from collections import defaultdict

DIA = dt.timedelta(days=1)


def plazo(d):
    return d["fechas"]["inicio"] + DIA * (d["fechas"]["dias_solicitados"] or 0)


def atraso(d):
    devolucion = d["fechas"]["devolucion"]
    return max(0, (devolucion - plazo(d)).days) if devolucion else 0


def multas_retraso(d):
    return [m for m in d["multas"] if m["tipo"] == "RETRASO"]


def tarde(docs):
    return [d for d in docs if atraso(d)]


def tarde_sin_multa(docs):
    return [d for d in tarde(docs) if not multas_retraso(d)]


def multa_con_otros_dias(docs):
    return [d for d in docs
            if any(m.get("detalles", {}).get("dias_retraso") != atraso(d) for m in multas_retraso(d))]


def sin_devolver(docs, hoy):
    return [d for d in docs if d["fechas"]["devolucion"] is None and plazo(d) < hoy]


def devueltos_antes_de_partir(docs):
    return [d for d in docs if d["fechas"]["devolucion"] and d["fechas"]["devolucion"] < d["fechas"]["inicio"]]


def total_distinto(docs):
    return [d for d in docs if d["finanzas"]["total_arriendo"]
            != d["finanzas"]["valor_arriendo_dia"] * d["fechas"]["dias_solicitados"]]


def cruces(docs):
    """Pares de arriendos del mismo camión con días en común: (primero, segundo, días)."""
    por_camion = defaultdict(list)
    for d in docs:
        por_camion[d["camion"]["patente"]].append((d["fechas"]["inicio"], d["fechas"]["devolucion"] or plazo(d), d))
    pares = []
    for lista in por_camion.values():
        lista.sort(key=lambda x: (x[0], x[2]["id_oracle"]))
        for i, (_, fin_a, a) in enumerate(lista):
            for ini_b, fin_b, b in lista[i + 1:]:
                if ini_b >= fin_a:
                    break
                pares.append((a, b, max(1, (min(fin_a, fin_b) - ini_b).days)))
    return pares


def distintos(oracle, mongo):
    """Arriendos que faltan, sobran o no son iguales entre las dos bases."""
    def limpio(d):
        return {k: v for k, v in d.items() if k != "sincronizado"}
    a = {d["_id"]: limpio(d) for d in oracle}
    b = {d["_id"]: limpio(d) for d in mongo}
    return sorted(i for i in a.keys() | b.keys() if a.get(i) != b.get(i))
