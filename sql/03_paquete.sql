-- ============================================================================
-- Truck Rental - Paquete PL/SQL que usa la aplicacion web (Python + Streamlit)
-- Ejecutar conectado como ALUMNO (XEPDB1), DESPUES de los scripts 01 y 02.
-- En SQL Developer: abrir el archivo y presionar "Ejecutar script" (F5).
-- Antes de correrlo comprueba:  SELECT USER FROM dual;   (debe responder ALUMNO)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Tablas de apoyo (si ya existen no pasa nada)
-- ----------------------------------------------------------------------------
-- Resultado del procedimiento de cobranza (se recalcula cada vez que se ejecuta)
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE resumen_cobranza (
    numrun_cli        NUMBER(10) NOT NULL CONSTRAINT pk_resumen_cobranza PRIMARY KEY,
    nombre_cliente    VARCHAR2(100),
    arriendos         NUMBER(5),
    multas_pendientes NUMBER(5),
    monto_pendiente   NUMBER(10),
    fecha_calculo     DATE
  )';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE != -955 THEN   -- -955 = la tabla ya existe
      RAISE;
    END IF;
END;
/

-- Tabla de auditoria de la Evaluacion 2 (misma definicion; se omite si ya existe)
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE auditoria_arriendo (
    id_auditoria NUMBER GENERATED ALWAYS AS IDENTITY,
    usuario      VARCHAR2(50),
    fecha        TIMESTAMP,
    accion       VARCHAR2(20),
    CONSTRAINT pk_auditoria PRIMARY KEY (id_auditoria)
  )';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE != -955 THEN
      RAISE;
    END IF;
END;
/

-- Trigger a nivel de sentencia de la Evaluacion 2 (misma definicion)
CREATE OR REPLACE TRIGGER trg_auditoria_arriendos
AFTER INSERT OR UPDATE OR DELETE ON arriendo_camion
DECLARE
  v_accion VARCHAR2(20);
BEGIN
  IF INSERTING THEN v_accion := 'INSERT';
  ELSIF UPDATING THEN v_accion := 'UPDATE';
  ELSIF DELETING THEN v_accion := 'DELETE';
  END IF;

  INSERT INTO auditoria_arriendo (usuario, fecha, accion)
  VALUES (USER, SYSTIMESTAMP, v_accion);
END trg_auditoria_arriendos;
/

-- ----------------------------------------------------------------------------
-- 2. Especificacion del paquete (parte publica: lo que otras aplicaciones pueden usar)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PACKAGE pkg_truck_rental AS

  -- Tipo compuesto VARRAY: tipos de multa permitidos
  TYPE t_tipos_multa IS VARRAY(3) OF VARCHAR2(10);

  -- Tipo compuesto RECORD: una fila del resumen de cobranza de un cliente
  TYPE r_cobranza IS RECORD (
    numrun_cli        NUMBER(10),
    nombre_cliente    VARCHAR2(100),
    arriendos         NUMBER(5),
    multas_pendientes NUMBER(5),
    monto_pendiente   NUMBER(10)
  );

  -- Excepciones definidas por el usuario (cada una queda asociada a un codigo ORA-200xx)
  e_rut_invalido        EXCEPTION;
  e_tipo_multa_invalido EXCEPTION;
  e_arriendo_devuelto   EXCEPTION;
  e_patente_invalida    EXCEPTION;
  PRAGMA EXCEPTION_INIT(e_rut_invalido, -20010);
  PRAGMA EXCEPTION_INIT(e_tipo_multa_invalido, -20013);
  PRAGMA EXCEPTION_INIT(e_arriendo_devuelto, -20015);
  PRAGMA EXCEPTION_INIT(e_patente_invalida, -20017);

  -- Funciones (se pueden usar tambien dentro de un SELECT)
  FUNCTION fn_dv_rut(p_numrun IN NUMBER) RETURN VARCHAR2;           -- con parametro
  FUNCTION fn_deuda_cliente(p_numrun IN NUMBER) RETURN NUMBER;      -- con parametro
  FUNCTION fn_total_pendiente RETURN NUMBER;                        -- sin parametros

  -- Procedimientos (no hacen COMMIT: lo decide quien los llama)
  PROCEDURE sp_registrar_cliente(
    p_run IN NUMBER, p_dv IN VARCHAR2, p_appaterno IN VARCHAR2, p_apmaterno IN VARCHAR2,
    p_pnombre IN VARCHAR2, p_snombre IN VARCHAR2, p_direccion IN VARCHAR2,
    p_celular IN NUMBER, p_fono_fijo IN NUMBER, p_renta IN NUMBER, p_fecha_nac IN DATE,
    p_id_comuna IN NUMBER, p_id_tipo_cli IN VARCHAR2, p_id_estado_civil IN NUMBER);

  PROCEDURE sp_registrar_camion(
    p_patente IN VARCHAR2, p_color IN VARCHAR2, p_motor IN VARCHAR2, p_anio IN NUMBER,
    p_valor_dia IN NUMBER, p_valor_garantia IN NUMBER, p_id_tipo IN VARCHAR2,
    p_numrun_emp IN NUMBER, p_id_marca IN NUMBER);

  PROCEDURE sp_registrar_arriendo(
    p_patente IN VARCHAR2, p_numrun IN NUMBER, p_inicio IN DATE, p_dias IN NUMBER,
    p_devolucion IN DATE, p_id_arriendo OUT NUMBER);

  PROCEDURE sp_registrar_multa(
    p_id_arriendo IN NUMBER, p_tipo IN VARCHAR2, p_monto IN NUMBER,
    p_dias_retraso IN NUMBER, p_descripcion IN VARCHAR2, p_id_multa OUT NUMBER);

  PROCEDURE sp_registrar_devolucion(
    p_id_arriendo IN NUMBER, p_fecha IN DATE, p_dias_retraso OUT NUMBER);

  PROCEDURE sp_generar_resumen_cobranza;                            -- sin parametros

