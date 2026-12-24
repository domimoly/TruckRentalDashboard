-- Conectado como ALUMNO, despues de 04_paquete.sql. Se puede volver a ejecutar sin perder datos.
-- Cada cambio en arriendos, multas, clientes o camiones deja el arriendo afectado en CAMBIO_ARRIENDO.
-- La app (o cargar.py) lee los pendientes, actualiza MongoDB y anota el resultado en CARGA_MONGO.

BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE cambio_arriendo (
    id_cambio    NUMBER GENERATED ALWAYS AS IDENTITY CONSTRAINT pk_cambio_arriendo PRIMARY KEY,
    id_arriendo  NUMBER(7) NOT NULL,
    tabla        VARCHAR2(20) NOT NULL,
    accion       VARCHAR2(10) NOT NULL,
    fecha        TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL,
    fecha_carga  TIMESTAMP
  )';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE != -955 THEN
      RAISE;
    END IF;
END;
/

BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE carga_mongo (
    id_carga     NUMBER GENERATED ALWAYS AS IDENTITY CONSTRAINT pk_carga_mongo PRIMARY KEY,
    tipo         VARCHAR2(10) NOT NULL CONSTRAINT chk_carga_tipo CHECK (tipo IN (''CAMBIOS'', ''COMPLETA'')),
    fecha        TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL,
    segundos     NUMBER(8,2) NOT NULL,
    cambios      NUMBER(7) NOT NULL,
    guardados    NUMBER(7) NOT NULL,
    eliminados   NUMBER(7) NOT NULL,
    estado       VARCHAR2(5) NOT NULL CONSTRAINT chk_carga_estado CHECK (estado IN (''OK'', ''ERROR'')),
    detalle      VARCHAR2(300)
  )';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE != -955 THEN
      RAISE;
    END IF;
END;
/

CREATE OR REPLACE TRIGGER trg_cambio_arriendo
AFTER INSERT OR UPDATE OR DELETE ON arriendo_camion
FOR EACH ROW
DECLARE
  v_accion cambio_arriendo.accion%TYPE;
BEGIN
  v_accion := CASE WHEN INSERTING THEN 'INSERT' WHEN UPDATING THEN 'UPDATE' ELSE 'DELETE' END;

  INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  VALUES (NVL(:NEW.id_arriendo, :OLD.id_arriendo), 'ARRIENDO_CAMION', v_accion);
END;
/

CREATE OR REPLACE TRIGGER trg_cambio_multa
AFTER INSERT OR UPDATE OR DELETE ON multa
FOR EACH ROW
DECLARE
  v_accion cambio_arriendo.accion%TYPE;
BEGIN
  v_accion := CASE WHEN INSERTING THEN 'INSERT' WHEN UPDATING THEN 'UPDATE' ELSE 'DELETE' END;

  INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  VALUES (NVL(:NEW.id_arriendo, :OLD.id_arriendo), 'MULTA', v_accion);

  IF UPDATING AND :NEW.id_arriendo <> :OLD.id_arriendo THEN
    INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
    VALUES (:OLD.id_arriendo, 'MULTA', 'UPDATE');
  END IF;
END;
/

-- El cliente y el camion van dentro de cada documento, por eso se marcan todos sus arriendos.
CREATE OR REPLACE TRIGGER trg_cambio_cliente
AFTER UPDATE OF pnombre_cli, snombre_cli, appaterno_cli, id_tipo_cli ON cliente
FOR EACH ROW
BEGIN
  INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  SELECT id_arriendo, 'CLIENTE', 'UPDATE'
    FROM arriendo_camion
   WHERE numrun_cli = :NEW.numrun_cli;
END;
/

CREATE OR REPLACE TRIGGER trg_cambio_camion
AFTER UPDATE OF valor_arriendo_dia, valor_garantia_dia, id_marca, id_tipo_camion ON camion
FOR EACH ROW
BEGIN
  INSERT INTO cambio_arriendo (id_arriendo, tabla, accion)
  SELECT id_arriendo, 'CAMION', 'UPDATE'
    FROM arriendo_camion
   WHERE nro_patente = :NEW.nro_patente;
END;
/

-- No debe devolver filas
SELECT name, line, text
FROM user_errors
WHERE name LIKE 'TRG_CAMBIO%'
ORDER BY name, sequence;

-- Los cuatro deben estar VALID
SELECT object_name, status
FROM user_objects
WHERE object_name LIKE 'TRG_CAMBIO%'
ORDER BY object_name;
