"""python -m pytest pipeline -q  (sin red: las extracciones se simulan)"""
import json
from datetime import date

import pandas as pd
import pytest

import pipeline as pl


@pytest.fixture
def datos(tmp_path, monkeypatch):
    for nombre in ("BRONZE", "SILVER", "GOLD"):
        monkeypatch.setattr(pl, nombre, tmp_path / nombre.lower())
    return tmp_path


def respuesta_banxico(clave, filas):
    return {"idSerie": clave, "titulo": clave, "datos": [{"fecha": f, "dato": d} for f, d in filas]}


def test_numero_formatos_banxico():
    assert pl.numero("24,919,257.4") == 24919257.4
    assert pl.numero("N/E") is None
    assert pl.numero("8.3614") == 8.3614


def test_silver_se_queda_con_la_cifra_revisada(datos):
    carpeta = pl.BRONZE / "banxico" / "SP1"
    carpeta.mkdir(parents=True)
    vieja = respuesta_banxico("SP1", [("01/01/2025", "100.0"), ("01/02/2025", "N/E")])
    nueva = respuesta_banxico("SP1", [("01/01/2025", "100.5"), ("01/02/2025", "101.0")])
    (carpeta / "2025-03-01.json").write_text(json.dumps({"bmx": {"series": [vieja]}}))
    (carpeta / "2025-04-01.json").write_text(json.dumps({"bmx": {"series": [nueva]}}))
    silver = pl.construir_silver("inpc")
    assert silver["valor"].tolist() == [100.5, 101.0]
    assert silver["fecha"].is_unique


def escribir_silver(serie, fechas, valor):
    pl.SILVER.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fecha": pd.to_datetime(fechas), "valor": valor,
                  "cargado": pd.Timestamp("2025-07-01")}).to_parquet(pl.SILVER / f"{serie}.parquet")


def test_gold_descarta_trimestres_incompletos(datos):
    escribir_silver("vivienda_nominal", ["2025-01-01", "2025-04-01"], 200.0)
    escribir_silver("pib_real", ["2025-01-01", "2025-04-01"], 2.5e7)
    escribir_silver("inpc", ["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01", "2025-05-01"], 140.0)
    escribir_silver("tiie28", pd.date_range("2025-01-01", "2025-06-30", freq="B"), 9.5)
    gold = pl.construir_gold()
    # T2 queda fuera: el INPC solo tiene abril y mayo
    assert list(gold.index) == [pd.Timestamp("2025-01-01")]
    assert gold.loc["2025-01-01", "inpc"] == 140.0


def test_extraccion_incremental_pide_desde_la_ultima_fecha_con_traslape(datos, monkeypatch):
    escribir_silver("vivienda_nominal", ["2024-10-01"], 270.0)
    for s in ("inpc", "pib_real", "tiie28"):
        escribir_silver(s, ["2025-05-01"], 1.0)
    pedidos = {}
    monkeypatch.setattr(pl, "extraer_fred", lambda clave, desde: pedidos.setdefault("fred", desde) and "fecha,valor\n")

    def banxico_falso(claves, desde, hasta, token):
        pedidos["banxico"] = desde
        return json.dumps({"bmx": {"series": [respuesta_banxico(c, [("01/06/2025", "1")]) for c in claves]}})

    monkeypatch.setattr(pl, "extraer_banxico", banxico_falso)
    monkeypatch.setenv("BANXICO_TOKEN", "x")
    pl.extraer(date(2025, 7, 1))
    assert pedidos["fred"] == date(2024, 10, 1) - pl.TRASLAPE
    assert pedidos["banxico"] == date(2025, 5, 1) - pl.TRASLAPE
    assert sorted(p.parent.name for p in (pl.BRONZE / "banxico").rglob("*.json")) == ["SF43783", "SP1", "SR17575"]
