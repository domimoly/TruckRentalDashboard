import datetime as dt

from truck import calidad


def arriendo(n, inicio, dias, devolucion, patente="AB1234", multas=()):
    f = dt.datetime.fromisoformat
    return {"_id": f"ARR-2026-{n:04d}", "id_oracle": n, "camion": {"patente": patente},
            "fechas": {"inicio": f(inicio), "dias_solicitados": dias, "devolucion": devolucion and f(devolucion)},
            "finanzas": {"valor_arriendo_dia": 1000, "total_arriendo": 1000 * dias}, "multas": list(multas)}


def retraso(dias):
    return {"tipo": "RETRASO", "estado": "PENDIENTE", "monto": 10000, "detalles": {"dias_retraso": dias}}


def test_datos_del_taller(col):
    docs = list(col.find())
    assert len(calidad.tarde(docs)) == 31
    assert sum(calidad.atraso(d) for d in docs) == 223
    assert len(calidad.tarde_sin_multa(docs)) == 29
    assert not calidad.devueltos_antes_de_partir(docs)
    assert not calidad.total_distinto(docs)
    assert not calidad.multa_con_otros_dias(docs)


def test_atraso():
    assert calidad.atraso(arriendo(1, "2026-03-01", 3, "2026-03-04")) == 0
    assert calidad.atraso(arriendo(1, "2026-03-01", 3, "2026-03-06")) == 2
    assert calidad.atraso(arriendo(1, "2026-03-01", 3, "2026-03-02")) == 0
    assert calidad.atraso(arriendo(1, "2026-03-01", 3, None)) == 0


def test_multas_por_retraso():
    con, sin = arriendo(1, "2026-03-01", 1, "2026-03-04", multas=[retraso(2)]), arriendo(2, "2026-03-01", 1, "2026-03-04")
    mal = arriendo(3, "2026-03-01", 1, "2026-03-04", multas=[retraso(5)])
    assert calidad.tarde_sin_multa([con, sin, mal]) == [sin]
    assert calidad.multa_con_otros_dias([con, sin, mal]) == [mal]


def test_cruces():
    a = arriendo(1, "2026-03-01", 5, "2026-03-06")
    dentro = arriendo(2, "2026-03-04", 5, "2026-03-09")
    seguido = arriendo(3, "2026-03-09", 2, "2026-03-11")
    otro = arriendo(4, "2026-03-04", 5, "2026-03-09", patente="ZZ9999")
    assert calidad.cruces([seguido, otro, dentro, a]) == [(a, dentro, 2)]


def test_sin_devolver():
    vencido, vigente = arriendo(1, "2026-03-01", 2, None), arriendo(2, "2026-03-09", 5, None)
    assert calidad.sin_devolver([vencido, vigente], dt.datetime(2026, 3, 10)) == [vencido]


def test_distintos(col):
    docs = list(col.find())
    cambiado = [dict(d) for d in docs[1:]]
    cambiado[0] = {**cambiado[0], "anno_proceso": 1999}
    assert calidad.distintos(docs, docs) == []
    assert calidad.distintos(docs, cambiado) == sorted([docs[0]["_id"], docs[1]["_id"]])
