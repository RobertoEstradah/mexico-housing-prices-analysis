# Precio de la vivienda en México frente a inflación, PIB y tasas de interés

¿La vivienda en México se encareció de verdad o solo siguió a la inflación? ¿Responde al PIB o a la tasa de interés?
Análisis trimestral 2008–2024 con datos oficiales de Banco de México y el índice de precios de vivienda del BIS.

![Precio de la vivienda frente a inflación y PIB](figures/01_vivienda_real_vs_indicadores.png)

## Hallazgos

1. **La vivienda subió 47 % en términos reales** (207 % nominal contra 109 % de inflación) entre 2008 T1 y 2024 T4. El PIB real creció 29 %.
2. **El aumento real empezó en 2015.** De 2008 a 2014 el precio real estuvo plano; desde 2015 sube cada año.
3. **La correlación de 0.99 entre vivienda e inflación es espuria**: sale de que ambas series tienen tendencia. En tasas de crecimiento anual es −0.25.
4. **El PIB y la TIIE no explican el crecimiento real trimestral** (R² = 0.08, coeficientes no significativos con errores HAC). En 2023–2024 la TIIE pasó de 10 % y el precio real siguió creciendo 4–5 % anual.

| | |
|---|---|
| ![Correlación en niveles y en crecimiento anual](figures/02_correlacion_niveles_vs_crecimiento.png) | ![Crecimiento real de la vivienda y TIIE](figures/03_vivienda_real_vs_tiie.png) |

Las conclusiones completas, con las limitaciones y lo que faltaría para explicar los precios (crédito hipotecario, costos de construcción, oferta), están al final de [`analisis.ipynb`](notebooks/analisis.ipynb). El análisis usa 2008 T1 a 2024 T4; el pipeline sigue agregando trimestres.

## Pipeline de datos

```mermaid
flowchart LR
    A[API Banxico SIE<br/>INPC · PIB · TIIE 28] --> B
    F[FRED<br/>precio de vivienda BIS] --> B
    B[bronze<br/>respuesta tal como llegó] --> S[silver<br/>una fila por fecha, Parquet]
    S --> G[gold<br/>tabla trimestral, DuckDB]
    G --> Q{pruebas de calidad}
    Q --> N[notebook de análisis]
```

[`pipeline/pipeline.py`](pipeline/pipeline.py) corre el día 5 de cada mes en [GitHub Actions](.github/workflows/actualizar-datos.yml) y hace commit de los datos nuevos.

| Capa | Ruta | Qué guarda |
|---|---|---|
| bronze | `data/bronze/<fuente>/<clave>/<fecha>.<ext>` | Cada respuesta de la API sin tocar, con la fecha de descarga en el nombre. Nunca se edita, así que todo lo demás se puede reconstruir (`--sin-red`). |
| silver | `data/silver/<serie>.parquet` | `fecha`, `valor`, `cargado`. Si una fecha llega en varias descargas gana la más reciente: así entran las revisiones de cifras. |
| gold | `data/gold/indicadores_trimestrales.{csv,parquet}` | Una fila por trimestre con las 4 series. Se arma con SQL en DuckDB y solo incluye trimestres completos (3 meses de INPC, TIIE hasta el cierre). |

- **Carga incremental:** cada serie se pide desde su último dato menos 400 días; el traslape recoge revisiones. Correr dos veces el mismo día no duplica nada.
- **Calidad:** errores que detienen el pipeline (fechas duplicadas, valores fuera de rango, nulos o trimestres faltantes en gold) y avisos cuando una serie lleva más días de lo normal sin dato nuevo.
- **Pruebas:** [`pipeline/test_pipeline.py`](pipeline/test_pipeline.py) simula las APIs y revisa el formato de números de Banxico, las revisiones, los trimestres incompletos y el cálculo incremental.
- **Primera carga:** las exportaciones manuales del SIE del 05/07/2025 están en bronze como `*_exportacion.csv`; el pipeline las lee igual que las respuestas de la API.

## Datos

| Serie | Qué es | Fuente | Frecuencia |
|---|---|---|---|
| `QMXN628BIS` | Residential Property Prices for Mexico (nominal, 2010 = 100) | [FRED](https://fred.stlouisfed.org/series/QMXN628BIS), datos del BIS | Trimestral |
| `SP1` | INPC, índice general | [Banxico SIE](https://www.banxico.org.mx/SieAPIRest/) | Mensual |
| `SR17575` | PIB a precios de 2018 | Banxico SIE | Trimestral |
| `SF43783` | TIIE a 28 días | Banxico SIE | Diaria |

La versión anterior de este análisis usaba la TIIE a 182 días, que solo existe desde 2011 (83 % de `N/E`). Se cambió a la TIIE a 28 días, cuyos `N/E` son solo fines de semana y festivos.

> Atribución que pide el BIS: *BIS Residential Property Price database*, fuentes nacionales, [bis.org/statistics/pp.htm](https://www.bis.org/statistics/pp.htm).

## Cómo correrlo

```bash
pip install -r requirements.txt
python -m pytest pipeline -q
python pipeline/pipeline.py              # descarga lo nuevo y reconstruye silver y gold
python pipeline/pipeline.py --sin-red    # solo reconstruye desde bronze
jupyter nbconvert --to notebook --execute --inplace notebooks/analisis.ipynb
```

Banxico pide un [token gratuito](https://www.banxico.org.mx/SieAPIRest/service/v1/token) en la variable `BANXICO_TOKEN` (en GitHub, como secreto del repo con ese nombre). Sin él, el pipeline actualiza solo FRED y avisa. FRED no pide clave.

---

Roberto Estrada · [Portafolio](https://robertoestradah.github.io/Portafolio/) · [GitHub](https://github.com/RobertoEstradah)
