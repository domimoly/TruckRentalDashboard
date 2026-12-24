import pytest
from pymongo.errors import ServerSelectionTimeoutError

from truck import carga
from truck.calidad import distintos
from truck.sync import armar_docs


def iguales(conn, col):
    return not distintos(armar_docs(conn), list(col.find()))


def test_la_copia_completa_deja_las_bases_iguales(conn, col):
    assert col.count_documents({}) == 98
    assert sum(len(d["multas"]) for d in col.find()) == 5
    assert iguales(conn, col)


def test_sin_cambios_no_carga_nada(conn, col, sql):
    assert carga.cargar_cambios(conn, col) is None
    assert len(sql("SELECT id_carga FROM carga_mongo")) == 1


@pytest.mark.parametrize("cambio, guardados, eliminados", [
    ("INSERT INTO arriendo_camion (nro_patente, numrun_cli, fecha_ini_arriendo, dias_solicitados) "
     "VALUES ('AA1001', 10639521, '2026-12-01 00:00:00', 3)", 1, 0),
    ("UPDATE arriendo_camion SET dias_solicitados = 9 WHERE id_arriendo = 2", 1, 0),
    ("DELETE FROM arriendo_camion WHERE id_arriendo = 98", 0, 1),
    ("INSERT INTO multa (id_arriendo, tipo, monto) VALUES (10, 'GRUA', 40000)", 1, 0),
    ("UPDATE multa SET estado = 'PAGADA' WHERE id_multa = 1", 1, 0),
    ("DELETE FROM multa WHERE id_multa = 2", 1, 0),
])
def test_un_cambio_directo_en_oracle_llega_a_mongo(conn, col, sql, cambio, guardados, eliminados):
    sql(cambio)
    assert not iguales(conn, col)
    r = carga.cargar_cambios(conn, col)
    assert (r["guardados"], r["eliminados"]) == (guardados, eliminados)
    assert iguales(conn, col)
    assert carga.cargar_cambios(conn, col) is None


def test_cambiar_un_cliente_actualiza_todos_sus_arriendos(conn, col, sql):
    n = col.count_documents({"cliente.rut": "10639521"})
    sql("UPDATE cliente SET appaterno_cli = 'SOTO' WHERE numrun_cli = 10639521")
    assert carga.cargar_cambios(conn, col)["guardados"] == n > 1
    assert col.count_documents({"cliente.nombre": "Miguel Angel Soto"}) == n


def test_cambiar_el_valor_de_un_camion_recalcula_los_totales(conn, col, sql):
    sql("UPDATE camion SET valor_arriendo_dia = 50000 WHERE nro_patente = 'AA1001'")
    carga.cargar_cambios(conn, col)
    d = col.find_one({"id_oracle": 2})
    assert d["finanzas"]["total_arriendo"] == 50000 * d["fechas"]["dias_solicitados"]


def test_cambiar_el_anno_no_deja_el_documento_repetido(conn, col, sql):
    sql("UPDATE arriendo_camion SET fecha_ini_arriendo = '2020-01-02 00:00:00' WHERE id_arriendo = 1")
    carga.cargar_cambios(conn, col)
    assert [d["_id"] for d in col.find({"id_oracle": 1})] == ["ARR-2020-0001"]


def test_si_mongo_falla_el_cambio_queda_pendiente(conn, col, sql, monkeypatch):
    sql("UPDATE multa SET estado = 'PAGADA' WHERE id_multa = 1")

    def caido(*_):
        raise ServerSelectionTimeoutError("timed out")
    with monkeypatch.context() as m:
        m.setattr(carga, "sincronizar_uno", caido)
        for _ in range(3):
            with pytest.raises(ServerSelectionTimeoutError):
                carga.cargar_cambios(conn, col)
    assert [c["estado"] for c in sql("SELECT estado FROM carga_mongo ORDER BY id_carga")] == ["OK", "ERROR"]
    assert carga.cargar_cambios(conn, col)["guardados"] == 1
    assert iguales(conn, col)


def test_otra_carga_en_curso_no_se_repite(conn, col, sql, monkeypatch):
    sql("UPDATE multa SET estado = 'PAGADA' WHERE id_multa = 1")
    monkeypatch.setattr(carga, "reservar", lambda conn: False)
    assert carga.cargar_cambios(conn, col) is None
    assert len(sql("SELECT id_cambio FROM cambio_arriendo WHERE fecha_carga IS NULL")) == 1


def test_la_copia_completa_cierra_los_pendientes(conn, col, sql):
    sql("DELETE FROM arriendo_camion WHERE id_arriendo = 98")
    r = carga.cargar_todo(conn, col)
    assert (r["total"], r["huerfanos"]) == (97, 1)
    assert carga.cargar_cambios(conn, col) is None


def test_sin_el_script_05_sigue_la_copia_manual(conn, col, sql):
    sql("DELETE FROM user_tables")
    sql("DELETE FROM arriendo_camion WHERE id_arriendo = 98")
    assert carga.cargar_cambios(conn, col) is None
    assert carga.cargar_todo(conn, col)["total"] == 97
