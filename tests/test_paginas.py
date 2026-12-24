import datetime as dt
from contextlib import closing

import pytest
from conftest import boton, campo

from truck import demo
from truck.carga import cargar_cambios
from truck.paginas import multas

PAGINAS = ["Dashboard", "Clientes", "Nuevo cliente", "Nuevo camión", "Nuevo arriendo", "Multas", "Arriendos",
           "Mantenimiento", "Calidad de datos", "Sincronización"]


def textos(lista):
    return " ".join(x.value for x in lista)


@pytest.mark.parametrize("pagina", PAGINAS)
def test_todas_las_paginas_abren(abrir, pagina):
    at = abrir(pagina)
    assert not at.error
    assert f"<b>{pagina}</b>" in textos(at.markdown)


def test_dashboard(abrir):
    assert [m.value for m in abrir("Dashboard").metric] == ["98", "$12.440.000", "$110.000", "3"]


def test_calidad(abrir):
    assert [m.value for m in abrir("Calidad de datos").metric] == ["98", "31", "29", "56"]


def test_buscar_cliente_sin_tildes_y_por_rut(abrir):
    at = abrir("Clientes")
    at.text_input[0].set_value("acuna").run()
    assert "Acuña" in textos(at.markdown)
    at.text_input[0].set_value("10.639.521").run()
    assert "Miguel Angel Uval" in textos(at.markdown)


def test_ficha_con_muchos_arriendos_y_multas(abrir, sql):
    sql("UPDATE arriendo_camion SET numrun_cli = 10639521 WHERE id_arriendo <= 20")
    for i in range(1, 13):
        sql("INSERT INTO multa (id_arriendo, tipo, monto) VALUES (:i, 'GRUA', 1000)", i=i)
    at = abrir("Clientes")
    at.text_input[0].set_value("10639521").run()
    assert not at.exception


def llenar_cliente(at, rut):
    campo(at.text_input, "RUT").set_value(rut)
    campo(at.text_input, "Primer nombre").set_value("Ana")
    campo(at.text_input, "Apellido paterno").set_value("Prueba")
    campo(at.text_input, "Apellido materno").set_value("Prueba")
    campo(at.text_input, "Dirección").set_value("Calle 1")
    campo(at.number_input, "Renta").set_value(300000)
    campo(at.selectbox, "Tipo de cliente").select_index(0)
    campo(at.selectbox, "Estado civil").select_index(0)
    boton(at, "Registrar cliente").click().run()


def test_nuevo_cliente(abrir, sql):
    at = abrir("Nuevo cliente")
    llenar_cliente(at, "12.345.678-9")
    assert "debería ser 5" in textos(at.error)
    llenar_cliente(at, "12.345.678-5")
    assert "guardado en Oracle" in textos(at.success)
    assert sql("SELECT pnombre_cli FROM cliente WHERE numrun_cli = 12345678")[0]["pnombre_cli"] == "ANA"
    llenar_cliente(at, "12.345.678-5")
    assert "Ya existe un cliente" in textos(at.error)


def test_nuevo_camion(abrir, sql):
    at = abrir("Nuevo camión")
    for patente, aviso in [("AB12", "6 letras o números"), ("AA1001", "Ya existe el camión"), ("ZZ1001", None)]:
        campo(at.text_input, "Patente").set_value(patente)
        campo(at.text_input, "Color").set_value("Rojo")
        campo(at.text_input, "Motor").set_value("2,6")
        campo(at.number_input, "Valor").set_value(30000)
        campo(at.selectbox, "Marca").select_index(0)
        campo(at.selectbox, "Tipo").select_index(0)
        boton(at, "Registrar camión").click().run()
        assert aviso in textos(at.error) if aviso else "guardado en Oracle" in textos(at.success)
    assert len(sql("SELECT 1 AS n FROM camion WHERE nro_patente = 'ZZ1001'")) == 1


def test_nuevo_arriendo_se_refleja_y_no_deja_cruzar(abrir, col):
    at = abrir("Nuevo arriendo")
    campo(at.date_input, "Fecha de inicio").set_value(dt.date(2027, 5, 3)).run()
    boton(at, "Registrar arriendo").click().run()
    assert "Reflejado en MongoDB" in textos(at.success)
    assert col.count_documents({}) == 99
    boton(at, "Registrar arriendo").click().run()
    assert "ya está arrendado en esas fechas" in textos(at.error)
    assert col.count_documents({}) == 99