END pkg_truck_rental;
/

-- ----------------------------------------------------------------------------
-- 3. Cuerpo del paquete (implementacion; lo privado no es visible desde fuera)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PACKAGE BODY pkg_truck_rental AS

  -- ===== Elementos PRIVADOS =====
  g_tipos_validos t_tipos_multa := t_tipos_multa('RETRASO', UNISTR('DA\00D1O'), 'GRUA');

  FUNCTION fn_tipo_multa_valido(p_tipo IN VARCHAR2) RETURN BOOLEAN IS
  BEGIN
    FOR i IN 1 .. g_tipos_validos.COUNT LOOP
      IF g_tipos_validos(i) = p_tipo THEN
        RETURN TRUE;
      END IF;
    END LOOP;
    RETURN FALSE;
  END fn_tipo_multa_valido;

  PROCEDURE pr_validar_rut(p_numrun IN NUMBER, p_dv IN VARCHAR2) IS
  BEGIN
    IF p_dv IS NULL OR fn_dv_rut(p_numrun) IS NULL OR UPPER(p_dv) <> fn_dv_rut(p_numrun) THEN
      RAISE e_rut_invalido;
    END IF;
  END pr_validar_rut;

  -- ===== Funciones PUBLICAS =====
  -- Digito verificador chileno (modulo 11)
  FUNCTION fn_dv_rut(p_numrun IN NUMBER) RETURN VARCHAR2 IS
    v_num    NUMBER := p_numrun;
    v_factor NUMBER := 2;
    v_suma   NUMBER := 0;
    v_resto  NUMBER;
  BEGIN
    IF p_numrun IS NULL OR p_numrun <= 0 THEN
      RETURN NULL;
    END IF;
    WHILE v_num > 0 LOOP
      v_suma   := v_suma + MOD(v_num, 10) * v_factor;
      v_num    := TRUNC(v_num / 10);
      v_factor := CASE WHEN v_factor = 7 THEN 2 ELSE v_factor + 1 END;
    END LOOP;
    v_resto := 11 - MOD(v_suma, 11);
    RETURN CASE v_resto WHEN 11 THEN '0' WHEN 10 THEN 'K' ELSE TO_CHAR(v_resto) END;
  END fn_dv_rut;

  -- Total de multas PENDIENTES de un cliente
  FUNCTION fn_deuda_cliente(p_numrun IN NUMBER) RETURN NUMBER IS
    v_deuda NUMBER;
  BEGIN
    SELECT NVL(SUM(m.monto), 0)
      INTO v_deuda
      FROM multa m
      JOIN arriendo_camion a ON a.id_arriendo = m.id_arriendo
     WHERE a.numrun_cli = p_numrun
       AND m.estado = 'PENDIENTE';
    RETURN v_deuda;
  END fn_deuda_cliente;

  -- Total de multas PENDIENTES de toda la empresa
  FUNCTION fn_total_pendiente RETURN NUMBER IS
    v_total NUMBER;
  BEGIN
    SELECT NVL(SUM(monto), 0) INTO v_total FROM multa WHERE estado = 'PENDIENTE';
    RETURN v_total;
  END fn_total_pendiente;

  -- ===== Procedimientos PUBLICOS =====
  PROCEDURE sp_registrar_cliente(
    p_run IN NUMBER, p_dv IN VARCHAR2, p_appaterno IN VARCHAR2, p_apmaterno IN VARCHAR2,
    p_pnombre IN VARCHAR2, p_snombre IN VARCHAR2, p_direccion IN VARCHAR2,
    p_celular IN NUMBER, p_fono_fijo IN NUMBER, p_renta IN NUMBER, p_fecha_nac IN DATE,
    p_id_comuna IN NUMBER, p_id_tipo_cli IN VARCHAR2, p_id_estado_civil IN NUMBER) IS
  BEGIN
    pr_validar_rut(p_run, p_dv);
    INSERT INTO cliente (numrun_cli, dvrun_cli, appaterno_cli, apmaterno_cli, pnombre_cli, snombre_cli,
                         direccion, celular_cli, fono_fijo_cli, renta, fecha_nac_cli, id_comuna,
                         id_tipo_cli, id_estado_civil)
    VALUES (p_run, UPPER(p_dv), p_appaterno, p_apmaterno, p_pnombre, p_snombre,
            p_direccion, p_celular, p_fono_fijo, p_renta, p_fecha_nac, p_id_comuna,
            p_id_tipo_cli, p_id_estado_civil);
  EXCEPTION
    WHEN e_rut_invalido THEN                     -- definida por el usuario
      RAISE_APPLICATION_ERROR(-20010, UNISTR('El d\00EDgito verificador no corresponde: para el RUT ')
        || p_run || UNISTR(' deber\00EDa ser ') || fn_dv_rut(p_run) || '.');
    WHEN DUP_VAL_ON_INDEX THEN                   -- predefinida por Oracle
      RAISE_APPLICATION_ERROR(-20011, 'Ya existe un cliente con el RUT ' || p_run || '.');
  END sp_registrar_cliente;

  PROCEDURE sp_registrar_camion(
    p_patente IN VARCHAR2, p_color IN VARCHAR2, p_motor IN VARCHAR2, p_anio IN NUMBER,
    p_valor_dia IN NUMBER, p_valor_garantia IN NUMBER, p_id_tipo IN VARCHAR2,
    p_numrun_emp IN NUMBER, p_id_marca IN NUMBER) IS
  BEGIN
    IF p_patente IS NULL OR NOT REGEXP_LIKE(p_patente, '^[A-Z0-9]{6}$') THEN
      RAISE e_patente_invalida;                  -- definida por el usuario
    END IF;
    -- valor_garantia_dia puede ir NULL: la Evaluacion 2 aplica entonces la garantia por defecto
    INSERT INTO camion (nro_patente, color, motor, anio, valor_arriendo_dia, valor_garantia_dia,
                        id_tipo_camion, numrun_emp, id_marca)
    VALUES (p_patente, p_color, p_motor, p_anio, p_valor_dia, p_valor_garantia,
            p_id_tipo, p_numrun_emp, p_id_marca);
  EXCEPTION
    WHEN e_patente_invalida THEN
      RAISE_APPLICATION_ERROR(-20017, UNISTR('La patente debe tener 6 letras o n\00FAmeros en may\00FAscula, por ejemplo AB1234.'));
    WHEN DUP_VAL_ON_INDEX THEN                   -- predefinida por Oracle
      RAISE_APPLICATION_ERROR(-20018, UNISTR('Ya existe un cami\00F3n con la patente ') || p_patente || '.');
  END sp_registrar_camion;

  PROCEDURE sp_registrar_arriendo(
    p_patente IN VARCHAR2, p_numrun IN NUMBER, p_inicio IN DATE, p_dias IN NUMBER,
    p_devolucion IN DATE, p_id_arriendo OUT NUMBER) IS
    v_existe NUMBER;
    v_paso   VARCHAR2(10);
  BEGIN
    v_paso := 'camion';
    SELECT 1 INTO v_existe FROM camion WHERE nro_patente = p_patente;
    v_paso := 'cliente';
    SELECT 1 INTO v_existe FROM cliente WHERE numrun_cli = p_numrun;

    p_id_arriendo := seq_arriendo.NEXTVAL;
    -- El trigger trg_valida_fecha_devolucion revisa las fechas y puede rechazar el INSERT (ORA-20001)
    INSERT INTO arriendo_camion (id_arriendo, nro_patente, numrun_cli, fecha_ini_arriendo,
                                 dias_solicitados, fecha_devolucion)
    VALUES (p_id_arriendo, p_patente, p_numrun, p_inicio, p_dias, p_devolucion);
  EXCEPTION
    WHEN NO_DATA_FOUND THEN                      -- predefinida por Oracle
      IF v_paso = 'camion' THEN
        RAISE_APPLICATION_ERROR(-20012, UNISTR('El cami\00F3n ') || p_patente || ' no existe.');
      ELSE
        RAISE_APPLICATION_ERROR(-20012, 'El cliente ' || p_numrun || ' no existe.');
      END IF;
  END sp_registrar_arriendo;

  PROCEDURE sp_registrar_multa(
    p_id_arriendo IN NUMBER, p_tipo IN VARCHAR2, p_monto IN NUMBER,
    p_dias_retraso IN NUMBER, p_descripcion IN VARCHAR2, p_id_multa OUT NUMBER) IS
    v_existe NUMBER;
  BEGIN
    IF NOT fn_tipo_multa_valido(p_tipo) THEN
      RAISE e_tipo_multa_invalido;               -- definida por el usuario
    END IF;
    SELECT 1 INTO v_existe FROM arriendo_camion WHERE id_arriendo = p_id_arriendo;

    p_id_multa := seq_multa.NEXTVAL;
    INSERT INTO multa (id_multa, id_arriendo, tipo, monto, estado, dias_retraso, descripcion)
    VALUES (p_id_multa, p_id_arriendo, p_tipo, p_monto, 'PENDIENTE', p_dias_retraso, p_descripcion);
  EXCEPTION
    WHEN e_tipo_multa_invalido THEN
      RAISE_APPLICATION_ERROR(-20013, UNISTR('Tipo de multa no v\00E1lido: ') || p_tipo
        || UNISTR('. Usa RETRASO, DA\00D1O o GRUA.'));
    WHEN NO_DATA_FOUND THEN
      RAISE_APPLICATION_ERROR(-20014, 'El arriendo ' || p_id_arriendo || ' no existe.');
  END sp_registrar_multa;

  PROCEDURE sp_registrar_devolucion(
    p_id_arriendo IN NUMBER, p_fecha IN DATE, p_dias_retraso OUT NUMBER) IS
    v_inicio     DATE;
    v_dias       NUMBER;
    v_devolucion DATE;
  BEGIN
    SELECT fecha_ini_arriendo, dias_solicitados, fecha_devolucion
      INTO v_inicio, v_dias, v_devolucion
      FROM arriendo_camion
     WHERE id_arriendo = p_id_arriendo;

    IF v_devolucion IS NOT NULL THEN
      RAISE e_arriendo_devuelto;                 -- definida por el usuario
    END IF;

    -- El trigger trg_valida_fecha_devolucion rechaza una fecha anterior al inicio (ORA-20001)
    UPDATE arriendo_camion
       SET fecha_devolucion = p_fecha
     WHERE id_arriendo = p_id_arriendo;

    -- Dias de retraso = dias entre la devolucion y el termino pactado (nunca negativo)
    p_dias_retraso := GREATEST(0, TRUNC(p_fecha) - (TRUNC(v_inicio) + v_dias));
  EXCEPTION
    WHEN e_arriendo_devuelto THEN
      RAISE_APPLICATION_ERROR(-20015, 'El arriendo ' || p_id_arriendo || UNISTR(' ya tiene fecha de devoluci\00F3n.'));
    WHEN NO_DATA_FOUND THEN
      RAISE_APPLICATION_ERROR(-20014, 'El arriendo ' || p_id_arriendo || ' no existe.');
  END sp_registrar_devolucion;

  -- Cobranza por cliente: tres loops anidados con cursores explicitos con parametros
  -- (clientes -> arriendos del cliente -> multas del arriendo) y un RECORD que acumula los totales.
  PROCEDURE sp_generar_resumen_cobranza IS
    CURSOR c_clientes IS
      SELECT c.numrun_cli, c.pnombre_cli || ' ' || c.appaterno_cli AS nombre
        FROM cliente c
       WHERE EXISTS (SELECT 1 FROM arriendo_camion a WHERE a.numrun_cli = c.numrun_cli)
       ORDER BY c.numrun_cli;

    CURSOR c_arriendos(p_numrun NUMBER) IS
      SELECT id_arriendo FROM arriendo_camion WHERE numrun_cli = p_numrun;

    CURSOR c_multas(p_id_arriendo NUMBER) IS
      SELECT monto, estado FROM multa WHERE id_arriendo = p_id_arriendo;

    v_res r_cobranza;
  BEGIN
    DELETE FROM resumen_cobranza;

    FOR cli IN c_clientes LOOP
      v_res.numrun_cli        := cli.numrun_cli;
      v_res.nombre_cliente    := cli.nombre;
      v_res.arriendos         := 0;
      v_res.multas_pendientes := 0;
      v_res.monto_pendiente   := 0;

      FOR arr IN c_arriendos(cli.numrun_cli) LOOP
        v_res.arriendos := v_res.arriendos + 1;

        FOR mul IN c_multas(arr.id_arriendo) LOOP
          IF mul.estado = 'PENDIENTE' THEN
            v_res.multas_pendientes := v_res.multas_pendientes + 1;
            v_res.monto_pendiente   := v_res.monto_pendiente + mul.monto;
          END IF;
        END LOOP;
      END LOOP;

      INSERT INTO resumen_cobranza (numrun_cli, nombre_cliente, arriendos, multas_pendientes,
                                    monto_pendiente, fecha_calculo)
      VALUES (v_res.numrun_cli, v_res.nombre_cliente, v_res.arriendos, v_res.multas_pendientes,
              v_res.monto_pendiente, SYSDATE);
    END LOOP;
  EXCEPTION
    WHEN OTHERS THEN                             -- ultimo recurso: avisa con un codigo propio
      RAISE_APPLICATION_ERROR(-20016, 'Error al generar la cobranza: ' || SQLERRM);
  END sp_generar_resumen_cobranza;

