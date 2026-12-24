import sys
from contextlib import closing
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import mongomock

from truck import demo
from truck.conexion import fetch
from truck.config import COLECCION, COLECCION_MANT


@pytest.fixture(autouse=True)
def bases(monkeypatch):
    """Cada prueba parte con los 98 arriendos y las 5 multas del taller."""
    monkeypatch.setattr(demo, "base", demo.Base())
    monkeypatch.setattr(demo, "mongo", mongomock.MongoClient())
    demo.preparar()


@pytest.fixture
def conn():
    with closing(demo.base.abrir()) as c:
        yield c


@pytest.fixture
def col():
    return demo.mongo["truck_rental_db"][COLECCION]


@pytest.fixture
def mant():
    return demo.mongo["truck_rental_db"][COLECCION_MANT]


@pytest.fixture
def sql():
    """Ejecuta en Oracle por fuera de la app, como desde SQL Developer."""
    def correr(texto, **binds):
        with closing(demo.base.abrir()) as c:
            if texto.lstrip().upper().startswith("SELECT"):
                return fetch(c, texto, binds)
            c.cursor().execute(texto, binds)
            c.commit()
    return correr


@pytest.fixture
def abrir():
    def ir(pagina):
        at = AppTest.from_file(str(RAIZ / "demo.py"), default_timeout=30).run()
        at.sidebar.radio[0].set_value(pagina).run()
        assert not at.exception
        return at
    return ir


def boton(at, texto):
    return next(b for b in at.button if b.label == texto)


def campo(lista, texto):
    return next(c for c in lista if c.label.startswith(texto))
