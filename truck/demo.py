"""Oracle y MongoDB en memoria con los datos de sql/, para usar la app sin instalar las bases."""
import datetime as dt
import re
import sqlite3
import threading

import mongomock
import oracledb
from mongomock.collection import BulkOperationBuilder

from truck.carga import cargar_todo
from truck.config import COLECCION, RAIZ, TIPOS_MULTA

CFG = {"o_host": "memoria", "o_port": "", "o_serv": "en memoria", "o_user": "demo", "o_pass": "",
       "m_uri": "memoria", "m_db": "truck_rental_db", "m_user": "demo"}

AHORA = "strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime')"

TABLAS = """
CREATE TABLE dual (dummy TEXT);
INSERT INTO dual VALUES ('X');
CREATE TABLE user_objects (object_name TEXT, object_type TEXT, status TEXT);
INSERT INTO user_objects VALUES ('PKG_TRUCK_RENTAL', 'PACKAGE BODY', 'VALID');
CREATE TABLE user_tables (table_name TEXT);
INSERT INTO user_tables VALUES ('CARGA_MONGO');

CREATE TABLE comuna (id_comuna INTEGER PRIMARY KEY, nombre_comuna TEXT);
CREATE TABLE marca (id_marca INTEGER PRIMARY KEY, nombre_marca TEXT);
CREATE TABLE estado_civil (id_estado_civil INTEGER PRIMARY KEY, nombre_estado_civil TEXT);
CREATE TABLE tipo_cliente (id_tipo_cli TEXT PRIMARY KEY, nombre_tipo_cli TEXT);
CREATE TABLE tipo_camion (id_tipo_camion TEXT PRIMARY KEY, nombre_tipo_camion TEXT);
CREATE TABLE empleado (numrun_emp INTEGER PRIMARY KEY, dvrun_emp TEXT, appaterno_emp TEXT, apmaterno_emp TEXT,
  pnombre_emp TEXT, snombre_emp TEXT, direccion_emp TEXT, sexo TEXT, celular_emp INTEGER, fono_fijo_emp INTEGER,
  fecha_nac TEXT, fecha_contrato TEXT, sueldo_base INTEGER, id_comuna INTEGER, id_tipo_sal TEXT,
  id_estado_civil INTEGER);
CREATE TABLE cliente (numrun_cli INTEGER PRIMARY KEY, dvrun_cli TEXT, appaterno_cli TEXT, apmaterno_cli TEXT,
  pnombre_cli TEXT, snombre_cli TEXT, direccion TEXT, celular_cli INTEGER, fono_fijo_cli INTEGER, renta INTEGER,
  fecha_nac_cli TEXT, id_comuna INTEGER, id_tipo_cli TEXT, id_estado_civil INTEGER);
CREATE TABLE camion (nro_patente TEXT PRIMARY KEY, color TEXT, motor TEXT, anio INTEGER, valor_arriendo_dia INTEGER,
  valor_garantia_dia INTEGER, id_tipo_camion TEXT, numrun_emp INTEGER, id_marca INTEGER);
CREATE TABLE arriendo_camion (id_arriendo INTEGER PRIMARY KEY AUTOINCREMENT, nro_patente TEXT, numrun_cli INTEGER,
  fecha_ini_arriendo TEXT, dias_solicitados INTEGER, fecha_devolucion TEXT);
CREATE TABLE multa (id_multa INTEGER PRIMARY KEY AUTOINCREMENT, id_arriendo INTEGER, tipo TEXT,
  monto INTEGER CHECK (monto > 0), estado TEXT DEFAULT 'PENDIENTE', dias_retraso INTEGER, descripcion TEXT);
CREATE TABLE resumen_cobranza (numrun_cli INTEGER PRIMARY KEY, nombre_cliente TEXT, arriendos INTEGER,
  multas_pendientes INTEGER, monto_pendiente INTEGER, fecha_calculo TEXT);
CREATE TABLE auditoria_arriendo (id_auditoria INTEGER PRIMARY KEY AUTOINCREMENT, usuario TEXT, fecha TEXT,
  accion TEXT);
CREATE TABLE cambio_arriendo (id_cambio INTEGER PRIMARY KEY AUTOINCREMENT, id_arriendo INTEGER, tabla TEXT,
  accion TEXT, fecha TEXT DEFAULT (__AHORA__), fecha_carga TEXT);
CREATE TABLE carga_mongo (id_carga INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT, fecha TEXT DEFAULT (__AHORA__),
  segundos REAL, cambios INTEGER, guardados INTEGER, eliminados INTEGER, estado TEXT, detalle TEXT);
""".replace("__AHORA__", AHORA)

