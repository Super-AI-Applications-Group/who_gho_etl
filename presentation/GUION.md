# Presentación: WHO GHO ETL (16 dic 2026)

Seguimiento de la presentación y guion. Fuente de slides: `presentation/main.pptx` (22 slides, generado desde `presentation/template/template.pptx`).
**Formato:** 15 min por grupo. Objetivo: 13 min de charla + 2 min de demo y preguntas.
**Reparto de trabajo** (para el informe, sección "Who did what"):

| Persona | Parte |
|---|---|
| Guillem Gonzalo | Infraestructura (Docker Compose, PostgreSQL, Grafana, API) y extracción de datos (GHO, World Bank, reintentos, bronze) |
| David Larrosa | Transformación (silver, normalización, rechazos, calidad) |
| Oumayma Chikhaoui | Carga (load idempotente, migraciones, gold) |

Reparto de la charla: pendiente de decidir (sugerencia: cada persona presenta su parte, ~4 min cada una).

---

## 1. Estado antes de presentar

### Presentación (lo que falta)

- [ ] Reparto de partes y nombre de quién habla en cada slide (ver sección 2).
- [ ] Revisar render de slides 2–22 en PowerPoint o Keynote (solo se ha verificado la portada).
- [ ] Cotejar cifras de la slide 8 (54,782 / 54,312 / 470 / 99.1%) con la base de datos actual.
- [ ] Ensayo cronometrado: si pasa de 15 min, recortar slides 11, 15 y 16.
- [ ] Demo en vivo del dashboard (Grafana en http://localhost:3000): arrancar `postgres` y `grafana` antes de la clase. Plan B: captura de la slide 12.
- [ ] Copia de la presentación en PDF y en USB por si falla el portátil.

### Requisitos del enunciado frente al proyecto

Lista basada en el enunciado del PDF "Project 1: Build an ETL Pipeline" (`docs/`, ignorado por git).

| Requisito | Estado | Dónde está / qué falta |
|---|---|---|
| Problema y 2–3 preguntas del dashboard | OK | README, sección "Questions the dashboard answers" |
| Extract: retries, timeouts, 429/5xx, espera entre intentos | OK | `src/etl/http.py` (backoff exponencial) |
| Extract: guardar la respuesta cruda (bronze) | OK | `data/bronze/<INDICATOR>/<run_id>_skip<N>.json` |
| Extract: sin secretos en código | OK | `.env` ignorado; `.env.example` solo nombres de variables |
| Extract: más de 1 fuente | OK | GHO + World Bank |
| Extract: log de cuántos registros, cuándo y de dónde | Parcial | Se loguean registros y tiempos. Revisar si aparece la URL de origen en el log |
| Transform: duplicados e identificador del registro | Parcial | Se resuelve por `ON CONFLICT (indicator_code, country_code, year, dimension)`. No hay paso explícito de deduplicación en `transform.py`; explicarlo en la documentación |
| Transform: normalizar texto (espacios, URLs, encoding, casing) | Parcial | Solo `strip()` en valores. Los datos son numéricos y códigos; decir explícitamente que no aplica el resto |
| Transform: filtrar lo que no se necesita | OK | Por enfermedad en `config/diseases.toml`; filtro por año en la extracción |
| Transform: GDPR / anonimizar datos personales | Sin código | No hay datos personales (estadísticas agregadas por país). Decirlo explícitamente en slides y documentación. Existe una sección en `report/content/4.tex`; revisar que diga "no aplica" de forma clara |
| Transform: calidad (campos, tipos, rangos) y qué pasa con un registro fallido | OK | `RejectedRecord` en `transform.py`; conteo por motivo en la salida (`rejected N: motivo`) |
| Load: BD justificada, esquema documentado | OK | README, sección "Database schema"; migraciones numeradas |
| Load: idempotente | OK | Upsert por clave natural; tests en `test_load.py` |
| Load: BD en su propio contenedor con persistencia | OK | Servicio `postgres`, volumen `pgdata` |
| Medallion: bronze/silver/gold visibles | OK | `data/bronze`, tabla `observations`, vista `gold_observations` |
| Versionado: commits de cada miembro del grupo | **Falta verificar** | `git shortlog` en `dev` solo muestra a guillemgonzalo (51 commits). Confirmar con David y Oumayma qué aportaron y cómo quedará en la documentación |
| Versionado: dependencias fijadas | OK | `pyproject.toml` + `uv.lock` |
| Versionado: tag de la entrega | OK | `v1.1` (pendiente de re-verificar antes del 18 dic) |
| Orquestación: un solo comando | OK | `docker compose up --build` |
| Orquestación: un fallo para la etapa con mensaje claro | Parcial | Códigos de salida 0/1/2 y mensaje de fallo; el etl sigue en bucle en la siguiente ejecución (decisión deliberada, explicarla) |
| Dashboard: cada gráfico responde a una pregunta | OK | Tres paneles mapeados a las preguntas del README |
| Documentación PDF (máx. 30 páginas) | Pendiente | Informe en `report/` (~21 páginas según la última compilación; recompilar y contar) |
| Test de reproducibilidad desde el tag | Pendiente | Clonar `v1.1` en un directorio limpio, seguir el README y guardar el log |
| Entrega 18 dic: zip + URL de GitHub | Pendiente | Ver plazo en el enunciado |

Pendientes del código o de la documentación, por prioridad:

1. **Commits de los demás miembros.** Sin ellos el criterio de "commits de cada miembro" queda cojo. Decidir con el grupo antes del 18 dic.
2. **Deduplicación explícita.** Añadir una frase en el informe y en el README: el registro se identifica por `(indicator_code, country_code, year, dimension)` y el upsert descarta duplicados entre ejecuciones.
3. **GDPR explícito "no aplica".** Una frase en el informe y una línea en la slide de Sources o Limitations.
4. **Log de origen.** Comprobar que el log de cada ejecución indica la URL de origen. Si no, es un cambio pequeño en `pipeline.py` o `extract.py`; no lo hago sin tu OK.
5. **Reinicio del contenedor `etl` tras reinicio del equipo.** No verificado. Revisar `restart:` en `docker-compose.yml` y mencionarlo en las limitaciones si no existe.

---

## 2. Guion por slide

Tiempos aproximados. Total objetivo: 13 min de charla.

| # | Slide | Tiempo | Quién | Qué decir |
|---|---|---|---|---|
| 1 | Portada | 0:20 | TBD | Presentación, nombres, enunciado del proyecto ("Build an ETL pipeline"). |
| 2 | WHY? | 0:40 | TBD | Los datos de la OMS son conteos por país. Un conteo sin población no dice si un país está peor o solo es más grande. Necesitamos un denominador. |
| 3 | WHAT WE BUILT | 0:40 | TBD | Pipeline de dos fuentes a PostgreSQL, capas bronze/silver/gold, dashboard y API de solo lectura. Todo con `docker compose up`. |
| 4 | SOURCES | 0:40 | TBD | Dos fuentes: GHO (18 indicadores, 234 países) y World Bank (población). La población es el denominador de las tasas por 100.000. |
| 5 | POPULATION COVERAGE | 0:50 | TBD | Gráfico: 216 de 234 códigos tienen población. Los 18 sin match quedan vacíos, no en cero. Es una limitación que mostramos, no la escondemos. |
| 6 | PIPELINE | 1:00 | TBD | Recorrer las cinco tarjetas de izquierda a derecha. Remarcar que el filtro de registros malos ocurre en transform y se loguea. |
| 7 | HOW IT RUNS: DOCKER COMPOSE | 0:50 | TBD | Cuatro servicios. Postgres tiene volumen propio. El etl repite cada `ETL_INTERVAL_HOURS` horas. |
| 8 | GOLD: ROWS WITH A POPULATION DENOMINATOR | 0:50 | TBD | 54.312 de 54.782 filas tienen población (99,1%). Las 470 restantes son los 18 códigos sin match. |
| 9 | WHY KEEP THE RAW LAYER | 0:50 | TBD | Si hay un bug en transform, se corrige el código y se reconstruye desde bronze sin llamar a la API otra vez. Es lo que hace el pipeline reproducible. |
| 10 | WORKED EXAMPLE: BRAZIL, MALARIA, 2020 | 1:00 | TBD | Seguir un dato: 143.395 casos en bronze → silver → población 208,7 M → 68,7 por 100.000 en el dashboard. Un solo join en la vista gold. |
| 11 | RELIABILITY | 0:50 | TBD | Reintentos con espera, un indicador que falla no para el resto, migraciones con bloqueo, rechazo de BD más nueva que el código. |
| 12 | DASHBOARD | 0:50 | TBD | Tres paneles, cada uno responde a una pregunta del README. Pasar a la demo. |
| 13 | QUERY API | 0:40 | TBD | Endpoints de solo lectura. Grafana entra con un rol de solo lectura (`grafana_ro`). |
| 14 | QUALITY CHECKS | 0:40 | TBD | 99 tests, ruff, ty. La guarda de nombre de BD de test (`_test`) evita borrar datos reales. |
| 15 | LIMITATIONS | 1:00 | TBD | Ser honestos: 18 países sin población; tasas solo para indicadores de conteo; un solo equipo y bucle interno sin orquestador; sin GDPR porque no hay datos personales. |
| 16 | NEXT STEPS | 0:30 | TBD | Mapa mundial; orquestador (Airflow o Prefect) si hace falta reintentos entre equipos. |
| 17 | DELIVERED VERSION | 0:30 | TBD | Tag v1.1, informe en `report/`, cómo reproducir en tres comandos. |
| 18 | REFERENCES | 0:15 | TBD | Fuentes: WHO GHO, World Bank, Databricks (medallion), PostgreSQL, Grafana. |
| 19 | THANK YOU | 0:10 | TBD | Cierre y preguntas. |
| 20–22 | BACKUP | — | — | No se presentan; sirven para preguntas (migraciones, cobertura de población). |

### Demo (2 min, tras la slide 12)

1. Mostrar el dashboard con un indicador (por ejemplo malaria). Elegir un país y un año concretos.
2. Cambiar el indicador y mostrar la tabla "Observations" con el valor de origen.
3. Si hay tiempo: `docker compose ps` en el terminal para mostrar los servicios.
4. Plan B si la demo falla: captura `report/figures/dashboard_per100k.png` (slide 12).

### Preguntas probables y respuesta corta

- **¿Por qué PostgreSQL y no MongoDB?** Los datos son tablas de país, año e indicador con claves claras, y las preguntas son agregados y joins. Con esquema fijo, las restricciones de clave evitan duplicados.
- **¿Qué pasa si la API de la OMS cambia?** Bronze guarda las respuestas crudas, así que se puede reconstruir sin volver a llamar a la API (`--from-bronze`). El cambio de esquema se hace con una migración nueva.
- **¿Hay datos personales?** No. Son estadísticas agregadas por país y año. No aplica GDPR, pero el pipeline no almacena identificadores de personas.
- **¿Por qué hay 18 países sin población?** Sus códigos de GHO no coinciden con los de World Bank (territorios, regiones especiales o códigos propios de la OMS). Lista completa en la slide 22.
- **¿Qué mejorarías?** Mapa mundial, orquestador, y un paso de deduplicación explícito en transform.

---

## 3. Notas de la última revisión (16 dic 2026)

- La presentación se generó con un script de python-pptx sobre la plantilla. El script está en el scratchpad de la sesión (`build_pptx.py`), no en el repo. Si hace falta regenerarla, habría que copiarlo al repo o editar el pptx a mano.
- Rama de la presentación: `docs/presentation-pptx`, PR #53 hacia `dev` (sin mergear).
