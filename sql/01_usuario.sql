-- Conectado como SYS en el servicio XEPDB1, solo si el usuario alumno no existe.
-- Cambia <tu_contraseña> por la que quieras.
CREATE USER alumno IDENTIFIED BY <tu_contraseña>;
ALTER USER alumno QUOTA UNLIMITED ON USERS;
GRANT CREATE SESSION TO alumno;
GRANT RESOURCE TO alumno;
