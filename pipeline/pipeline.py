"""Pipeline de indicadores: Banxico SIE + FRED -> bronze -> silver -> gold.

    python pipeline/pipeline.py            # extrae lo nuevo y reconstruye silver y gold
    python pipeline/pipeline.py --sin-red  # solo reconstruye desde bronze

bronze  data/bronze/<fuente>/<clave>/<fecha>.<ext>  respuesta tal como llegó (nunca se edita)
silver  data/silver/<serie>.parquet                 fecha, valor, cargado: una fila por fecha
gold    data/gold/indicadores_trimestrales.*        una fila por trimestre completo, sin nulos

Banxico pide un token gratuito en la variable BANXICO_TOKEN; sin él se omite su extracción
y se usa lo que ya hay en bronze. FRED no pide clave.
"""
import argparse
import io
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import requests

RAIZ = Path(__file__).resolve().parent.parent
DATA = RAIZ / "data"
BRONZE, SILVER, GOLD = DATA / "bronze", DATA / "silver", DATA / "gold"

# serie -> (fuente, clave, frecuencia, rango válido, días máximos sin dato nuevo)
SERIES = {
    "vivienda_nominal": ("fred", "QMXN628BIS", "trimestral", (10, 1000), 300),
    "inpc": ("banxico", "SP1", "mensual", (1, 1000), 75),
    "pib_real": ("banxico", "SR17575", "trimestral", (1e6, 1e8), 200),
    "tiie28": ("banxico", "SF43783", "diaria", (0, 30), 10),
}
INICIO = date(2005, 1, 1)
TRASLAPE = timedelta(days=400)  # se vuelve a pedir el último año: las fuentes revisan cifras


# ---------- extracción (bronze) ----------

def extraer_banxico(claves, desde, hasta, token):
    url = (f"https://www.banxico.org.mx/SieAPIRest/service/v1/series/{','.join(claves)}"
           f"/datos/{desde:%Y-%m-%d}/{hasta:%Y-%m-%d}")
    r = requests.get(url, headers={"Bmx-Token": token}, timeout=60)
    r.raise_for_status()
    return r.text


def extraer_fred(clave, desde):
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                     params={"id": clave, "cosd": f"{desde:%Y-%m-%d}"}, timeout=60)
    r.raise_for_status()
    return r.text


def guardar_bronze(fuente, clave, texto, ext, hoy):
    ruta = BRONZE / fuente / clave / f"{hoy:%Y-%m-%d}.{ext}"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if not ruta.exists():  # bronze no se sobrescribe: una segunda corrida el mismo día conserva la primera
        ruta.write_text(texto, encoding="utf-8")
    return ruta


def ultima_fecha(serie):
    ruta = SILVER / f"{serie}.parquet"
    return pd.read_parquet(ruta)["fecha"].max().date() if ruta.exists() else None


def desde_para(serie):
    ultima = ultima_fecha(serie)
    return max(INICIO, ultima - TRASLAPE) if ultima else INICIO


def extraer(hoy):
    for serie, (fuente, clave, *_ ) in SERIES.items():
        if fuente == "fred":
            ruta = guardar_bronze(fuente, clave, extraer_fred(clave, desde_para(serie)), "csv", hoy)
            print(f"bronze  {ruta.relative_to(BRONZE.parent).as_posix()}")
    token = os.environ.get("BANXICO_TOKEN")
    if not token:
        print("AVISO  sin BANXICO_TOKEN: se omite la extracción de Banxico y se usa lo que hay en bronze")
        return
    banxico = {s: c for s, (f, c, *_) in SERIES.items() if f == "banxico"}
    desde = min(desde_para(s) for s in banxico)
    texto = extraer_banxico(list(banxico.values()), desde, hoy, token)
    for serie_api in json.loads(texto)["bmx"]["series"]:
        # un archivo por serie para que cada carpeta de bronze tenga una sola clave
        uno = json.dumps({"bmx": {"series": [serie_api]}}, ensure_ascii=False)
        ruta = guardar_bronze("banxico", serie_api["idSerie"], uno, "json", hoy)
        print(f"bronze  {ruta.relative_to(BRONZE.parent).as_posix()}")


# ---------- parseo (bronze -> silver) ----------

def numero(texto):
    texto = str(texto).replace(",", "").strip()
    return None if texto in ("N/E", "", ".") else float(texto)


def leer_bronze(ruta, clave):
    """Devuelve fecha/valor de un archivo de bronze en cualquiera de sus tres formatos."""
    if ruta.suffix == ".json":  # API de Banxico
        datos = json.loads(ruta.read_text(encoding="utf-8"))["bmx"]["series"][0]["datos"]
        df = pd.DataFrame(datos).rename(columns={"dato": "valor"})
        df["fecha"] = pd.to_datetime(df["fecha"], format="%d/%m/%Y")
    elif ruta.name.endswith("_exportacion.csv"):  # exportación manual del SIE: 18 líneas de metadatos
        df = pd.read_csv(ruta, encoding="latin1", skiprows=18, dtype=str, usecols=["Fecha", clave])
        df.columns = ["fecha", "valor"]
        df["fecha"] = pd.to_datetime(df["fecha"], format="%d/%m/%Y")
    else:  # CSV de FRED
        df = pd.read_csv(ruta, dtype=str)
        df.columns = ["fecha", "valor"]
        df["fecha"] = pd.to_datetime(df["fecha"], format="%Y-%m-%d")
    df["valor"] = df["valor"].map(numero)
    df["cargado"] = pd.Timestamp(ruta.name[:10])
    return df[["fecha", "valor", "cargado"]].dropna()


