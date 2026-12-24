import runpy

import streamlit as st

from truck import conexion, demo
from truck.config import RAIZ

conexion.abrir_oracle = demo.base.abrir
conexion.cliente_mongo = lambda uri: demo.mongo
demo.preparar()
st.session_state.setdefault("cfg", dict(demo.CFG))
runpy.run_path(str(RAIZ / "app.py"))