TRIGGERS = """
CREATE TRIGGER trg_fecha_ins BEFORE INSERT ON arriendo_camion
WHEN NEW.fecha_devolucion < NEW.fecha_ini_arriendo
BEGIN SELECT RAISE(ABORT, 'ORA-20001: La fecha de devolución no puede ser anterior al inicio del arriendo.'); END;
CREATE TRIGGER trg_fecha_upd BEFORE UPDATE ON arriendo_camion
WHEN NEW.fecha_devolucion < NEW.fecha_ini_arriendo
BEGIN SELECT RAISE(ABORT, 'ORA-20001: La fecha de devolución no puede ser anterior al inicio del arriendo.'); END;
""" + "".join(f"""
CREATE TRIGGER trg_auditoria_{a.lower()} AFTER {a} ON arriendo_camion
BEGIN INSERT INTO auditoria_arriendo (usuario, fecha, accion) VALUES ('DEMO', {AHORA}, '{a}'); END;
CREATE TRIGGER trg_cambio_arriendo_{a.lower()} AFTER {a} ON arriendo_camion
BEGIN INSERT INTO cambio_arriendo (id_arriendo, tabla, accion) VALUES ({v}.id_arriendo, 'ARRIENDO_CAMION', '{a}'); END;
CREATE TRIGGER trg_cambio_multa_{a.lower()} AFTER {a} ON multa
BEGIN INSERT INTO cambio_arriendo (id_arriendo, tabla, accion) VALUES ({v}.id_arriendo, 'MULTA', '{a}'); END;
""" for a, v in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD"))) + """
CREATE TRIGGER trg_cambio_cliente AFTER UPDATE OF pnombre_cli, snombre_cli, appaterno_cli, id_tipo_cli ON cliente
BEGIN INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  SELECT id_arriendo, 'CLIENTE', 'UPDATE' FROM arriendo_camion WHERE numrun_cli = NEW.numrun_cli; END;
CREATE TRIGGER trg_cambio_camion AFTER UPDATE OF valor_arriendo_dia, valor_garantia_dia, id_marca, id_tipo_camion
ON camion
BEGIN INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  SELECT id_arriendo, 'CAMION', 'UPDATE' FROM arriendo_camion WHERE nro_patente = NEW.nro_patente; END;
"""

MULTAS = [(1, "RETRASO", 30000, "PENDIENTE", 3, None), (1, "DAÑO", 50000, "PAGADA", None, "Rayón en puerta lateral"),
          (3, "RETRASO", 20000, "PENDIENTE", 2, None), (7, "GRUA", 60000, "PENDIENTE", None, "Traslado en grúa por pana"),
          (5, "DAÑO", 25000, "CONDONADA", None, "Espejo retrovisor quebrado")]


def valor(texto, secuencia):
    """Un valor de un INSERT del script de Oracle, listo para SQLite."""
    t = texto.strip()
    if t.upper() == "NULL":
        return None
    if t.upper().endswith(".NEXTVAL"):
        return secuencia
    t = re.sub(r"(?:TO_CHAR\()?EXTRACT\(YEAR FROM SYSDATE\)\s*(?:-\s*(\d+))?\)?",
               lambda m: str(dt.date.today().year - int(m[1] or 0)), t, flags=re.I)
    t = re.sub(r"\s*\|\|\s*", "", t).replace("'", "")
    f = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", t)
    return f"{f[3]}-{f[2]}-{f[1]} 00:00:00" if f else t


def cargar_script(db):
    sql = (RAIZ / "sql" / "02_tablas.sql").read_text(encoding="latin-1")
    inicio, paso = {"comuna": 80, "estado_civil": 10, "marca": 10}, {"estado_civil": 10, "marca": 10}
    vistos = {}
    for tabla, cuerpo in re.findall(r"^INSERT INTO (\w+)\s+VALUES\s*\((.*)\);\s*$", sql, re.I | re.M):
        tabla = tabla.lower()
        n = vistos[tabla] = vistos.get(tabla, -1) + 1
        partes = re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", cuerpo)
        fila = [valor(p, inicio.get(tabla, 1) + n * paso.get(tabla, 1)) for p in partes]
        db.execute(f"INSERT INTO {tabla} VALUES ({', '.join('?' * len(fila))})", fila)
    db.executemany("INSERT INTO multa (id_arriendo, tipo, monto, estado, dias_retraso, descripcion) "
                   "VALUES (?, ?, ?, ?, ?, ?)", MULTAS)


class Base:
    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.turno = threading.RLock()
        self.abiertas = 0
        self.db.executescript(TABLAS)
        cargar_script(self.db)
        self.db.executescript(TRIGGERS)
        self.db.commit()

    def abrir(self, cfg=None):
        self.turno.acquire()
        self.abiertas += 1
        return Conexion(self)


class Conexion:
    def __init__(self, base):
        self.base = base

    def cursor(self):
        return Cursor(self.base.db)

    def commit(self):
        self.base.db.commit()

    def rollback(self):
        self.base.db.rollback()

    def close(self):
        self.base.abiertas -= 1
        if not self.base.abiertas:
            self.base.db.rollback()
        self.base.turno.release()


class Salida:
    def __init__(self):
        self.valor = None

    def getvalue(self):
        return self.valor


def rechazar(codigo, mensaje):
    raise oracledb.DatabaseError(f"ORA-{codigo}: {mensaje}")


def digito(numero):
    suma, factor = 0, 2
    for c in reversed(str(numero)):
        suma, factor = suma + int(c) * factor, 2 if factor == 7 else factor + 1
    return {11: "0", 10: "K"}.get(11 - suma % 11, str(11 - suma % 11))


class Cursor:
    def __init__(self, db):
        self.cur = db.cursor()

    def close(self):
        self.cur.close()

    def var(self, tipo):
        return Salida()

    @property
    def rowcount(self):
        return self.cur.rowcount

    @property
    def description(self):
        return [(d[0].upper(),) for d in self.cur.description]

    def execute(self, sql, binds=None):
        if sql.lstrip().upper().startswith("LOCK TABLE"):
            return
        binds = {k: v.isoformat(" ") if isinstance(v, dt.datetime) else v for k, v in (binds or {}).items()}
        try:
            self.cur.execute(sql.replace("SYSTIMESTAMP", AHORA), binds)
        except sqlite3.IntegrityError as e:
            raise oracledb.DatabaseError(str(e)) from None

    def executemany(self, sql, filas):
        for f in filas:
            self.execute(sql, f)

    def fila(self, r):
        if r is None:
            return None
        return tuple(dt.datetime.fromisoformat(v) if v and re.match(r"FECHA|INICIO$|FIN$", d[0]) else v
                     for d, v in zip(self.description, r))

    def fetchone(self):
        return self.fila(self.cur.fetchone())

    def fetchall(self):
        return [self.fila(r) for r in self.cur.fetchall()]

    def fetchmany(self, n):
        return [self.fila(r) for r in self.cur.fetchmany(n)]

    def uno(self, sql, **binds):
        self.execute(sql, binds)
        r = self.cur.fetchone()
        return r[0] if r else None

    def callfunc(self, nombre, tipo, args):
        return getattr(self, nombre.split(".")[1])(*args)

    def callproc(self, nombre, args=()):
        getattr(self, nombre.split(".")[1])(*args)

    def fn_dv_rut(self, run):
        return digito(run)

    def fn_deuda_cliente(self, run):
        return self.uno("SELECT COALESCE(SUM(m.monto), 0) FROM multa m JOIN arriendo_camion a USING (id_arriendo) "
                        "WHERE a.numrun_cli = :r AND m.estado = 'PENDIENTE'", r=run)

    def fn_total_pendiente(self):
        return self.uno("SELECT COALESCE(SUM(monto), 0) FROM multa WHERE estado = 'PENDIENTE'")

    def sp_registrar_cliente(self, run, dv, *resto):
        if dv != digito(run):
            rechazar(20010, f"El dígito verificador no corresponde: para el RUT {run} debería ser {digito(run)}.")
        if self.uno("SELECT 1 FROM cliente WHERE numrun_cli = :r", r=run):
            rechazar(20011, f"Ya existe un cliente con el RUT {run}.")
        self.insertar("cliente", [run, dv, *resto])

    def sp_registrar_camion(self, patente, *resto):
        if not re.fullmatch(r"[A-Z0-9]{6}", patente or ""):
            rechazar(20017, "La patente debe tener 6 letras o números en mayúscula, por ejemplo AB1234.")
        if self.uno("SELECT 1 FROM camion WHERE nro_patente = :p", p=patente):
            rechazar(20018, f"Ya existe un camión con la patente {patente}.")
        self.insertar("camion", [patente, *resto])

    def insertar(self, tabla, valores):
        claves = [f"v{i}" for i in range(len(valores))]
        self.execute(f"INSERT INTO {tabla} VALUES ({', '.join(':' + c for c in claves)})", dict(zip(claves, valores)))

    def sp_registrar_arriendo(self, patente, run, inicio, dias, devolucion, salida):
        if not self.uno("SELECT 1 FROM camion WHERE nro_patente = :p", p=patente):
            rechazar(20012, f"El camión {patente} no existe.")
        if not self.uno("SELECT 1 FROM cliente WHERE numrun_cli = :r", r=run):
            rechazar(20012, f"El cliente {run} no existe.")
        self.insertar("arriendo_camion", [None, patente, run, inicio, dias, devolucion])
        salida.valor = self.uno("SELECT MAX(id_arriendo) FROM arriendo_camion")

    def sp_registrar_multa(self, id_arriendo, tipo, monto, dias, descripcion, salida):
        if tipo not in TIPOS_MULTA:
            rechazar(20013, f"Tipo de multa no válido: {tipo}. Usa RETRASO, DAÑO o GRUA.")
        if not self.uno("SELECT 1 FROM arriendo_camion WHERE id_arriendo = :i", i=id_arriendo):
            rechazar(20014, f"El arriendo {id_arriendo} no existe.")
        self.insertar("multa", [None, id_arriendo, tipo, monto, "PENDIENTE", dias, descripcion])
        salida.valor = self.uno("SELECT MAX(id_multa) FROM multa")

    def sp_registrar_devolucion(self, id_arriendo, fecha, salida):
        self.execute("SELECT fecha_ini_arriendo, dias_solicitados, fecha_devolucion FROM arriendo_camion "
                     "WHERE id_arriendo = :i", {"i": id_arriendo})
        r = self.fetchone()
        if r is None:
            rechazar(20014, f"El arriendo {id_arriendo} no existe.")
        if r[2]:
            rechazar(20015, f"El arriendo {id_arriendo} ya tiene fecha de devolución.")
        self.execute("UPDATE arriendo_camion SET fecha_devolucion = :f WHERE id_arriendo = :i",
                     {"f": fecha, "i": id_arriendo})
        salida.valor = max(0, (fecha - r[0]).days - r[1])

    def sp_generar_resumen_cobranza(self):
        self.execute("DELETE FROM resumen_cobranza")
        self.execute("INSERT INTO resumen_cobranza SELECT c.numrun_cli, c.pnombre_cli || ' ' || c.appaterno_cli, "
                     "COUNT(DISTINCT a.id_arriendo), COUNT(m.id_multa), COALESCE(SUM(m.monto), 0), SYSTIMESTAMP "
                     "FROM cliente c JOIN arriendo_camion a ON a.numrun_cli = c.numrun_cli "
                     "LEFT JOIN multa m ON m.id_arriendo = a.id_arriendo AND m.estado = 'PENDIENTE' "
                     "GROUP BY c.numrun_cli")


agregar_reemplazo = BulkOperationBuilder.add_replace


def add_replace(self, *args, sort=None, **kw):
    """pymongo 4.11 manda sort y mongomock 4.3 todavía no lo acepta."""
    return agregar_reemplazo(self, *args, **kw)


BulkOperationBuilder.add_replace = add_replace

base = Base()
mongo = mongomock.MongoClient()


def preparar():
    """Deja MongoDB con la primera sincronización hecha."""
    col = mongo[CFG["m_db"]][COLECCION]
    if not col.count_documents({}):
        conn = base.abrir()
        try:
            cargar_todo(conn, col)
        finally:
            conn.close()
