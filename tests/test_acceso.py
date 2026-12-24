import sys
from types import SimpleNamespace

import oracledb
import pytest
from conftest import RAIZ, campo
from streamlit.testing.v1 import AppTest

import cargar
from truck import conexion, demo


class Mongo:
    admin = SimpleNamespace(command=lambda orden: {"ok": 1})

    def __getitem__(self, base):
        return demo.mongo[base]


@pytest.fixture
def login(monkeypatch):
    def oracle(cfg):
        if cfg["o_pass"] != "buena":
            raise oracledb.DatabaseError("ORA-01017: invalid username/password")
        return demo.base.abrir()
    monkeypatch.setattr(conexion, "abrir_oracle", oracle)
    monkeypatch.setattr(conexion, "cliente_mongo", lambda uri: Mongo())
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=30).run()

    def entrar(clave):
        campo(at.text_input, "Usuario MongoDB").set_value("ana")
        campo(at.text_input, "Contraseña Oracle").set_value(clave)
        campo(at.text_input, "Contraseña MongoDB").set_value("otra")
        at.button[0].click().run()
        assert not at.exception
        return at
    return entrar


def test_login(login):
    assert "Escribe las dos contraseñas" in login("").error[0].value
    assert "Usuario o contraseña de Oracle incorrectos" in login("mala").error[0].value
    at = login("buena")
    assert not at.error
    assert at.metric[0].value == "98"


def test_login_sin_el_paquete(login, sql):
    sql("DELETE FROM user_objects")
    assert "sql/04_paquete.sql" in login("buena").error[0].value


@pytest.mark.parametrize("host", ["cluster0.abc.mongodb.net", " mongodb+srv://u:c@cluster0.abc.mongodb.net/?app=x "])
def test_servidor_de_mongo_pegado_de_cualquier_forma(host):
    assert conexion.mongo_uri("ana", "a@b", host).startswith("mongodb+srv://ana:a%40b@cluster0.abc.mongodb.net/")


def test_cargar_desde_la_terminal(monkeypatch, capsys, sql, col):
    monkeypatch.setattr(cargar, "abrir_oracle", demo.base.abrir)
    monkeypatch.setattr(cargar, "MongoClient", lambda uri, **kw: Mongo())
    monkeypatch.setenv("TRUCK_ORACLE_CLAVE", "x")
    monkeypatch.setenv("TRUCK_MONGO_CLAVE", "x")
    sql("DELETE FROM arriendo_camion WHERE id_arriendo = 98")
    for args, texto in [([], "0 guardados, 1 eliminados"), ([], "sin cambios"), (["--todo"], "97 arriendos copiados")]:
        monkeypatch.setattr(sys, "argv", ["cargar.py", *args])
        with pytest.raises(SystemExit) as fin:
            cargar.main()
        assert fin.value.code == 0
        assert texto in capsys.readouterr().out
    assert col.count_documents({}) == 97
