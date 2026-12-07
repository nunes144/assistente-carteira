"""Fase 1, etapa 3: monta a série oficial de preços ajustados, a partir da B3.

A investigação de 2015 mostrou que, nos anos antigos, o "fechamento" do Yahoo às vezes é outro preço
do dia (médio, mínimo, máximo), e não o fechamento oficial. Então os preços passam a vir da B3:

  preço ajustado = fechamento oficial da B3
                   / desdobramentos posteriores        (para ficar na mesma escala de hoje)
                   x fator de dividendos do Yahoo      (Yahoo ajustado / Yahoo fechamento)

Ou seja: o PREÇO vem da fonte oficial; do Yahoo só se usa o AJUSTE por dividendos. O código confere
que esse ajuste só muda em datas em que houve dividendo (se mudar em outra data, há algo errado).
Os dias de pregão também vêm da B3. Ano sem arquivo da B3 (ex.: o ano corrente, se a B3 ainda não
publicou) usa o Yahoo, com aviso.

Lê: config/escopo.json e os arquivos de data/ gravados por baixar_dados.py.
Baixa: data/b3/COTAHIST_AAAA.ZIP de cada ano (só na primeira vez; são arquivos grandes).
Grava: data/precos_ajustados_oficiais.csv e outputs/fonte_dos_precos.csv. Não usa IA.

Uso:
    python src/montar_precos.py
"""
import json
import os

import pandas as pd

from conferir_b3 import TOLERANCIA, baixar_arquivo, fator_desdobramentos, ler_cotacoes

MUDANCA_MINIMA = 0.0001     # variação do fator de dividendos considerada "mudança" (0,01%)
JANELA_DIVIDENDO_DIAS = 3   # a mudança pode cair até 3 dias depois da data do dividendo no Yahoo


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    acoes = [a["codigo"] for a in escopo["acoes"]]
    atual = {a["codigo"]: a["codigo"] for a in escopo["acoes"]}
    atual.update({o["codigo"]: a["codigo"] for a in escopo["acoes"] for o in a["codigos_antigos"]})
    inicio, fim = escopo["periodo"]["inicio_dados"], escopo["periodo"]["fim"]
    yahoo_fech = pd.read_csv("data/precos_fechamento.csv", index_col=0, parse_dates=True)[acoes]
    yahoo_ajust = pd.read_csv("data/precos_ajustados.csv", index_col=0, parse_dates=True)[acoes]
    proventos = pd.read_csv("data/proventos.csv")

    # 1. Fechamento oficial da B3, ano a ano (ano sem arquivo fica vazio e usa o Yahoo)
    partes, anos_sem_b3 = [], []
    for ano in range(int(inicio[:4]), int(fim[:4]) + 1):
        try:
            b3 = ler_cotacoes(baixar_arquivo(ano), set(atual))
            partes.append(b3.T.groupby(lambda codigo: atual[codigo]).sum(min_count=1).T)
            print(f"  {ano}: B3 ok ({len(b3)} dias)")
        except Exception as erro:
            anos_sem_b3.append(ano)
            print(f"  {ano}: sem arquivo da B3 ({erro}); este ano usa o Yahoo")
    b3 = pd.concat(partes).sort_index().loc[inicio:fim].reindex(columns=acoes)

    # 2. Mesma escala do Yahoo: desfaz os desdobramentos posteriores
    b3_escala = pd.DataFrame({a: b3[a] / fator_desdobramentos(proventos, a, b3.index) for a in acoes})

    # 3. Dias de pregão: os da B3; só nos anos sem arquivo da B3 entram os dias do Yahoo.
    #    Fator de dividendos do Yahoo, levado para esses dias.
    dias_yahoo = yahoo_fech.index[yahoo_fech.index.year.isin(anos_sem_b3)]
    datas = b3_escala.index.union(dias_yahoo)
    fator_div = (yahoo_ajust / yahoo_fech).reindex(yahoo_fech.index.union(datas)).ffill().bfill().loc[datas]

    # 4. Preço ajustado oficial; onde não há B3, usa o ajustado do Yahoo
    oficial = (b3_escala.reindex(datas) * fator_div)
    fonte = pd.DataFrame("B3", index=datas, columns=acoes).where(oficial.notna(), "Yahoo")
    oficial = oficial.fillna(yahoo_ajust.reindex(datas)).dropna(how="all")
    fonte = fonte.loc[oficial.index]

    # 5. Conferências
    print(f"\n{'Ação':<7}{'Dias B3':>9}{'Dias Yahoo':>12}{'Yahoo bate c/ B3':>18}"
          f"{'Mudanças do fator fora de dividendo':>37}")
    datas_div = {a: pd.to_datetime(proventos[(proventos["acao"] == a) & (proventos["tipo"] == "dividendo")]["data"])
                 for a in acoes}
    problemas = 0
    for a in acoes:
        comum = b3_escala[a].dropna().index.intersection(yahoo_fech[a].dropna().index)
        bate = ((yahoo_fech.loc[comum, a] / b3_escala.loc[comum, a] - 1).abs() <= TOLERANCIA).mean()
        mudou = fator_div[a].pct_change().abs()
        mudancas = mudou[mudou > MUDANCA_MINIMA].index
        fora = [d for d in mudancas
                if not ((datas_div[a] <= d) & (datas_div[a] >= d - pd.Timedelta(days=JANELA_DIVIDENDO_DIAS))).any()]
        problemas += bool(fora)
        aviso = f"  <- {', '.join(str(d.date()) for d in fora[:3])}" if fora else ""
        print(f"{a:<7}{(fonte[a] == 'B3').sum():>9}{(fonte[a] == 'Yahoo').sum():>12}{bate:>18.1%}{len(fora):>37}{aviso}")

    # Quanto o Yahoo bate com a B3, ano a ano (mostra onde estavam os problemas)
    print("\nYahoo x B3, por ano (fração dos dias que batem, todas as ações):")
    linha = []
    for ano, grupo in b3_escala.groupby(b3_escala.index.year):
        comum = grupo.index.intersection(yahoo_fech.index)
        dif = (yahoo_fech.loc[comum] / grupo.loc[comum] - 1).abs()
        linha.append(f"{ano}: {(dif <= TOLERANCIA).sum().sum() / dif.notna().sum().sum():.1%}")
    print("  " + " | ".join(linha))

    oficial.to_csv("data/precos_ajustados_oficiais.csv", index_label="data")
    os.makedirs("outputs", exist_ok=True)
    fonte.to_csv("outputs/fonte_dos_precos.csv", index_label="data")
    print(f"\nSalvo em data/precos_ajustados_oficiais.csv ({len(oficial)} dias). "
          f"Anos sem B3: {anos_sem_b3 or 'nenhum'}. Ações com fator suspeito: {problemas}")


if __name__ == "__main__":
    main()