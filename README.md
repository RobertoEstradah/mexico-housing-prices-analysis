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
| ![Correlación en niveles y en crecimiento](figures/02_correlacion_niveles_vs_crecimiento.png) | ![Crecimiento real de la vivienda y TIIE](figures/03_vivienda_real_vs_tiie.png) |

Las conclusiones completas, con las limitaciones y lo que faltaría para explicar los precios (crédito hipotecario, costos de construcción, oferta), están al final de [`02_analisis.ipynb`](notebooks/02_analisis.ipynb).

## Datos

| Archivo (`data/raw/`) | Serie | Fuente | Frecuencia |
|---|---|---|---|
| `precio_vivienda_bis.csv` | `QMXN628BIS`: Residential Property Prices for Mexico (nominal, 2010 = 100) | [FRED](https://fred.stlouisfed.org/series/QMXN628BIS), datos del BIS | Trimestral |
| `inpc_banxico.csv` | `SP1`: INPC, índice general | [Banxico SIE](https://www.banxico.org.mx/SieInternet/) | Mensual |
| `pib_banxico.csv` | `SR17575`: PIB a precios de 2018 (se usa la primera columna) | Banxico SIE | Trimestral |
| `tasas_banxico.csv` | `SF43783`: TIIE a 28 días (se usa una de las 7 columnas) | Banxico SIE | Diaria |

Exportados del SIE el 05/07/2025, sin modificar. Los CSV de Banxico tienen 18 líneas de metadatos, codificación `latin1` y `N/E` para valores faltantes.

> Atribución que pide el BIS: *BIS Residential Property Price database*, fuentes nacionales, [bis.org/statistics/pp.htm](https://www.bis.org/statistics/pp.htm).

## Método

- [`01_limpieza.ipynb`](notebooks/01_limpieza.ipynb): lee las exportaciones crudas, pasa INPC y TIIE a promedio trimestral, une las cuatro series y valida (sin nulos, sin trimestres faltantes, rangos plausibles). Salida: `data/processed/indicadores_trimestrales.csv` (68 trimestres).
- [`02_analisis.ipynb`](notebooks/02_analisis.ipynb): deflacta el precio con el INPC, compara correlaciones en niveles y en crecimiento anual, revisa rezagos de 0 a 8 trimestres y ajusta una regresión OLS con errores Newey-West.

La versión anterior de este análisis usaba la TIIE a 182 días, que solo existe desde 2011 (83 % de `N/E`). Se cambió a la TIIE a 28 días, cuyos `N/E` son solo fines de semana y festivos.

## Cómo correrlo

```bash
pip install -r requirements.txt
jupyter nbconvert --to notebook --execute --inplace notebooks/01_limpieza.ipynb notebooks/02_analisis.ipynb
```

Las rutas son relativas a `notebooks/`. Las gráficas se escriben en `figures/`.

---

Roberto Estrada · [Portafolio](https://robertoestradah.github.io/Portafolio/) · [GitHub](https://github.com/RobertoEstradah)
