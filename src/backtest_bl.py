"""Fase 5b: backtest com Black-Litterman. O retorno de equilíbrio + uma visão sistemática melhora a carteira?

Limitação honesta: as visões do analista de hoje (ex.: o valuation da Embraer) não existiam no passado, então
não podem entrar no backtest. Duas observações guiam o teste:

1. Sem visões, a carteira de melhor risco/retorno do Black-Litterman é exatamente a de referência (pesos
   iguais), que já está no backtest da Fase 4. Ou seja: o valor do Black-Litterman está nas visões.
2. Uma visão que dá para calcular em qualquer data, só com o passado, é a de MOMENTO: ações que subiram mais
   nos últimos 12 meses (sem contar o último mês) tendem a continuar à frente por algum tempo. É o efeito que
   fez a carteira de "maior retorno" ir bem na Fase 4, só que lá ele era usado de forma extrema (5 ações a 20%).

A visão de momento, em cada mês: para cada ação, z = (retorno de 12 meses menos o último mês - média das 12)
/ desvio das 12; visão = PONTOS_POR_DESVIO x z por ano acima/abaixo do equilíbrio, com confiança CONFIANCA.
Os parâmetros principais foram fixados ANTES de rodar (para não "ajustar ao resultado"); duas variações
aparecem só como teste de sensibilidade.

Usa o mesmo simulador, as mesmas regras e custos da Fase 4 (backtest.py) e o Black-Litterman da Fase 5a.
Lê: config/escopo.json, config/visoes.json (parâmetros) e data/retornos.csv. Grava: outputs/backtest_bl.json.
Não usa IA.

Uso:
    python src/backtest_bl.py
"""
import json
import os

import numpy as np
import pandas as pd

from backtest import janela_ate, medidas, simular
from black_litterman import combinar, equilibrio, max_sharpe
from carteiras import calcular, estimar
from fronteira import DIAS_UTEIS_ANO

PONTOS_POR_DESVIO = 0.02    # parâmetro principal: 1 desvio-padrão de momento = +2 p.p. por ano
CONFIANCA = 0.25            # parâmetro principal
SENSIBILIDADE = [(0.01, 0.25), (0.04, 0.25), (0.02, 0.50)]
PULAR_DIAS = 21             # ignora o último mês (nele os retornos costumam se inverter)


def visoes_momento(janela, acoes, pontos_por_desvio, confianca):
    """Visões de momento calculadas só com a janela (passado)."""
    retorno = (1 + janela[acoes].iloc[:-PULAR_DIAS]).prod() - 1
    z = (retorno - retorno.mean()) / retorno.std()
    return [{"acao": a, "diferenca_vs_equilibrio": float(pontos_por_desvio * z[a]), "confianca": confianca}
            for a in acoes]