def test_el_trigger_rechaza_una_devolucion_anterior(abrir, col):
    at = abrir("Nuevo arriendo")
    campo(at.date_input, "Fecha de inicio").set_value(dt.date(2027, 5, 3)).run()
    campo(at.date_input, "Fecha de devolución").set_value(dt.date(2027, 5, 1)).run()
    boton(at, "Registrar arriendo").click().run()
    assert "El trigger de Oracle rechazó" in textos(at.error)
    assert col.count_documents({}) == 98


def test_multa_nueva_no_se_repite(abrir, col, sql):
    at = abrir("Multas")
    boton(at, "Registrar multa").click().run()
    assert "Reflejada en MongoDB" in textos(at.success)
    at.run()
    ids = [m["id_multa"] for m in col.find_one({"id_oracle": 1})["multas"]]
    assert ids == [1, 2, 6]
    assert len(sql("SELECT id_multa FROM multa")) == 6


def test_la_carga_automatica_no_duplica_la_multa(abrir, col, monkeypatch):
    """La carga puede pasar la multa justo antes de que la app haga su $push."""
    at = abrir("Multas")

    def coleccion_ya_cargada():
        with closing(demo.base.abrir()) as conn:
            cargar_cambios(conn, col)
        return col
    monkeypatch.setattr(multas, "coleccion", coleccion_ya_cargada)
    boton(at, "Registrar multa").click().run()
    assert [m["id_multa"] for m in col.find_one({"id_oracle": 1})["multas"]] == [1, 2, 6]


def test_cobranza_igual_en_las_dos_bases(abrir):
    at = abrir("Multas")
    boton(at, "Calcular cobranza en Oracle").click().run()
    assert [m.value for m in at.metric] == ["$110.000", "$110.000"]


def test_devolucion_tarde_ofrece_la_multa(abrir, col, sql):
    sql("INSERT INTO arriendo_camion (nro_patente, numrun_cli, fecha_ini_arriendo, dias_solicitados) "
        "VALUES ('AA1001', 10639521, '2026-12-01 00:00:00', 3)")
    at = abrir("Arriendos")
    campo(at.date_input, "Fecha de devolución").set_value(dt.date(2026, 12, 6))
    boton(at, "Registrar devolución").click().run()
    assert "2 día(s) de retraso" in textos(at.warning)
    boton(at, "Registrar multa por retraso").click().run()
    d = col.find_one({"id_oracle": 99})
    assert d["fechas"]["devolucion"] == dt.datetime(2026, 12, 6)
    assert [(m["monto"], m["detalles"]) for m in d["multas"]] == [(20000, {"dias_retraso": 2})]


def test_eliminar_arriendo(abrir, col, sql):
    at = abrir("Arriendos")
    campo(at.checkbox, "Confirmo").check().run()
    boton(at, "Eliminar arriendo").click().run()
    assert "Eliminado en MongoDB" in textos(at.success)
    assert col.count_documents({"id_oracle": 1}) == 0
    assert not sql("SELECT id_multa FROM multa WHERE id_arriendo = 1")


def test_mantenimiento(abrir, mant):
    at = abrir("Mantenimiento")
    campo(at.selectbox, "Camión").set_value("AA1001")
    campo(at.text_input, "Taller").set_value("Taller Central")
    boton(at, "Guardar mantenimiento").click().run()
    assert mant.count_documents({"patente": "AA1001"}) == 1
    assert at.metric[0].value == "1"
    assert int(at.metric[1].value) + int(at.metric[2].value) == 98


def test_un_cambio_directo_se_ve_al_volver_a_dibujar(abrir, sql):
    at = abrir("Dashboard")
    sql("UPDATE multa SET estado = 'PAGADA' WHERE id_multa = 1")
    at.run()
    assert at.metric[2].value == "$80.000"


def test_historial_de_cargas(abrir, sql):
    sql("DELETE FROM arriendo_camion WHERE id_arriendo = 98")
    at = abrir("Sincronización")
    assert "Solo cambios" in textos(at.markdown)
    assert [m.value for m in at.metric] == ["97", "97", "5", "5"]
    boton(at, "Sincronizar todo").click().run()
    assert "97 arriendos desde Oracle" in textos(at.success)
