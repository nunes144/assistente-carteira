"""Investiga os dias em que o Yahoo e a B3 não batem: de onde veio o preço do Yahoo?

Para cada dia com diferença acima da tolerância, compara o fechamento do Yahoo com vários preços
oficiais da B3 naquele dia (abertura, máximo, mínimo, médio, fechamento) e com o fechamento do dia
anterior e do seguinte. Diz qual deles está mais perto: isso revela a causa (data trocada, preço médio
no lugar do fechamento, etc.). Usa os arquivos já baixados em data/b3/ (rode antes conferir_b3.py).

Uso:
    python src/investigar_b3.py <ano> [ação ...]
    ex.: python src/investigar_b3.py 2015 RENT3 PETR4
"""
import io
import json
import sys
import zipfile
from collections import Counter

import pandas as pd

from conferir_b3 import MERCADO_A_VISTA, PASTA_B3, TOLERANCIA, fator_desdobramentos

CAMPOS = {"abertura": (56, 69), "maximo": (69, 82), "minimo": (82, 95), "medio": (95, 108),
          "fechamento": (108, 121)}


def ler_precos(ano, codigos):
    """Todos os preços do dia (abertura, máximo, mínimo, médio, fechamento) dos códigos pedidos."""
    linhas = []
    with zipfile.ZipFile(f"{PASTA_B3}/COTAHIST_A{ano}.ZIP") as pacote:
        with pacote.open(pacote.namelist()[0]) as bruto:
            for linha in io.TextIOWrapper(bruto, encoding="latin-1"):
                if linha[0:2] == "01" and linha[24:27] == MERCADO_A_VISTA and linha[12:24].strip() in codigos:
                    registro = {"data": pd.Timestamp(linha[2:10]), "codigo": linha[12:24].strip()}
                    registro.update({nome: int(linha[a:b]) / 100 for nome, (a, b) in CAMPOS.items()})
                    linhas.append(registro)
    return pd.DataFrame(linhas)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Uso: python src/investigar_b3.py <ano> [ação ...]")
    ano = int(sys.argv[1])
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    acoes = sys.argv[2:] or [a["codigo"] for a in escopo["acoes"]]
    antigos = {o["codigo"]: a["codigo"] for a in escopo["acoes"] for o in a["codigos_antigos"]}
    yahoo = pd.read_csv("data/precos_fechamento.csv", index_col=0, parse_dates=True)
    proventos = pd.read_csv("data/proventos.csv")
    b3 = ler_precos(ano, set(acoes) | set(antigos))
    b3["codigo"] = b3["codigo"].replace(antigos)

    causas_gerais = Counter()
    for acao in acoes:
        dados = b3[b3["codigo"] == acao].drop(columns="codigo").set_index("data").sort_index()
        if dados.empty:
            continue
        dados = dados.div(fator_desdobramentos(proventos, acao, dados.index), axis=0)
        dados["dia_anterior"] = dados["fechamento"].shift(1)
        dados["dia_seguinte"] = dados["fechamento"].shift(-1)
        dados["yahoo"] = yahoo[acao].reindex(dados.index)
        dados = dados.dropna(subset=["yahoo"])
        ruins = dados[(dados["yahoo"] / dados["fechamento"] - 1).abs() > TOLERANCIA]
        if ruins.empty:
            continue
        candidatos = [c for c in dados.columns if c != "yahoo"]
        causas = Counter((ruins[candidatos].sub(ruins["yahoo"], axis=0).abs()).idxmin(axis=1))
        causas_gerais.update(causas)
        print(f"\n{acao} {ano}: {len(ruins)} dias diferentes. Preço da B3 mais parecido com o do Yahoo: "
              + ", ".join(f"{c} ({n})" for c, n in causas.most_common()))
        mostrar = ruins.assign(diferenca=ruins["yahoo"] / ruins["fechamento"] - 1).head(5)
        print(mostrar[["yahoo", "fechamento", "medio", "dia_anterior", "dia_seguinte", "diferenca"]]
              .round(4).to_string())
    print("\nResumo: preço da B3 mais parecido com o do Yahoo nos dias diferentes: "
          + ", ".join(f"{c} ({n})" for c, n in causas_gerais.most_common()))


if __name__ == "__main__":
    main()