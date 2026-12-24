<p align="center">
  <img src="assets/logo.svg" width="96" alt="Logo de Truck Rental">
</p>

<h1 align="center">Truck Rental</h1>

<p align="center">
  De Oracle a MongoDB: una interfaz web que registra arriendos y multas en Oracle<br>
  y los refleja al instante en MongoDB Atlas, con un dashboard calculado en Mongo.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-4DA3FF?style=flat-square">
  <img alt="Streamlit" src="https://img.shields.io/badge/Streamlit-1.50%2B-7C5CE0?style=flat-square">
  <img alt="Oracle" src="https://img.shields.io/badge/Oracle-21c%20XE-FF6B57?style=flat-square">
  <img alt="MongoDB" src="https://img.shields.io/badge/MongoDB-Atlas-35B8A5?style=flat-square">
</p>

---

![Dashboard de Truck Rental](docs/capturas/dashboard.png)

## Contenido

- [El caso](#el-caso)
- [Qué hace la app](#qué-hace-la-app)
- [Probarla sin instalar bases de datos](#probarla-sin-instalar-bases-de-datos)
- [Arquitectura](#arquitectura)
- [Modelo de datos](#modelo-de-datos)
- [Cómo pasan los datos de Oracle a MongoDB](#cómo-pasan-los-datos-de-oracle-a-mongodb)
- [Qué muestran los datos](#qué-muestran-los-datos)
- [Instalación](#instalación)
- [Preparar Oracle](#preparar-oracle)
- [Preparar MongoDB Atlas](#preparar-mongodb-atlas)
- [Ejecutar la app](#ejecutar-la-app)
- [Inicio de sesión](#inicio-de-sesión)
- [Páginas de la app](#páginas-de-la-app)
- [Paquete PL/SQL de Oracle](#paquete-plsql-de-oracle)
- [Pruebas](#pruebas)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Seguridad](#seguridad)
- [Solución de problemas](#solución-de-problemas)
- [Equipo](#equipo)

## El caso

Truck Rental arrienda camiones de carga pesada. Cobra por día, pide una garantía y aplica multas por retraso, daños o grúa.

La empresa tenía sus datos en dos bases que no se hablaban:

- **Oracle**, con los clientes, camiones, arriendos y multas en tablas relacionadas. Es donde se registra todo.
- **MongoDB**, con una copia de los arriendos para sacar reportes. Se llenaba a mano con scripts, así que se desactualizaba.

Registrar un arriendo exigía escribir SQL, y ver un resultado, escribir consultas de MongoDB y leer la respuesta en JSON.

El proyecto se armó por etapas en el ramo Taller de Base de Datos (BDY1103) de Duoc UC:

1. **Evaluación 2:** proceso en PL/SQL que consolida los arriendos del año.
2. **Evaluación 3:** modelo de documentos en MongoDB y consultas de agregación.
3. **Examen transversal:** una interfaz que registra en Oracle, refleja cada cambio en MongoDB y muestra los resultados sin escribir consultas.

La app responde lo que necesita cada persona de la empresa:

| Quién | Qué necesita saber | Dónde lo ve |
| --- | --- | --- |
| Quien arrienda | Si el camión está libre y si el cliente debe multas | Nuevo arriendo |
| Quien recibe el camión | Cuántos días se atrasó y cuánto cobrar | Arriendos |
| Quien cobra | Cuánto debe cada cliente | Multas y Clientes |
| Gerencia | Ingresos, meses fuertes y camiones más rentables | Dashboard |
| Mantención | A qué taller fue cada camión | Mantenimiento |
| Quien cuida los datos | Qué está mal registrado y si las dos bases coinciden | Calidad de datos y Sincronización |

## Qué hace la app

- Registra clientes, camiones, arriendos, multas y devoluciones en Oracle, con las reglas en un paquete PL/SQL.
- No deja arrendar el mismo camión dos veces en las mismas fechas.
- Pasa los cambios a MongoDB, incluso los que se hacen directo en Oracle por fuera de la app.
- Guarda un historial de cada carga: cuántos cambios traía, cuánto demoró y si falló.
- Muestra un dashboard con cuatro indicadores y cinco gráficos, todos calculados en MongoDB.
- Revisa la calidad de los datos con siete reglas y lista los arriendos que hay que corregir o cobrar.
- Muestra los errores de Oracle y MongoDB en español.

| Calidad de datos | Historial de cargas |
| --- | --- |
| ![Página Calidad de datos](docs/capturas/calidad.png) | ![Página Sincronización](docs/capturas/sincronizacion.png) |

Las capturas son del modo demo.

## Probarla sin instalar bases de datos

El modo demo usa un Oracle y un MongoDB simulados en memoria, con los mismos 98 arriendos del taller. Lo que registres se pierde al cerrarlo.

```bash
git clone https://github.com/domimoly/TruckRentalDashboard.git
cd TruckRentalDashboard
python -m pip install -r requirements-dev.txt
python -m streamlit run demo.py
```

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] --> A[App en Streamlit]
    X[SQL Developer u otra app] --> O
    A -->|1. guarda| O[(Oracle 21c XE)]
    A -->|2. refleja al instante| M[(MongoDB Atlas)]
    O -->|triggers| C[CAMBIO_ARRIENDO]
    C -->|3. carga de cambios| M
    M -->|agregaciones| A
```

| Capa | Tecnología | Para qué se usa |
| --- | --- | --- |
| Transaccional | Oracle 21c XE (`oracledb`, modo thin) | Registro, reglas en PL/SQL, triggers y secuencias |
| Analítica | MongoDB Atlas (`pymongo`) | Un documento por arriendo, dashboard y fichas |
| Interfaz | Streamlit, Plotly | Páginas, formularios y gráficos |

Oracle es la **fuente de verdad**. Si un dato no pasa las reglas de Oracle, tampoco llega a MongoDB. Si MongoDB falla, el dato queda guardado en Oracle y pasa en la carga siguiente.

## Modelo de datos

En Oracle, un arriendo une un cliente con un camión:

```mermaid
erDiagram
    CLIENTE ||--o{ ARRIENDO_CAMION : arrienda
    CAMION ||--o{ ARRIENDO_CAMION : "se arrienda en"
    ARRIENDO_CAMION ||--o{ MULTA : tiene
    TIPO_CLIENTE ||--o{ CLIENTE : clasifica
    COMUNA |o--o{ CLIENTE : "vive en"
    MARCA ||--o{ CAMION : fabrica
    TIPO_CAMION ||--o{ CAMION : clasifica
    EMPLEADO |o--o{ CAMION : "a cargo de"
    ARRIENDO_CAMION {
        number id_arriendo PK
        varchar2 nro_patente FK
        number numrun_cli FK
        date fecha_ini_arriendo
        number dias_solicitados
        date fecha_devolucion
    }
    MULTA {
        number id_multa PK
        number id_arriendo FK
        varchar2 tipo
        number monto
        varchar2 estado
        number dias_retraso
    }
```

En MongoDB, cada arriendo es un documento con todo adentro, así el dashboard no necesita JOIN:

```json
{
  "_id": "ARR-2025-0001",
  "id_oracle": 1,
  "anno_proceso": 2025,
  "camion": { "patente": "AA1001", "marca": "Toyota", "tipo_camion": "Trailer" },
  "cliente": { "rut": "12345678", "nombre": "Ana Prueba", "tipo_cliente": "Socio" },
  "fechas": { "inicio": "2025-03-03T00:00:00", "devolucion": "2025-03-07T00:00:00", "dias_solicitados": 1 },
  "finanzas": {
    "valor_arriendo_dia": 23000,
    "total_arriendo": 23000,
    "garantia_aplicada": "POR DEFECTO",
    "monto_garantia": 100000
  },
  "multas": [
    { "id_multa": 1, "tipo": "RETRASO", "monto": 30000, "estado": "PENDIENTE", "detalles": { "dias_retraso": 3 } },
    { "id_multa": 2, "tipo": "DAÑO", "monto": 50000, "estado": "PAGADA", "detalles": { "descripcion": "Rayón en puerta lateral" } }
  ],
  "origen": "oracle",
  "sincronizado": "2025-03-07T13:00:00Z"
}
```

La garantía `POR DEFECTO` se aplica cuando el camión no tiene garantía propia en Oracle. El mantenimiento va en otra colección, `mantenimiento_camiones`, porque cambia por su cuenta y se une por patente con `$lookup`.

## Cómo pasan los datos de Oracle a MongoDB

1. **Al instante.** Cada acción de la app se confirma en Oracle y enseguida se escribe en MongoDB.
2. **Carga de cambios.** Los triggers de `sql/05_cambios.sql` anotan en `CAMBIO_ARRIENDO` qué arriendo cambió, aunque el cambio venga de otro programa. Con la app abierta, cada 30 segundos se leen los pendientes y se actualizan solo esos documentos.
3. **Copia completa.** El botón **Sincronizar todo** compara y copia todo desde cero. Sirve para la primera vez o para reparar.

La carga de cambios vuelve a leer el arriendo desde Oracle en vez de copiar el cambio, así que repetirla no duplica nada. Solo corre una a la vez, y los cambios se marcan como listos después de que MongoDB los guardó. Cada carga queda en `CARGA_MONGO`.

También se puede dejar funcionando sin abrir la app:

```bash
python cargar.py             # carga lo pendiente y termina
python cargar.py --cada 30   # queda cargando cada 30 segundos
python cargar.py --todo      # copia completa
```

Usa los datos de `config_local.json` y pide las contraseñas. También las lee de `TRUCK_ORACLE_CLAVE` y `TRUCK_MONGO_CLAVE`.

Operaciones de MongoDB que usa la app:

| Acción en la app | Operación en MongoDB |
| --- | --- |
| Registrar multa | `update_one` con `$push` sobre el arreglo `multas` |
| Cambiar estado de una multa | `update_one` con `$set` y `arrayFilters` |
| Condonar por cliente | `update_many` con `$set` y `arrayFilters` |
| Registrar devolución | `update_one` con `$set` sobre `fechas.devolucion` |
| Nuevo arriendo y sincronización | `replace_one` / `bulk_write` con `upsert` |
| Eliminar arriendo | `delete_one` |
| Ver arriendos con su taller | `aggregate` con `$lookup` y `$project` hacia `mantenimiento_camiones` |
| Guardar mantenimiento de un camión | `update_one` con `$set` y `upsert` sobre `mantenimiento_camiones` (un registro por patente) |
| Eliminar mantenimiento | `delete_one` sobre `mantenimiento_camiones` |

El mantenimiento solo existe en MongoDB, por eso ninguna carga lo toca. Un cliente o un camión nuevo llega a MongoDB con su primer arriendo, porque va dentro de él.

## Qué muestran los datos

Con los 98 arriendos de práctica del taller, la página **Calidad de datos** encuentra esto:

- **31 arriendos se devolvieron tarde y solo 2 tienen multa por retraso.** Los otros 29 suman 218 días de atraso. A $10.000 por día, son $2.180.000 sin cobrar.
- **56 arriendos se cruzan en fechas con otro del mismo camión.** El script original no lo controla. La app sí, al registrar uno nuevo.
- **El primer marzo es el mes más alto**, con $2,9 millones, y no hay ningún arriendo entre octubre y febrero.

El script calcula las fechas según el año en que se ejecuta, por eso los años pueden cambiar entre una instalación y otra.

## Instalación

Necesitas Oracle Database 21c XE con SQL Developer, Python 3.10 o superior y un clúster de MongoDB Atlas (el plan gratuito M0 alcanza).

```bash
git clone https://github.com/domimoly/TruckRentalDashboard.git
cd TruckRentalDashboard

# opcional pero recomendado: entorno virtual
python -m venv .venv
.venv\Scripts\activate          # en Linux o macOS: source .venv/bin/activate

python -m pip install -r requirements.txt
```

`oracledb` trabaja en modo thin, por lo que no hace falta instalar Oracle Client.

## Preparar Oracle

Los scripts están en la carpeta [`sql/`](sql/). Se ejecutan una sola vez, en este orden:

| Orden | Archivo | Conectado como | Qué hace |
| --- | --- | --- | --- |
| 1 | `sql/01_usuario.sql` | `SYS` en el servicio `XEPDB1` (no en `CDB$ROOT`) | Crea el usuario `alumno`, solo si no existe |
| 2 | `sql/02_tablas.sql` | `alumno` | Crea las tablas del taller y carga 98 arriendos |
| 3 | `sql/03_multas.sql` | `alumno` | Crea la tabla `MULTA`, el trigger que valida las fechas y cinco multas de ejemplo |
| 4 | `sql/04_paquete.sql` | `alumno` | Crea el paquete `PKG_TRUCK_RENTAL`, la cobranza y la auditoría |
| 5 | `sql/05_cambios.sql` | `alumno` | Crea los triggers y las tablas para pasar los cambios solos a MongoDB |

La app no deja iniciar sesión si falta el paquete del paso 4. Sin el paso 5 funciona igual, pero los cambios hechos por fuera de la app hay que copiarlos con **Sincronizar todo**. Al terminar los pasos 4 y 5, la consulta a `user_errors` no debe devolver filas.

Si ya tenías la base instalada, basta con ejecutar el paso 5. Si vuelves a ejecutar el paso 2, repite también los siguientes, porque borra las tablas y sus triggers.

Antes del paso 1 comprueba que la conexión `SYS` apunte a `XEPDB1`: `SELECT SYS_CONTEXT('USERENV', 'CON_NAME') FROM dual;` debe responder `XEPDB1`. Si responde `CDB$ROOT`, el usuario se crearía en el contenedor equivocado y la app no podría iniciar sesión.

Antes de los pasos 2 al 5, verifica que la hoja de SQL Developer esté conectada al usuario correcto:

```sql
SELECT USER FROM dual;   -- debe responder ALUMNO
```

Resultado esperado después del paso 3: 5 multas, de las cuales 3 están pendientes y suman 110.000.

## Preparar MongoDB Atlas

1. Crea un clúster gratuito (M0).
2. En **Database Access**, crea un usuario de base de datos con permisos de lectura y escritura. Este usuario es el que pide la app, no tu cuenta de Atlas.
3. En **Network Access**, agrega tu IP actual. Si cambias de red o de computador, agrégala de nuevo.
4. En **Connect > Drivers**, copia el servidor (la parte `cluster0.xxxxx.mongodb.net` de la cadena de conexión).

La base `truck_rental_db` y la colección `arriendos_historicos` se crean solas en la primera sincronización. La colección `mantenimiento_camiones` (la de la Evaluación 3) se crea sola al guardar el primer mantenimiento desde la app, o se reutiliza si ya la tienes en Atlas.

## Ejecutar la app

Desde la carpeta del proyecto:

```bash
python -m streamlit run app.py
```

Se abre una pestaña en `http://localhost:8501`. La primera vez, entra a **Sincronización** y presiona **Sincronizar todo** para copiar los datos de Oracle a MongoDB. Si el puerto está ocupado, agrega `--server.port 8502`.

## Inicio de sesión

| Sección | Campo | Valor habitual |
| --- | --- | --- |
| Oracle | Usuario Oracle | `alumno` |
| Oracle | Contraseña Oracle | la de tu usuario |
| MongoDB Atlas | Usuario MongoDB | usuario de base de datos de Atlas |
| MongoDB Atlas | Contraseña MongoDB | la de ese usuario |
| Ajustes de conexión | Host de Oracle | `localhost` |
| Ajustes de conexión | Puerto de Oracle | `1521` |
| Ajustes de conexión | Servicio de Oracle | `XEPDB1` |
| Ajustes de conexión | Servidor de MongoDB | `cluster0.xxxxx.mongodb.net` |
| Ajustes de conexión | Base de datos de MongoDB | `truck_rental_db` |

La app prueba las dos conexiones antes de entrar y avisa cuál falló. Las contraseñas viven solo en la sesión del navegador: no se escriben en ningún archivo.

## Páginas de la app

| Página | Qué hace |
| --- | --- |
| Dashboard | Indicadores y gráficos calculados en MongoDB, incluidos los ingresos por mes, con la consulta de cada uno a la vista |
| Clientes | Búsqueda por nombre o RUT y ficha con estado, saldo por cobrar, arriendos y multas |
| Nuevo cliente | Registra un cliente en Oracle con `sp_registrar_cliente`, con RUT validado (módulo 11) y aviso si el RUT ya existe. En MongoDB aparece con su primer arriendo |
| Nuevo camión | Registra un camión en Oracle con `sp_registrar_camion` (patente de 6 caracteres, marca, tipo, color, motor, valores y empleado responsable). En MongoDB aparece con su primer arriendo |
| Nuevo arriendo | Registra un arriendo en Oracle con `sp_registrar_arriendo` (el trigger valida las fechas), avisa si el cliente tiene multas pendientes y lo refleja en MongoDB |
| Multas | Registrar multa, cambiar su estado, condonar las pendientes de un cliente y calcular la cobranza por cliente en Oracle |
| Arriendos | Consulta con filtros y eliminación; registro de devoluciones (con multa por retraso opcional) y auditoría del trigger de Oracle |
| Mantenimiento | Une cada arriendo con el taller de su camión usando `$lookup` sobre la colección `mantenimiento_camiones` (los arriendos sin registro igual aparecen) y permite guardar o eliminar el mantenimiento de un camión. Esta información vive solo en MongoDB |
| Calidad de datos | Siete reglas sobre todos los arriendos, con la lista de retrasos sin multa y de fechas cruzadas |
| Sincronización | Compara Oracle y MongoDB, muestra el historial de cargas y permite volver a copiar todo |

## Paquete PL/SQL de Oracle

Las escrituras en Oracle no son SQL suelto: la app llama al paquete `PKG_TRUCK_RENTAL` (`sql/04_paquete.sql`), de modo que cualquier otra aplicación puede reutilizar la misma lógica.

| Objeto | Tipo | Dónde lo usa la app |
| --- | --- | --- |
| `fn_dv_rut(p_numrun)` | Función con parámetro (módulo 11) | Nuevo cliente |
| `fn_deuda_cliente(p_numrun)` | Función con parámetro | Aviso en Nuevo arriendo |
| `fn_total_pendiente` | Función sin parámetros | Cobranza (comparación con MongoDB) |
| `sp_registrar_cliente`, `sp_registrar_camion`, `sp_registrar_arriendo`, `sp_registrar_multa`, `sp_registrar_devolucion` | Procedimientos con parámetros (los tres últimos devuelven un valor con `OUT`) | Nuevo cliente, Nuevo camión, Nuevo arriendo, Multas y Arriendos |
| `sp_generar_resumen_cobranza` | Procedimiento sin parámetros: tres loops anidados con cursores con parámetros y un `RECORD` | Multas, pestaña Cobranza en Oracle |
| `t_tipos_multa` (`VARRAY`) y `r_cobranza` (`RECORD`) | Tipos compuestos públicos | Validación del tipo de multa y acumulación de la cobranza |
| `e_rut_invalido`, `e_tipo_multa_invalido`, `e_arriendo_devuelto`, `e_patente_invalida` | Excepciones del usuario (ORA-20010, 20013, 20015 y 20017) | Mensajes de la app |
| `DUP_VAL_ON_INDEX`, `NO_DATA_FOUND` | Excepciones predefinidas de Oracle | RUT repetido y camión, cliente o arriendo inexistente |
| `fn_tipo_multa_valido`, `pr_validar_rut` y el `VARRAY` interno | Elementos privados del cuerpo | No se pueden llamar desde fuera |

Los procedimientos no hacen `COMMIT`: lo decide quien los llama (la app). Los triggers `trg_valida_fecha_devolucion` (fila) y `trg_auditoria_arriendos` (sentencia) siguen vigentes sobre `ARRIENDO_CAMION`.

## Pruebas

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

Son 52 pruebas. Abren cada página, llenan los formularios y comprueban el resultado en las dos bases simuladas. También revisan la carga de cambios, por ejemplo qué pasa si MongoDB se cae a mitad de camino.

El Oracle simulado imita las reglas del paquete para probar la app, pero no ejecuta PL/SQL. El paquete y los triggers se comprueban en Oracle con las consultas que están al final de cada script.

## Estructura del proyecto

```text
TruckRentalDashboard/
├── app.py                    # inicio de sesión, menú y páginas
├── cargar.py                 # carga de cambios sin abrir la app
├── demo.py                   # la app con bases simuladas
├── truck/
│   ├── conexion.py           # Oracle, MongoDB y mensajes de error
│   ├── consultas.py          # consultas SQL
│   ├── pipelines.py          # agregaciones de MongoDB
│   ├── sync.py               # de filas de Oracle a documentos
│   ├── carga.py              # carga de cambios e historial
│   ├── calidad.py            # reglas de calidad
│   ├── demo.py               # Oracle y MongoDB en memoria
│   ├── config.py, texto.py   # constantes y formatos
│   ├── ui.py, estilos.py, estilos.css
│   └── paginas/              # una página de la app por archivo
├── sql/                      # scripts de Oracle, en orden
├── tests/
├── docs/capturas/
└── config_local.example.json
```

`config_local.json` es opcional: deja escritos en el formulario los datos que no son secretos. Copia `config_local.example.json` con ese nombre y edítalo. Está en `.gitignore` y nunca guarda contraseñas.

## Seguridad

- Las contraseñas de Oracle y de MongoDB se piden en cada inicio de sesión y no se almacenan en disco.
- `config_local.json` solo debe contener datos no secretos y está excluido de Git.
- Todas las consultas a Oracle usan variables de enlace (`:p_id`, `:p_run`, etc.), no se arman con texto concatenado.
- Los textos que se muestran en tablas HTML se escapan antes de dibujarse.
- En Atlas, autoriza solo las IP que realmente uses.

## Solución de problemas

| Mensaje | Qué hacer |
| --- | --- |
| Usuario o contraseña de Oracle incorrectos (`ORA-01017`) | Prueba las mismas credenciales en SQL Developer, con el Rol en «valor por defecto» (`SYSDBA` es solo para `sys`). Si aun así falla, comprueba que `alumno` se creó en `XEPDB1` y no en `CDB$ROOT` |
| Una multa no se guarda (`ORA-02290`, `CHK_MULTA_TIPO`) | La tabla `MULTA` se creó con una versión antigua de `sql/03_multas.sql` que no guardó bien la Ñ de `DAÑO`. Usa la versión actual del script, que solo tiene caracteres ASCII |
| No se pudo conectar con Oracle (`ORA-12541`, `DPY-6005`) | Enciende `OracleServiceXE` y el listener; revisa host, puerto y servicio `XEPDB1` |
| Falta una tabla en Oracle (`ORA-00942`) | Ejecuta `SELECT USER FROM dual;` y corre `sql/03_multas.sql` y `sql/04_paquete.sql` desde la conexión `alumno` |
| Falta el paquete `PKG_TRUCK_RENTAL` (`PLS-00201`) | Corre `sql/04_paquete.sql` desde `alumno`; si ya lo corriste, revisa la consulta de `user_errors` del final del script |
| Mensajes `ORA-20010` a `ORA-20018` | Son validaciones del paquete (RUT, tipo de multa, arriendo inexistente o ya devuelto, patente inválida o repetida); el texto dice qué corregir |
| El trigger de Oracle rechazó el registro (`ORA-20001`) | La fecha de devolución es anterior al inicio; corrígela |
| Usuario o contraseña de MongoDB incorrectos | Usa el usuario de base de datos de Atlas, no tu cuenta |
| MongoDB Atlas no respondió | Agrega tu IP actual en Network Access y revisa tu internet |
| La barra lateral dice que los cambios son «manual» | Falta ejecutar `sql/05_cambios.sql` conectado como `alumno` |
| El Dashboard dice que MongoDB está vacío | Haz la primera sincronización en la página Sincronización |
| La app pide iniciar sesión otra vez | Recargar el navegador (F5) cierra la sesión; es lo esperado |

El manual de uso paso a paso, con pruebas de verificación y un guion para la demo, está en el documento «Manual de Uso: Truck Rental (Oracle + MongoDB)» del equipo.

## Equipo

Proyecto del taller de base de datos (BDY1103), Duoc UC.

- Dominga Ruiz
- Jenifer Galiz
- Daniel Gonzalez