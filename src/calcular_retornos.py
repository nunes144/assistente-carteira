"""Fase 1, etapa 4: calcula os retornos diários e mostra um primeiro retrato de cada ação.

Junta tudo numa tabela só, nos dias de pregão da B3:
  - as 12 ações (retorno total, com dividendos, a partir dos preços ajustados oficiais);
  - o Ibovespa;
  - o CDI acumulado entre um pregão e o seguinte (inclui os dias úteis sem pregão, quando houver).

Retorno do dia = preço de hoje / preço de ontem - 1. Essa tabela (data/retornos.csv) é a entrada
de todas as fases seguintes.

Também mostra, para cada ativo: retorno anual médio, volatilidade anual, índice de Sharpe, a pior queda
acumulada (drawdown) e o pior dia; e o CDI de cada ano, para conferir com os valores oficiais.
Não usa IA.

Uso:
    python src/calcular_retornos.py
"""
import os

import numpy as np
import pandas as pd

DIAS_UTEIS_ANO = 252
RETORNO_ABSURDO = 0.5   # retorno diário acima de 50% indica erro de dados


def indice_cdi(cdi, dias_pregao):
    """Índice acumulado do CDI em cada pregão. A taxa da data d rende de d até o dia útil seguinte,
    então o índice numa data inclui as taxas de todos os dias anteriores a ela."""
    indice = (1 + cdi).cumprod().shift(1).fillna(1.0)
    return indice.reindex(indice.index.union(dias_pregao)).ffill().loc[dias_pregao]


def resumo(retornos, cdi):
    """Estatísticas anuais de cada coluna."""
    anos = len(retornos) / DIAS_UTEIS_ANO
    linhas = []
    for nome in retornos.columns:
        r = retornos[nome]
        acumulado = (1 + r).cumprod()
        retorno_anual = acumulado.iloc[-1] ** (1 / anos) - 1
        volatilidade = r.std() * np.sqrt(DIAS_UTEIS_ANO)
        excesso = (r - cdi).mean() * DIAS_UTEIS_ANO
        sharpe = excesso / volatilidade if volatilidade > 1e-9 else np.nan
        drawdown = (acumulado / acumulado.cummax() - 1).min()
        linhas.append({"ativo": nome, "retorno_anual": retorno_anual, "volatilidade_anual": volatilidade,
                       "sharpe": sharpe, "pior_queda_acumulada": drawdown,
                       "pior_dia": r.min(), "data_pior_dia": r.idxmin().date()})
    return pd.DataFrame(linhas).set_index("ativo")


def main():
    precos = pd.read_csv("data/precos_ajustados_oficiais.csv", index_col=0, parse_dates=True)
    ibovespa = pd.read_csv("data/ibovespa.csv", index_col=0, parse_dates=True)["ibovespa"]
    cdi = pd.read_csv("data/cdi.csv", index_col=0, parse_dates=True)["cdi"]
    dias = precos.index

    tabela = precos.copy()
    tabela["IBOV"] = ibovespa.reindex(dias).ffill()
    tabela["CDI"] = indice_cdi(cdi, dias)
    retornos = tabela.pct_change().iloc[1:]

    # Conferências
    vazios = retornos.isna().sum()
    absurdos = (retornos.abs() > RETORNO_ABSURDO).sum()
    sem_ibov = int(ibovespa.reindex(dias).isna().sum())
    print(f"Retornos de {retornos.index[0].date()} a {retornos.index[-1].date()}: {len(retornos)} pregões, "
          f"{retornos.shape[1]} colunas")
    print(f"Retornos vazios: {int(vazios.sum())} | acima de {RETORNO_ABSURDO:.0%} num dia: {int(absurdos.sum())} | "
          f"pregões sem Ibovespa (preenchidos com o dia anterior): {sem_ibov}")

    print("\nCDI por ano (confira com o valor oficial do Banco Central):")
    por_ano = (1 + retornos["CDI"]).groupby(retornos.index.year).prod() - 1
    print("  " + " | ".join(f"{ano}: {valor:.2%}" for ano, valor in por_ano.items()))

    tabela_resumo = resumo(retornos, retornos["CDI"])
    print(f"\nRetrato de cada ativo ({retornos.index[0].year} a {retornos.index[-1].year}):")
    formatado = tabela_resumo.copy()
    for coluna in ["retorno_anual", "volatilidade_anual", "pior_queda_acumulada", "pior_dia"]:
        formatado[coluna] = formatado[coluna].map(lambda v: f"{v:.1%}")
    formatado["sharpe"] = formatado["sharpe"].map(lambda v: "—" if pd.isna(v) else f"{v:.2f}")
    print(formatado.to_string())

    acoes = [c for c in retornos.columns if c not in ("IBOV", "CDI")]
    correlacao = retornos[acoes].corr()
    media = correlacao.values[np.triu_indices(len(acoes), 1)].mean()
    print(f"\nCorrelação média entre as ações: {media:.2f} (0 = sem relação; 1 = andam sempre juntas)")

    retornos.to_csv("data/retornos.csv", index_label="data")
    os.makedirs("outputs", exist_ok=True)
    tabela_resumo.to_csv("outputs/resumo_ativos.csv")
    correlacao.round(3).to_csv("outputs/correlacoes.csv")
    print("\nSalvo: data/retornos.csv, outputs/resumo_ativos.csv e outputs/correlacoes.csv")


if __name__ == "__main__":
    main()