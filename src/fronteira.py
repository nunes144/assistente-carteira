"""Fase 2: a fronteira eficiente e as três carteiras (menor risco, maior retorno, melhor risco/retorno).

Notação (tudo anualizado):
  w   pesos das ações na carteira (somam 1; cada um entre o mínimo e o máximo do escopo)
  mu  retorno esperado de cada ação   = média dos retornos diários da janela x 252
  S   matriz de covariância           = covariância dos retornos diários da janela x 252
  rf  taxa sem risco (CDI)            = média do CDI diário da janela x 252

  retorno da carteira      = w . mu
  volatilidade da carteira = raiz(w . S . w)
  Sharpe                   = (retorno - rf) / volatilidade

As três carteiras:
  menor risco           minimiza a volatilidade (só depende de S)
  maior retorno         maximiza w . mu (com o teto por ação, enche as ações de maior mu)
  melhor risco/retorno  maximiza o Sharpe (o ponto da fronteira mais "inclinado" a partir do CDI)
  fronteira eficiente   para cada retorno-alvo entre o da menor risco e o da maior retorno, a carteira
                        de menor volatilidade com aquele retorno

Janela: os últimos N pregões do escopo (janela_estimativa_dias_uteis), ou seja, a carteira "de hoje".
O backtest (Fase 4) repete isso mês a mês, usando só o passado de cada data.

Conferências: pesos somam 1 e respeitam os limites; sem limites, a de menor risco tem de bater com a
fórmula fechada w = S^-1 1 / (1 S^-1 1); nenhum ponto da fronteira pode ter volatilidade menor que a de
menor risco nem Sharpe maior que a de melhor risco/retorno.

Lê: config/escopo.json e data/retornos.csv. Grava: outputs/fronteira.json (para o painel em JavaScript)
e outputs/fronteira.png. Não usa IA.

Uso:
    python src/fronteira.py
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize

DIAS_UTEIS_ANO = 252
PONTOS_FRONTEIRA = 40
TOLERANCIA = 1e-6


def estimar(retornos, acoes):
    """mu, S e rf anualizados a partir dos retornos diários da janela."""
    mu = retornos[acoes].mean().values * DIAS_UTEIS_ANO
    S = retornos[acoes].cov().values * DIAS_UTEIS_ANO
    rf = retornos["CDI"].mean() * DIAS_UTEIS_ANO
    return mu, S, rf


def otimizar(objetivo, n, limites, restricoes_extras=(), partidas=None):
    """Minimiza o objetivo com pesos somando 1 e dentro dos limites; testa várias partidas e fica com a melhor."""
    restricoes = [{"type": "eq", "fun": lambda w: w.sum() - 1}, *restricoes_extras]
    partidas = partidas if partidas is not None else [np.full(n, 1 / n)]
    melhor = None
    for w0 in partidas:
        r = minimize(objetivo, w0, method="SLSQP", bounds=[limites] * n, constraints=restricoes,
                     options={"maxiter": 1000, "ftol": 1e-12})
        if r.success and (melhor is None or r.fun < melhor.fun):
            melhor = r
    if melhor is None:
        raise SystemExit("A otimização não convergiu. Confira os limites de peso do escopo.")
    return np.clip(melhor.x, *limites) / np.clip(melhor.x, *limites).sum()


def medidas(w, mu, S, rf):
    retorno, volatilidade = float(w @ mu), float(np.sqrt(w @ S @ w))
    return {"retorno": retorno, "volatilidade": volatilidade, "sharpe": (retorno - rf) / volatilidade}


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    regras = escopo["regras"]
    acoes = [a["codigo"] for a in escopo["acoes"]]
    n, limites = len(acoes), (regras["peso_minimo"], regras["peso_maximo"])
    if limites[1] * n < 1:
        raise SystemExit("Com esse peso máximo, os pesos não conseguem somar 100%.")

    retornos = pd.read_csv("data/retornos.csv", index_col=0, parse_dates=True)
    janela = retornos.iloc[-regras["janela_estimativa_dias_uteis"]:]
    mu, S, rf = estimar(janela, acoes)
    variancia = lambda w: w @ S @ w
    rng = np.random.default_rng(0)
    partidas = [np.full(n, 1 / n)] + [rng.dirichlet(np.ones(n)) for _ in range(5)]

    # As três carteiras
    w_menor = otimizar(variancia, n, limites)
    w_maior = otimizar(lambda w: -(w @ mu), n, limites, partidas=partidas)
    w_sharpe = otimizar(lambda w: -(w @ mu - rf) / np.sqrt(w @ S @ w), n, limites, partidas=partidas)
    w_iguais = np.full(n, 1 / n)

    # Fronteira eficiente
    alvos = np.linspace(w_menor @ mu, w_maior @ mu, PONTOS_FRONTEIRA)
    fronteira = []
    for alvo in alvos:
        w = otimizar(variancia, n, limites, [{"type": "eq", "fun": lambda w, a=alvo: w @ mu - a}])
        fronteira.append({**medidas(w, mu, S, rf), "pesos": dict(zip(acoes, w.round(4)))})

    carteiras = {"menor_risco": w_menor, "maior_retorno": w_maior, "melhor_risco_retorno": w_sharpe,
                 "pesos_iguais": w_iguais}
    resultado = {nome: medidas(w, mu, S, rf) for nome, w in carteiras.items()}

    # Conferências
    problemas = []
    for nome, w in carteiras.items():
        if abs(w.sum() - 1) > TOLERANCIA or w.min() < limites[0] - TOLERANCIA or w.max() > limites[1] + TOLERANCIA:
            problemas.append(f"{nome}: pesos fora das regras")
    um = np.ones(n)
    w_fechada = np.linalg.solve(S, um) / (um @ np.linalg.solve(S, um))
    w_livre = otimizar(variancia, n, (-10.0, 10.0))
    erro_formula = float(np.abs(w_fechada - w_livre).max())
    if erro_formula > 1e-3:
        problemas.append(f"menor risco sem limites difere da fórmula fechada em {erro_formula:.4f}")
    if min(p["volatilidade"] for p in fronteira) < resultado["menor_risco"]["volatilidade"] - 1e-4:
        problemas.append("há ponto da fronteira com risco menor que a carteira de menor risco")
    if max(p["sharpe"] for p in fronteira) > resultado["melhor_risco_retorno"]["sharpe"] + 1e-3:
        problemas.append("há ponto da fronteira com Sharpe maior que a carteira de melhor risco/retorno")

    # Tabela
    inicio, fim = janela.index[0].date(), janela.index[-1].date()
    print(f"Janela: {inicio} a {fim} ({len(janela)} pregões) | CDI no período (rf): {rf:.2%} ao ano")
    print(f"Regras: pesos entre {limites[0]:.0%} e {limites[1]:.0%}\n")
    titulos = {"menor_risco": "Menor risco", "maior_retorno": "Maior retorno",
               "melhor_risco_retorno": "Melhor risco/ret.", "pesos_iguais": "Pesos iguais"}
    pesos = pd.DataFrame({titulos[k]: v for k, v in carteiras.items()}, index=acoes)
    print((pesos * 100).round(1).replace(0.0, "-").to_string())
    print()
    for nome, r in resultado.items():
        print(f"{titulos[nome]:<18} retorno {r['retorno']:7.1%} | volatilidade {r['volatilidade']:6.1%} | "
              f"Sharpe {r['sharpe']:5.2f}")
    print(f"\nConferência: menor risco sem limites x fórmula fechada: diferença máxima de peso {erro_formula:.6f}")
    print("Conferências: " + ("OK" if not problemas else "PROBLEMAS: " + "; ".join(problemas)))

    # Saídas
    os.makedirs("outputs", exist_ok=True)
    individuais = {a: {"retorno": float(mu[i]), "volatilidade": float(np.sqrt(S[i, i]))} for i, a in enumerate(acoes)}
    saida = {"janela": {"inicio": str(inicio), "fim": str(fim), "pregoes": len(janela)}, "rf": rf,
             "regras": {"peso_minimo": limites[0], "peso_maximo": limites[1]},
             "carteiras": {k: {**resultado[k], "pesos": dict(zip(acoes, carteiras[k].round(4)))} for k in carteiras},
             "fronteira": fronteira, "acoes": individuais, "conferencias": problemas or "OK"}
    with open("outputs/fronteira.json", "w", encoding="utf-8") as arquivo:
        json.dump(saida, arquivo, ensure_ascii=False, indent=2, default=float)

    fig, ax = plt.subplots(figsize=(9, 6))
    ax.plot([p["volatilidade"] for p in fronteira], [p["retorno"] for p in fronteira], "-", color="#1f4e79",
            label="Fronteira eficiente")
    for a, v in individuais.items():
        ax.scatter(v["volatilidade"], v["retorno"], color="#999999", s=18)
        ax.annotate(a, (v["volatilidade"], v["retorno"]), fontsize=7, xytext=(3, 3), textcoords="offset points")
    cores = {"menor_risco": "#2e7d32", "maior_retorno": "#c62828", "melhor_risco_retorno": "#f9a825",
             "pesos_iguais": "#555555"}
    for nome, r in resultado.items():
        ax.scatter(r["volatilidade"], r["retorno"], color=cores[nome], s=80, zorder=3, label=titulos[nome])
    ax.axhline(rf, color="#999999", linestyle=":", linewidth=1, label=f"CDI ({rf:.1%})")
    ax.set_xlabel("Volatilidade anual (risco)")
    ax.set_ylabel("Retorno esperado anual")
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_title(f"Fronteira eficiente ({inicio} a {fim})")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig("outputs/fronteira.png", dpi=150)
    print("\nSalvo: outputs/fronteira.json e outputs/fronteira.png")


if __name__ == "__main__":
    main()