def pesos_bl(janela, acoes, regras, parametros, pontos_por_desvio, confianca):
    n, limites = len(acoes), (regras["peso_minimo"], regras["peso_maximo"])
    _, S, _ = estimar(janela, acoes, regras.get("estimador_covariancia", "amostral"))
    pi, _ = equilibrio(S, np.full(n, 1 / n), parametros["premio_de_risco_referencia"])
    visoes = visoes_momento(janela, acoes, pontos_por_desvio, confianca)
    mu = combinar(pi, S, visoes, acoes, parametros["tau"])
    return max_sharpe(mu, S, n, limites)


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    with open("config/visoes.json", encoding="utf-8") as arquivo:
        parametros = json.load(arquivo)["parametros"]
    regras = escopo["regras"]
    acoes = [a["codigo"] for a in escopo["acoes"]]
    tamanho, custo = regras["janela_estimativa_dias_uteis"], regras["custo_transacao"]
    retornos = pd.read_csv("data/retornos.csv", index_col=0, parse_dates=True)

    fins = retornos.groupby(retornos.index.to_period("M")).apply(lambda g: g.index[-1])
    inicio = pd.Timestamp(escopo["periodo"]["inicio_backtest"])
    datas = [d for d in fins if d >= inicio - pd.offsets.MonthEnd(1) and retornos.index.get_loc(d) + 1 >= tamanho]
    datas = [d for d in datas if d < retornos.index[-1]]
    variantes = {"BL + momento": (PONTOS_POR_DESVIO, CONFIANCA)}
    variantes.update({f"  sensib. {p:.0%}/desvio, conf. {c:.0%}": (p, c) for p, c in SENSIBILIDADE})
    print(f"Backtest com Black-Litterman: {len(datas)} rebalanceamentos | prêmio de referência "
          f"{parametros['premio_de_risco_referencia']:.1%} | momento: {PONTOS_POR_DESVIO:.0%} por desvio, "
          f"confiança {CONFIANCA:.0%}")

    pesos = {nome: {} for nome in ["Melhor risco/ret. (Fase 4)", "Maior retorno (Fase 4)", "Pesos iguais",
                                   *variantes]}
    for i, data in enumerate(datas):
        janela = janela_ate(retornos, data, tamanho)
        fase4 = calcular(janela, acoes, regras)
        pesos["Melhor risco/ret. (Fase 4)"][data] = fase4["melhor_risco_retorno"]
        pesos["Maior retorno (Fase 4)"][data] = fase4["maior_retorno"]
        pesos["Pesos iguais"][data] = fase4["pesos_iguais"]
        for nome, (p, c) in variantes.items():
            pesos[nome][data] = pesos_bl(janela, acoes, regras, parametros, p, c)
        if (i + 1) % 24 == 0:
            print(f"  ... {data.date()}")

    # Teste de não olhar o futuro (para a carteira nova)
    data_teste = datas[len(datas) // 2]
    embaralhado = retornos.copy()
    depois = embaralhado.index > data_teste
    embaralhado.loc[depois] = embaralhado.loc[depois].sample(frac=1, random_state=1).values
    refeito = pesos_bl(janela_ate(embaralhado, data_teste, tamanho), acoes, regras, parametros,
                       PONTOS_POR_DESVIO, CONFIANCA)
    futuro_ok = np.allclose(refeito, pesos["BL + momento"][data_teste], atol=1e-8)
    print(f"Teste de não olhar o futuro ({data_teste.date()}): {'OK' if futuro_ok else 'FALHOU'}")

    series, giros, custos = {}, {}, {}
    for nome in pesos:
        series[nome], giros[nome], custos[nome] = simular(retornos, acoes, pesos[nome], custo)
    periodo = series["Pesos iguais"].index
    cdi = retornos["CDI"].reindex(periodo).fillna(0)
    anos = len(periodo) / DIAS_UTEIS_ANO

    print(f"\nResultado de {periodo[0].date()} a {periodo[-1].date()} ({anos:.1f} anos):\n")
    print(f"{'':<34}{'Retorno a.a.':>13}{'Volatilidade':>14}{'Sharpe':>8}{'Pior queda':>12}{'Giro a.a.':>11}"
          f"{'Ações (média)':>15}")
    tabela = {}
    for nome, r in series.items():
        m = medidas(r, cdi, anos)
        n_acoes = np.mean([(w > 0.005).sum() for w in pesos[nome].values()])
        tabela[nome] = {**m, "giro_anual": giros[nome] / anos, "custo_total": custos[nome], "acoes_media": n_acoes}
        print(f"{nome:<34}{m['retorno_anual']:>13.1%}{m['volatilidade_anual']:>14.1%}{m['sharpe']:>8.2f}"
              f"{m['pior_queda']:>12.1%}{giros[nome] / anos:>11.0%}{n_acoes:>15.1f}")

    ultima = datas[-1]
    print(f"\nCarteira 'BL + momento' do último mês ({ultima.date()}), em %:")
    print("  " + " | ".join(f"{a} {w:.1%}" for a, w in zip(acoes, pesos["BL + momento"][ultima]) if w > 0.005))

    os.makedirs("outputs", exist_ok=True)
    saida = {"periodo": {"inicio": str(periodo[0].date()), "fim": str(periodo[-1].date())},
             "parametros_momento": {"pontos_por_desvio": PONTOS_POR_DESVIO, "confianca": CONFIANCA,
                                    "pular_dias": PULAR_DIAS},
             "teste_nao_olhar_futuro": "OK" if futuro_ok else "FALHOU",
             "medidas": {n: {k: float(v) for k, v in m.items()} for n, m in tabela.items()},
             "acumulado_semanal": {n: (1 + r).cumprod().resample("W-FRI").last().round(4).tolist()
                                   for n, r in series.items()},
             "datas_semanais": [str(d.date()) for d in (1 + series["Pesos iguais"]).cumprod().resample("W-FRI").last().index],
             "pesos_ultimo_mes": {n: dict(zip(acoes, pesos[n][ultima].round(4))) for n in pesos}}
    with open("outputs/backtest_bl.json", "w", encoding="utf-8") as arquivo:
        json.dump(saida, arquivo, ensure_ascii=False, indent=2, default=float)
    print("\nSalvo: outputs/backtest_bl.json")


if __name__ == "__main__":
    main()