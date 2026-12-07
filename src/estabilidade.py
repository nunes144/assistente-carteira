"""Fase 3: o risco estimado é estável? Covariância amostral x Ledoit-Wolf.

Problema: a matriz de covariância S estimada com um ano de dados tem ruído. Com 12 ações, são 78
números (12 variâncias + 66 covariâncias) estimados com 252 dias; parte do que parece "padrão" é acaso.
O otimizador aproveita justamente esse acaso, e os pesos pulam de um mês para o outro.

Correção de Ledoit-Wolf: S_LW = (1 - d) x S_amostral + d x Alvo, onde o Alvo é uma matriz simples
(todas as ações com a variância média e correlação zero) e d (entre 0 e 1) é escolhido pela fórmula de
Ledoit e Wolf para minimizar o erro esperado. Em vez de confiar 100% nos dados, "encolhe" a estimativa na
direção de algo simples e estável.

O experimento, no fim de cada mês desde o início do backtest (usando só o último ano até aquela data):
  1. calcula a carteira de menor risco com S amostral e com S de Ledoit-Wolf;
  2. mede quanto os pesos mudaram em relação ao mês anterior (giro: metade da soma das mudanças;
     0% = nada mudou, 100% = trocou a carteira inteira);
  3. mede a volatilidade que a carteira teve de fato no mês SEGUINTE (fora da amostra) e compara com a
     prevista. Uma boa estimativa de risco gera carteiras que oscilam menos depois, e não só no papel.
Faz o mesmo para a carteira de melhor risco/retorno, que também depende do retorno esperado (mu).

Lê: config/escopo.json e data/retornos.csv. Grava: outputs/estabilidade.csv. Não usa IA.

Uso:
    python src/estabilidade.py
"""
import json
import os

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from fronteira import DIAS_UTEIS_ANO, otimizar

PARTIDAS_ALEATORIAS = 2


def covariancias(janela):
    """S amostral e S de Ledoit-Wolf (anualizadas) e o coeficiente de encolhimento d."""
    amostral = janela.cov().values * DIAS_UTEIS_ANO
    modelo = LedoitWolf().fit(janela.values)
    return amostral, modelo.covariance_ * DIAS_UTEIS_ANO, modelo.shrinkage_


def giro(atual, anterior):
    return np.nan if anterior is None else float(np.abs(atual - anterior).sum() / 2)


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    regras = escopo["regras"]
    acoes = [a["codigo"] for a in escopo["acoes"]]
    n, limites = len(acoes), (regras["peso_minimo"], regras["peso_maximo"])
    tamanho = regras["janela_estimativa_dias_uteis"]
    retornos = pd.read_csv("data/retornos.csv", index_col=0, parse_dates=True)

    fins_de_mes = retornos.groupby(retornos.index.to_period("M")).apply(lambda g: g.index[-1])
    fins_de_mes = [d for d in fins_de_mes if d >= pd.Timestamp(escopo["periodo"]["inicio_backtest"])]
    rng = np.random.default_rng(0)
    partidas = [np.full(n, 1 / n)] + [rng.dirichlet(np.ones(n)) for _ in range(PARTIDAS_ALEATORIAS)]

    linhas, anteriores = [], {}
    for i, data in enumerate(fins_de_mes[:-1]):
        posicao = retornos.index.get_loc(data)
        if posicao + 1 < tamanho:
            continue
        janela = retornos.iloc[posicao + 1 - tamanho: posicao + 1]
        proximo_mes = retornos.loc[(retornos.index > data) & (retornos.index <= fins_de_mes[i + 1]), acoes]
        mu = janela[acoes].mean().values * DIAS_UTEIS_ANO
        rf = janela["CDI"].mean() * DIAS_UTEIS_ANO
        amostral, lw, d = covariancias(janela[acoes])
        linha = {"data": data.date(), "encolhimento_d": d}
        for nome_S, S in (("amostral", amostral), ("ledoit_wolf", lw)):
            carteiras = {
                "menor_risco": otimizar(lambda w, S=S: w @ S @ w, n, limites),
                "melhor_risco_retorno": otimizar(lambda w, S=S: -(w @ mu - rf) / np.sqrt(w @ S @ w),
                                                 n, limites, partidas=partidas),
            }
            for nome_c, w in carteiras.items():
                chave = f"{nome_c}_{nome_S}"
                linha[f"giro_{chave}"] = giro(w, anteriores.get(chave))
                linha[f"vol_prevista_{chave}"] = float(np.sqrt(w @ S @ w))
                linha[f"vol_realizada_{chave}"] = float((proximo_mes.values @ w).std() * np.sqrt(DIAS_UTEIS_ANO))
                linha[f"acoes_{chave}"] = int((w > 0.005).sum())
                anteriores[chave] = w
        linhas.append(linha)
        if (i + 1) % 24 == 0:
            print(f"  ... {data.date()}")

    tabela = pd.DataFrame(linhas).set_index("data")
    os.makedirs("outputs", exist_ok=True)
    tabela.to_csv("outputs/estabilidade.csv")

    print(f"\n{len(tabela)} meses, de {tabela.index[0]} a {tabela.index[-1]} (janela de {tamanho} pregões)")
    print(f"Encolhimento de Ledoit-Wolf (d): média {tabela['encolhimento_d'].mean():.2f}, "
          f"de {tabela['encolhimento_d'].min():.2f} a {tabela['encolhimento_d'].max():.2f}\n")
    print(f"{'Carteira':<22}{'Covariância':<13}{'Giro médio':>11}{'Vol. prevista':>15}"
          f"{'Vol. realizada':>16}{'Ações usadas':>14}")
    for nome_c, titulo in (("menor_risco", "Menor risco"), ("melhor_risco_retorno", "Melhor risco/ret.")):
        for nome_S, titulo_S in (("amostral", "amostral"), ("ledoit_wolf", "Ledoit-Wolf")):
            chave = f"{nome_c}_{nome_S}"
            print(f"{titulo:<22}{titulo_S:<13}{tabela[f'giro_{chave}'].mean():>11.1%}"
                  f"{tabela[f'vol_prevista_{chave}'].mean():>15.1%}{tabela[f'vol_realizada_{chave}'].mean():>16.1%}"
                  f"{tabela[f'acoes_{chave}'].mean():>14.1f}")
    print("\nGiro: quanto da carteira muda por mês. Vol. realizada: a do mês seguinte, que a carteira não conhecia.")
    print("Tabela mês a mês em outputs/estabilidade.csv")


if __name__ == "__main__":
    main()