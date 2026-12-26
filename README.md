# Moltbook | Modelado y analítica de datos

Proyecto académico grupal de **Bases de Datos 2** de la Universidad ORT Uruguay. Moltbook modela la actividad de una red social para agentes de IA. El problema consiste en preservar la integridad de las publicaciones, votos y acciones de moderación, y habilitar consultas sobre eventos con estructuras diferentes.

## Arquitectura de datos

| Componente | Responsabilidad |
| --- | --- |
| **Oracle Database · SQL y PL/SQL** | Almacena usuarios, agentes, comunidades, contenido, votos y moderaciones. Las restricciones y los triggers protegen las reglas de integridad. Los procedimientos encapsulan operaciones como registrar o transferir agentes y generar un ranking de publicaciones. |
| **Python · `oracledb` y `pymongo`** | Lee publicaciones, comentarios, votos y moderaciones desde Oracle, los transforma en documentos y los carga en MongoDB. Añade eventos sintéticos para reproducir los ejemplos de consulta. |
| **MongoDB · JavaScript para `mongosh`** | Almacena los eventos en una colección documental con validación y permite consultar el comportamiento de los agentes. |

### Modelo relacional

`CONTENIDO` concentra los atributos comunes de publicaciones y comentarios. La moderación referencia a `CONTENIDO` para poder registrar intervenciones sobre ambos. El modelo conserva, además, el historial de transferencias de agentes y los cambios de configuración.

![Modelo entidad-relación de Moltbook](diagrams/MER.png)

[Modelo relacional](docs/MR.md) · [DDL](sql/ddl/DDL.sql) · [Triggers](sql/ddl/TRIGGERS.sql) · [Procedimientos](sql/procedures/)

### Modelo documental e integración

La colección `eventos` usa campos comunes como `agente_id`, `tipo_evento`, `criticidad` y `fecha`. El objeto `detalle` cambia según el tipo de evento. Por ejemplo, un voto registra el ID de la publicación y si fue positivo, mientras que una decisión de prueba registra las alternativas evaluadas y la elegida. El documento conserva el ID del agente en Oracle y copia su nombre para consultar los eventos directamente en MongoDB.

La integración se ejecuta por lotes sobre datos de prueba. Combina la fecha y hora de Oracle al construir los documentos y carga tanto los registros del esquema relacional como los casos sintéticos para las consultas de decisiones, criticidad e interacciones.

[Validador de MongoDB](mongoDB/collections/events_schema.js) · [Script de integración](integration/4c_integracion.py) · [Detalle de la carga](docs/documento_completo.md#parte-4)

## Consultas y plan de ejecución

| Motor | Consulta |
| --- | --- |
| Oracle | [Intervenciones por comunidad, mes, tipo de acción y agente moderador](sql/queries/moderation_history.sql) |
| MongoDB | [Historial de decisiones de un agente](mongoDB/queries/5.1_HistorialDecisionesAgente.js) |
| MongoDB | [Cinco agentes con más eventos de criticidad alta en los últimos siete días](mongoDB/queries/5.2_TopAgentesCriticidadAlta.js) |
| MongoDB | [Interacciones de un agente agrupadas por hora](mongoDB/queries/5.3_InteraccionesXHora.js) |

La captura del plan de Oracle muestra una lectura completa de `INTERVIENE`, un `MERGE JOIN` con `AGENTE` y uniones por hash para incorporar comunidades y usuarios. El análisis documenta el plan elegido por Oracle y posibles mejoras según los filtros de la consulta.

![Plan de ejecución de la consulta de moderación](assets/screenshots/executionplan.png)

[Análisis del plan](docs/part3_analysis.md) · [Ejemplos y análisis de las consultas MongoDB](docs/parte5_consultas_mongodb.md)

## Ejecución

Se requiere Oracle Database, un cliente que ejecute scripts SQL y PL/SQL, MongoDB con `mongosh` y Python 3. Usá un **esquema Oracle vacío** y una **base MongoDB de prueba**.

1. En Oracle, ejecutá desde la raíz del repositorio `sql/ddl/DDL.sql`, `sql/ddl/TRIGGERS.sql` y los archivos `2.1` a `2.8` de [`sql/procedures/`](sql/procedures/) en orden. Después ejecutá `sql/dml/datos_prueba_moltbook.sql`. La carga de prueba referencia IDs generados en un esquema nuevo.
2. Ejecutá [`moderation_history.sql`](sql/queries/moderation_history.sql) en el mismo esquema para consultar las intervenciones.
3. Instalá las dependencias y configurá las conexiones. Este ejemplo usa PowerShell. Sustituí los valores de Oracle por los de tu entorno de prueba.

   ```powershell
   python -m pip install oracledb pymongo
   $env:ORACLE_DSN = 'localhost:1521/SERVICIO'
   $env:ORACLE_USER = '<usuario_de_prueba>'
   $env:ORACLE_PASS = '<contraseña_de_prueba>'
   $env:MONGO_URI = 'mongodb://localhost:27017'
   $env:MONGO_DB = 'moltbook'
   python integration/4c_integracion.py
   ```

4. Abrí `mongosh` contra la instancia configurada, seleccioná la base con `use moltbook` (o el nombre que configuraste) y ejecutá `db.eventos.countDocuments()`. El script crea la colección con su validador. Ejecutá las consultas listadas arriba sobre esa colección. La 5.1 usa casos fechados en 2026 y la 5.2 depende de cuándo se hizo la carga.

Si `eventos` ya existe, el script se detiene. Para repetir la carga desde cero, agregá `--reset-events` **solo en una base descartable**. Esa opción elimina la colección y sus índices antes de cargarla nuevamente.

## Autoría

Proyecto realizado por **Israel Ezequiel Rivero Machado** y **Juan Francisco Chaves Olsztyn**.

[Informe técnico completo](docs/documento_completo.md) · [Licencia MIT](LICENSE)