END pkg_truck_rental;
/

-- ----------------------------------------------------------------------------
-- 4. Comprobaciones
-- ----------------------------------------------------------------------------
-- 4.1 No debe devolver filas (si aparece algo, es un error de compilacion)
SELECT name, type, line, text
FROM user_errors
WHERE name = 'PKG_TRUCK_RENTAL'
ORDER BY type, sequence;

-- 4.2 Ambos deben estar VALID
SELECT object_name, object_type, status
FROM user_objects
WHERE object_name IN ('PKG_TRUCK_RENTAL', 'TRG_AUDITORIA_ARRIENDOS', 'TRG_VALIDA_FECHA_DEVOLUCION')
ORDER BY object_name, object_type;

-- 4.3 Las funciones tambien se pueden usar en un SELECT.  Resultado esperado: dv = 5
SELECT pkg_truck_rental.fn_dv_rut(12345678) AS dv,
       pkg_truck_rental.fn_total_pendiente  AS total_pendiente
FROM dual;

-- 4.4 Procedimiento sin parametros (se deshace con ROLLBACK para no dejar datos de prueba)
BEGIN
  pkg_truck_rental.sp_generar_resumen_cobranza;
END;
/
SELECT numrun_cli, nombre_cliente, arriendos, multas_pendientes, monto_pendiente
FROM resumen_cobranza
ORDER BY monto_pendiente DESC, numrun_cli;
ROLLBACK;