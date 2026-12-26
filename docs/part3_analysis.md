# Parte 3 — Análisis de consulta SQL

## Pregunta de negocio

¿Cuántas intervenciones de moderación se realizaron por comunidad, tipo de acción y mes, y qué agente moderador las ejecutó?

Esta consulta permite identificar comunidades con mayor actividad de moderación, detectar patrones de comportamiento y monitorear qué agentes moderadores son más activos a lo largo del tiempo.

---

## Consulta

```sql
SELECT 
    C.nombre                        AS comunidad,
    A.nombre                        AS agente_moderador,
    U.alias                         AS usuario_administrador,
    I.tipo                          AS tipo_accion,
    EXTRACT(YEAR FROM I.fecha)      AS anio,
    EXTRACT(MONTH FROM I.fecha)     AS mes,
    COUNT(*)                        AS total_intervenciones
FROM INTERVIENE I
JOIN AGENTE    A ON A.id   = I.id_agente
JOIN COMUNIDAD C ON C.id   = I.id_comunidad
JOIN USUARIO   U ON U.mail = A.id_usuario
GROUP BY 
    C.nombre, A.nombre, U.alias, I.tipo,
    EXTRACT(YEAR FROM I.fecha), EXTRACT(MONTH FROM I.fecha)
ORDER BY anio, mes, total_intervenciones DESC;
```

**Tablas involucradas:** INTERVIENE, AGENTE, COMUNIDAD, USUARIO.

---

## Plan observado

La [captura del plan de ejecución](../assets/screenshots/executionplan.png) muestra estas operaciones:

- Oracle hace `TABLE ACCESS FULL` sobre `INTERVIENE`. La consulta no aplica filtros que reduzcan las intervenciones antes de las uniones.
- Para unir `INTERVIENE` con `AGENTE`, Oracle usa un `MERGE JOIN`. Ordena las filas de `INTERVIENE` con `SORT JOIN` y obtiene las de `AGENTE` mediante `PK_AGENTE` y acceso a la tabla por `ROWID`.
- Oracle incorpora `COMUNIDAD` y `USUARIO` mediante `HASH JOIN`. En ambos casos el plan combina índices para obtener las columnas consultadas.
- `HASH GROUP BY` calcula los conteos. `SORT ORDER BY` aplica la ordenación final.

Las cardinalidades y los costos de la captura son estimaciones del optimizador para este plan. El plan puede cambiar según los datos, las estadísticas y los filtros.

## Posibles mejoras

- Evaluar un índice sobre `INTERVIENE.fecha` si se incorpora un filtro por rango de fechas.
- Evaluar un índice sobre `INTERVIENE.id_comunidad` si el reporte se filtra por comunidad.
- Considerar una vista materializada con refresco periódico si el reporte se consulta con frecuencia y las agregaciones cuestan lo suficiente para justificar el mantenimiento.