def construir_silver(serie):
    fuente, clave, *_ = SERIES[serie]
    archivos = sorted((BRONZE / fuente / clave).glob("*"))
    if not archivos:
        raise FileNotFoundError(f"no hay bronze para {serie} ({fuente}/{clave})")
    todo = pd.concat([leer_bronze(a, clave) for a in archivos])
    # si una fecha aparece en varias cargas gana la más reciente (cifra revisada)
    silver = todo.sort_values(["fecha", "cargado"]).drop_duplicates("fecha", keep="last")
    silver = silver[silver["fecha"] >= pd.Timestamp(INICIO)].reset_index(drop=True)
    SILVER.mkdir(parents=True, exist_ok=True)
    silver.to_parquet(SILVER / f"{serie}.parquet", index=False)
    return silver


# ---------- gold ----------

SQL_GOLD = """
WITH obs AS (
    {uniones}
),
trimestral AS (
    SELECT serie, date_trunc('quarter', fecha) AS trimestre, avg(valor) AS valor,
           count(*) AS n, max(fecha) AS ultima
    FROM obs GROUP BY ALL
),
completos AS (  -- un trimestre cuenta solo si la serie ya lo cubrió entero
    SELECT t.* FROM trimestral t
    JOIN (SELECT serie, max(fecha) AS fin FROM obs GROUP BY serie) f USING (serie)
    WHERE (t.serie IN ({mensuales}) AND t.n = 3)
       OR (t.serie IN ({diarias}) AND f.fin >= t.trimestre + INTERVAL 3 MONTH - INTERVAL 7 DAY)
       OR t.serie IN ({trimestrales})
)
PIVOT completos ON serie IN ({todas}) USING first(valor) GROUP BY trimestre
"""


def construir_gold():
    lista = lambda frec: ", ".join(f"'{s}'" for s, v in SERIES.items() if v[2] == frec) or "NULL"
    uniones = "\n    UNION ALL ".join(
        f"SELECT '{s}' AS serie, CAST(fecha AS DATE) AS fecha, valor FROM read_parquet('{(SILVER / f'{s}.parquet').as_posix()}')"
        for s in SERIES)
    sql = SQL_GOLD.format(uniones=uniones, mensuales=lista("mensual"), diarias=lista("diaria"),
                          trimestrales=lista("trimestral"), todas=", ".join(f"'{s}'" for s in SERIES))
    gold = duckdb.sql(sql).df().dropna().sort_values("trimestre").set_index("trimestre")
    gold.index = pd.to_datetime(gold.index)
    gold = gold[list(SERIES)]
    GOLD.mkdir(parents=True, exist_ok=True)
    gold.to_parquet(GOLD / "indicadores_trimestrales.parquet")
    gold.round(4).to_csv(GOLD / "indicadores_trimestrales.csv")
    return gold


# ---------- calidad ----------

def revisar(silver, gold, hoy):
    """Errores detienen el pipeline; avisos (series que no se actualizan) solo se reportan."""
    errores, avisos = [], []
    for serie, df in silver.items():
        _, _, _, (lo, hi), max_dias = SERIES[serie]
        if not df["fecha"].is_unique:
            errores.append(f"{serie}: fechas duplicadas")
        fuera = df[~df["valor"].between(lo, hi)]
        if len(fuera):
            errores.append(f"{serie}: {len(fuera)} valores fuera de [{lo}, {hi}]")
        dias = (pd.Timestamp(hoy) - df["fecha"].max()).days
        if dias > max_dias:
            avisos.append(f"{serie}: último dato {df['fecha'].max():%Y-%m-%d}, hace {dias} días (máx. {max_dias})")
    if gold.isna().any().any():
        errores.append("gold: hay nulos")
    saltos = gold.index.to_series().diff().dropna().dt.days
    if not saltos.between(89, 92).all():
        errores.append("gold: faltan trimestres intermedios")
    if len(gold) < 60:
        errores.append(f"gold: solo {len(gold)} trimestres")
    return errores, avisos


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sin-red", action="store_true", help="no extraer; reconstruir desde bronze")
    args = p.parse_args(argv)
    hoy = date.today()
    if not args.sin_red:
        extraer(hoy)
    silver = {s: construir_silver(s) for s in SERIES}
    for s, df in silver.items():
        print(f"silver  {s:17} {len(df):5} filas  {df['fecha'].min():%Y-%m} a {df['fecha'].max():%Y-%m}")
    gold = construir_gold()
    print(f"gold    {len(gold)} trimestres  {gold.index.min():%Y-%m} a {gold.index.max():%Y-%m}")
    errores, avisos = revisar(silver, gold, hoy)
    for a in avisos:
        print(f"AVISO  {a}")
    for e in errores:
        print(f"ERROR  {e}")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
