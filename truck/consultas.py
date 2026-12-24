from truck.conexion import fetch

SQL_ARRIENDOS = """
SELECT a.id_arriendo, a.nro_patente, a.numrun_cli, a.fecha_ini_arriendo,
       a.dias_solicitados, a.fecha_devolucion,
       c.valor_arriendo_dia, c.valor_garantia_dia,
       m.nombre_marca, t.nombre_tipo_camion,
       cl.pnombre_cli, cl.snombre_cli, cl.appaterno_cli,
       tc.nombre_tipo_cli
FROM arriendo_camion a
JOIN camion c        ON c.nro_patente = a.nro_patente
JOIN marca m         ON m.id_marca = c.id_marca
JOIN tipo_camion t   ON t.id_tipo_camion = c.id_tipo_camion
JOIN cliente cl      ON cl.numrun_cli = a.numrun_cli
JOIN tipo_cliente tc ON tc.id_tipo_cli = cl.id_tipo_cli
"""

SQL_MULTAS = """
SELECT id_multa, id_arriendo, tipo, monto, estado, dias_retraso, descripcion
FROM multa
"""

SQL_CAMIONES = """
SELECT c.nro_patente, c.valor_arriendo_dia, c.valor_garantia_dia,
       m.nombre_marca, t.nombre_tipo_camion
FROM camion c
JOIN marca m       ON m.id_marca = c.id_marca
JOIN tipo_camion t ON t.id_tipo_camion = c.id_tipo_camion
ORDER BY c.nro_patente
"""

SQL_CLIENTES = """
SELECT numrun_cli, dvrun_cli, pnombre_cli, snombre_cli, appaterno_cli
FROM cliente
ORDER BY appaterno_cli, pnombre_cli
"""

SQL_MARCAS = "SELECT id_marca, nombre_marca FROM marca ORDER BY nombre_marca"
SQL_TIPOS_CAMION = "SELECT id_tipo_camion, nombre_tipo_camion FROM tipo_camion ORDER BY nombre_tipo_camion"

SQL_EMPLEADOS = """
SELECT numrun_emp, dvrun_emp, pnombre_emp, appaterno_emp
FROM empleado
ORDER BY appaterno_emp, pnombre_emp
"""

SQL_COBRANZA = """
SELECT numrun_cli, nombre_cliente, arriendos, multas_pendientes, monto_pendiente, fecha_calculo
FROM resumen_cobranza
ORDER BY monto_pendiente DESC, numrun_cli
"""

SQL_ARRIENDOS_CAMION = """
SELECT id_arriendo, fecha_ini_arriendo, dias_solicitados, fecha_devolucion
FROM arriendo_camion
WHERE nro_patente = :p_patente
ORDER BY fecha_ini_arriendo
"""

SQL_TIPOS_CLIENTE = "SELECT id_tipo_cli, nombre_tipo_cli FROM tipo_cliente ORDER BY nombre_tipo_cli"
SQL_ESTADOS_CIVILES = "SELECT id_estado_civil, nombre_estado_civil FROM estado_civil ORDER BY nombre_estado_civil"
SQL_COMUNAS = "SELECT id_comuna, nombre_comuna FROM comuna ORDER BY nombre_comuna"


def fetch_arriendos(conn, id_arriendo=None, sin_devolver=False):
    sql = SQL_ARRIENDOS
    binds = {}
    if id_arriendo is not None:
        sql += " WHERE a.id_arriendo = :p_id"
        binds["p_id"] = int(id_arriendo)
    elif sin_devolver:
        sql += " WHERE a.fecha_devolucion IS NULL"
    return fetch(conn, sql + " ORDER BY a.id_arriendo", binds)


def fetch_multas(conn, id_arriendo=None):
    sql = SQL_MULTAS
    binds = {}
    if id_arriendo is not None:
        sql += " WHERE id_arriendo = :p_id"
        binds["p_id"] = int(id_arriendo)
    return fetch(conn, sql + " ORDER BY id_multa", binds)
