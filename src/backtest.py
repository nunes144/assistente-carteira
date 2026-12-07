"""Fase 4: backtest. Como cada carteira teria se saído, usando em cada mês só o passado?

Funcionamento, no último pregão de cada mês desde o início do backtest:
  1. pega a janela dos últimos N pregões ATÉ aquela data (nada depois dela);
  2. calcula os pesos das carteiras (carteiras.py);
  3. "compra" os pesos no fechamento daquele dia, pagando o custo de operação sobre o que foi trocado;
  4. segura a carteira até o fim do mês seguinte, deixando os pesos variarem com os preços.
Comparações: Ibovespa (sem custos) e CDI. A carteira de pesos iguais também paga custos.

Teste de "não olhar o futuro": numa data do meio do período, embaralha todos os retornos DEPOIS dela e
confere que os pesos calculados naquela data não mudam. Se mudarem, o código está usando o futuro.

Medidas: retorno anual, volatilidade anual, Sharpe (sobre o CDI), pior queda acumulada, giro anual,
custo total; retorno ano a ano; e o desempenho em dois momentos difíceis (março de 2020 e outubro de 2026).

Lê: config/escopo.json e data/retornos.csv. Grava: outputs/backtest.json (para o painel), outputs/backtest.png,
outputs/backtest_anual.csv e outputs/backtest_pesos.csv. Não usa IA.

Uso:
    python src/backtest.py
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from carteiras import NOMES, calcular
from fronteira import DIAS_UTEIS_ANO

TITULOS = {"menor_risco": "Menor risco", "maior_retorno": "Maior retorno",
           "melhor_risco_retorno": "Melhor risco/ret.", "pesos_iguais": "Pesos iguais",
           "IBOV": "Ibovespa", "CDI": "CDI"}
CORES = {"menor_risco": "#2e7d32", "maior_retorno": "#c62828", "melhor_risco_retorno": "#f9a825",
         "pesos_iguais": "#555555", "IBOV": "#1f4e79", "CDI": "#999999"}
MOMENTOS = {"Março de 2020 (pandemia)": ("2020-03-01", "2020-03-31"),
            "Outubro de 2026 (eleição)": ("2026-10-01", "2026-10-31")}


def janela_ate(retornos, data, tamanho):
    """Os últimos 'tamanho' pregões até a data, inclusive. Nunca inclui nada depois dela."""
    passado = retornos.loc[:data]
    janela = passado.iloc[-tamanho:]
    assert janela.index.max() <= data
    return janela


def simular(retornos, acoes, pesos_por_data, custo):
    """Retornos diários de uma carteira rebalanceada nas datas dadas, com custos e pesos que variam no mês."""
    datas = sorted(pesos_por_data)
    resultado, w_atual, giro_total, custo_total = {}, np.zeros(len(acoes)), 0.0, 0.0
    r_acoes = retornos[acoes]
    for i, data in enumerate(datas):
        alvo = pesos_por_data[data]
        giro = np.abs(alvo - w_atual).sum()
        giro_total += giro / 2
        custo_total += giro * custo
        desconto = 1 - giro * custo            # custo cobrado sobre o valor da carteira no rebalanceamento
        w_atual = alvo.copy()
        fim = datas[i + 1] if i + 1 < len(datas) else r_acoes.index[-1]
        for dia, r in r_acoes.loc[(r_acoes.index > data) & (r_acoes.index <= fim)].iterrows():
            r = r.values
            rp = float(w_atual @ r)
            resultado[dia] = (1 + rp) * desconto - 1   # o custo entra no primeiro dia após a troca
            desconto = 1.0
            w_atual = w_atual * (1 + r) / (1 + rp)
    serie = pd.Series(resultado).sort_index()
    return serie, giro_total, custo_total


def medidas(r, cdi, anos):
    acumulado = (1 + r).cumprod()
    volatilidade = r.std() * np.sqrt(DIAS_UTEIS_ANO)
    return {"retorno_anual": acumulado.iloc[-1] ** (1 / anos) - 1, "volatilidade_anual": volatilidade,
            "sharpe": (r - cdi.reindex(r.index).fillna(0)).mean() * DIAS_UTEIS_ANO / volatilidade
            if volatilidade > 1e-9 else np.nan,
            "pior_queda": (acumulado / acumulado.cummax() - 1).min()}


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    regras = escopo["regras"]
    acoes = [a["codigo"] for a in escopo["acoes"]]
    tamanho, custo = regras["janela_estimativa_dias_uteis"], regras["custo_transacao"]
    retornos = pd.read_csv("data/retornos.csv", index_col=0, parse_dates=True)

    fins = retornos.groupby(retornos.index.to_period("M")).apply(lambda g: g.index[-1])
    inicio = pd.Timestamp(escopo["periodo"]["inicio_backtest"])
    datas = [d for d in fins if d >= inicio - pd.offsets.MonthEnd(1) and retornos.index.get_loc(d) + 1 >= tamanho]
    datas = [d for d in datas if d < retornos.index[-1]]
    print(f"Backtest: {len(datas)} rebalanceamentos, de {datas[0].date()} a {datas[-1].date()} | "
          f"estimador: {regras.get('estimador_covariancia', 'amostral')} | custo: {custo:.2%} por operação")

    # Pesos em cada data, usando só o passado
    pesos = {nome: {} for nome in NOMES}
    for i, data in enumerate(datas):
        calculados = calcular(janela_ate(retornos, data, tamanho), acoes, regras)
        for nome in NOMES:
            pesos[nome][data] = calculados[nome]
        if (i + 1) % 24 == 0:
            print(f"  ... {data.date()}")

    # Teste de não olhar o futuro
    data_teste = datas[len(datas) // 2]
    embaralhado = retornos.copy()
    depois = embaralhado.index > data_teste
    embaralhado.loc[depois] = embaralhado.loc[depois].sample(frac=1, random_state=1).values
    refeito = calcular(janela_ate(embaralhado, data_teste, tamanho), acoes, regras)
    futuro_ok = all(np.allclose(refeito[n], pesos[n][data_teste], atol=1e-8) for n in NOMES)
    print(f"Teste de não olhar o futuro ({data_teste.date()}): {'OK' if futuro_ok else 'FALHOU'}")

    # Simulação
    series, giros, custos = {}, {}, {}
    for nome in NOMES:
        series[nome], giros[nome], custos[nome] = simular(retornos, acoes, pesos[nome], custo)
    periodo = series["menor_risco"].index
    series["IBOV"] = retornos["IBOV"].reindex(periodo).fillna(0)
    series["CDI"] = retornos["CDI"].reindex(periodo).fillna(0)
    anos = len(periodo) / DIAS_UTEIS_ANO

    print(f"\nResultado de {periodo[0].date()} a {periodo[-1].date()} ({anos:.1f} anos):\n")
    print(f"{'':<19}{'Retorno a.a.':>13}{'Volatilidade':>14}{'Sharpe':>8}{'Pior queda':>12}{'Giro a.a.':>11}{'Custos':>8}")
    tabela = {}
    for nome, r in series.items():
        m = medidas(r, series["CDI"], anos)
        giro_anual = giros.get(nome, 0) / anos
        tabela[nome] = {**m, "giro_anual": giro_anual, "custo_total": custos.get(nome, 0)}
        sharpe = "—" if nome == "CDI" else f"{m['sharpe']:.2f}"
        giro = f"{giro_anual:.0%}" if nome in giros else "—"
        custo_txt = f"{custos[nome]:.1%}" if nome in custos else "—"
        print(f"{TITULOS[nome]:<19}{m['retorno_anual']:>13.1%}{m['volatilidade_anual']:>14.1%}{sharpe:>8}"
              f"{m['pior_queda']:>12.1%}{giro:>11}{custo_txt:>8}")

    anual = pd.DataFrame({TITULOS[n]: (1 + r).groupby(r.index.year).prod() - 1 for n, r in series.items()})
    print("\nRetorno ano a ano:")
    print((anual * 100).round(1).to_string())

    print("\nMomentos difíceis (retorno no mês):")
    for titulo, (de, ate) in MOMENTOS.items():
        if pd.Timestamp(de) > periodo[-1]:
            continue
        valores = {TITULOS[n]: (1 + r.loc[de:ate]).prod() - 1 for n, r in series.items()}
        print(f"  {titulo}: " + " | ".join(f"{k} {v:.1%}" for k, v in valores.items()))

    # Saídas
    os.makedirs("outputs", exist_ok=True)
    anual.to_csv("outputs/backtest_anual.csv")
    pd.concat({TITULOS[n]: pd.DataFrame(pesos[n], index=acoes).T for n in NOMES}, axis=1).round(4) \
        .to_csv("outputs/backtest_pesos.csv")
    acumulado = pd.DataFrame({n: (1 + r).cumprod() for n, r in series.items()})
    semanal = acumulado.resample("W-FRI").last()
    saida = {"periodo": {"inicio": str(periodo[0].date()), "fim": str(periodo[-1].date())},
             "regras": regras, "teste_nao_olhar_futuro": "OK" if futuro_ok else "FALHOU",
             "medidas": {n: {k: float(v) for k, v in m.items()} for n, m in tabela.items()},
             "anual": {str(ano): {n: float(v) for n, v in linha.items()} for ano, linha in anual.iterrows()},
             "acumulado_semanal": {"datas": [str(d.date()) for d in semanal.index],
                                   **{n: semanal[n].round(4).tolist() for n in semanal.columns}},
             "pesos_ultimo_mes": {n: dict(zip(acoes, pesos[n][datas[-1]].round(4))) for n in NOMES}}
    with open("outputs/backtest.json", "w", encoding="utf-8") as arquivo:
        json.dump(saida, arquivo, ensure_ascii=False, indent=2, default=float)

    fig, ax = plt.subplots(figsize=(10, 6))
    for nome in acumulado.columns:
        ax.plot(acumulado.index, acumulado[nome], color=CORES[nome], label=TITULOS[nome],
                linewidth=2.2 if nome in NOMES[:3] else 1.3)
    ax.set_yscale("log")
    ax.set_ylabel("Valor de R$ 1 investido (escala logarítmica)")
    ax.set_title(f"Backtest: {periodo[0].date()} a {periodo[-1].date()}")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig("outputs/backtest.png", dpi=150)
    print("\nSalvo: outputs/backtest.json, backtest.png, backtest_anual.csv e backtest_pesos.csv")


if __name__ == "__main__":
    main()