# Assistente de Carteira de Investimentos

Ferramenta em Python que monta e compara três carteiras de ações da B3:

- **menor risco** (mínima variância): a menor oscilação possível;
- **maior retorno**: o maior retorno esperado, respeitando um peso máximo por ação;
- **melhor risco/retorno** (máximo Sharpe): o maior retorno acima do CDI por unidade de risco.

As três são pontos da mesma curva, a **fronteira eficiente**. O projeto mostra as três, testa como
teriam se saído no passado (backtest fora da amostra) e deixa a escolha para o analista.

> Projeto de estudo. Nada aqui é recomendação de investimento.

## Como o projeto é dividido

| Parte | Linguagem | O que faz |
|---|---|---|
| Motor (`src/`) | Python | baixa e confere os dados, calcula as carteiras, a fronteira e o backtest, e grava os resultados em JSON |
| Painel (`web/`) | JavaScript | página interativa que lê esses JSON e mostra a fronteira, as três carteiras e o backtest |

Cada linguagem faz o que faz melhor: Python, as contas (com as bibliotecas que o mercado usa); JavaScript,
a interface. As duas partes só conversam por arquivos JSON, então cada uma pode ser testada sozinha.

## Regras do projeto

1. **A IA sugere, o código confere, o analista decide.** Os pesos vêm da otimização; as opiniões sobre
   cada ação vêm do analista, com evidências; a IA só lê notícias e aponta o que pode ter mudado.
2. **Só fonte oficial vira número.** Preços da B3, conferidos com uma segunda fonte.
3. **O backtest não pode olhar o futuro.** Em cada data, só se usam dados disponíveis até aquela data.

## Planejamento

| Fase | Conteúdo | Situação |
|---|---|---|
| 0 | Escopo: ações, período e regras (`config/escopo.json`) | feita |
| 1 | Dados: preços da B3 ajustados por proventos, retornos, CDI e Ibovespa | feita |
| 2 | Fronteira eficiente e as três carteiras | feita |
| 3 | Risco mais robusto (covariância de Ledoit-Wolf) | feita |
| 4 | Backtest das três carteiras contra o Ibovespa e os pesos iguais | feita |
| 5 | Black-Litterman: retornos esperados com as visões do analista | feita |
| 6 | Radar de notícias por ação | |
| 7 | Painel da carteira (página em JavaScript) | |

## Escopo (Fase 0)

12 ações grandes, de 11 setores diferentes, negociadas desde antes de 2014; período de 2014 a
novembro de 2026; sem venda a descoberto; no máximo 20% por ação; rebalanceamento mensal; risco estimado
com os últimos 252 dias úteis (um ano); custo de 0,1% por operação; comparação com o Ibovespa e com a
carteira de pesos iguais. Detalhes e justificativas em `config/escopo.json`.

**Limitação conhecida:** as ações foram escolhidas entre as grandes de hoje. Como elas sobreviveram e
cresceram, o backtest tende a parecer melhor do que seria na época (viés de sobrevivência).

## Dados (Fase 1)

```powershell
python src/baixar_dados.py        # preços e proventos (Yahoo), Ibovespa e CDI (Banco Central)
python src/conferir_b3.py         # compara o Yahoo com os arquivos oficiais da B3 (amostra de anos)
python src/investigar_b3.py 2015  # investiga os dias que não batem
python src/montar_precos.py       # monta os preços ajustados a partir da B3 (todos os anos)
python src/calcular_retornos.py   # retornos diários e retrato de cada ativo
```

| Dado | Fonte |
|---|---|
| Preço de fechamento e dias de pregão | **B3**, arquivos oficiais de cotações históricas (COTAHIST) |
| Ajuste por dividendos e desdobramentos | Yahoo Finance, conferido: o fator só muda em datas de provento |
| CDI | **Banco Central** (série 12) |
| Ibovespa | Yahoo Finance (conferido em datas de notícia, ex.: −13,88% em 26/10/2026) |

**Por que os preços vêm da B3 e não do Yahoo.** Comparando dia a dia, o fechamento do Yahoo bate com o
oficial em 99% a 100% dos dias de 2016 em diante, mas só em 96% (2014) e 91% (2015): nesses anos, o
Yahoo às vezes traz outro preço do dia (médio, mínimo ou máximo) no lugar do fechamento. Como o backtest
começa em 2015, os preços passaram a ser montados a partir da B3, usando do Yahoo só o ajuste por
dividendos. Os dias com variação acima de 25% foram conferidos: todos são eventos reais (março de 2020,
pandemia; 26/10/2026, dia seguinte ao 2º turno das eleições).

**Primeiro retrato (2014 a nov/2026):** o Ibovespa rendeu 10,5% ao ano com volatilidade de 23,6%, quase o
mesmo que o CDI (10,2% ao ano, praticamente sem risco). As ações sozinhas oscilam de 26% a 46% ao ano, e a
correlação média entre elas é 0,35: combiná-las reduz o risco, mas não o elimina. Essas estatísticas usam
o período inteiro e servem só como retrato; as carteiras do backtest usam apenas o passado de cada data.

## Carteiras e backtest (Fases 2 a 4)

```powershell
python src/fronteira.py           # fronteira eficiente e as três carteiras de hoje (último ano de dados)
python src/estabilidade.py        # covariância amostral x Ledoit-Wolf, mês a mês
python src/backtest.py            # backtest mensal desde 2015, só com o passado, com custos
```

**Notação.** w = pesos; mu = retorno esperado de cada ação (média do último ano x 252); S = matriz de
covariância (x 252); rf = CDI. Retorno da carteira = w . mu; volatilidade = raiz(w . S . w);
Sharpe = (retorno − rf) / volatilidade. Pesos entre 0% e 20%, somando 100%. Sem os limites, a carteira de
menor risco confere com a fórmula fechada w = S⁻¹1 / (1ᵀS⁻¹1).

**Fase 3.** Com 12 ações e um ano de dados, a covariância amostral já é estável e bem calibrada (volatilidade
prevista de 17,3% contra 17,0% realizada no mês seguinte); o Ledoit-Wolf encolheu pouco (d médio de 0,07) e
foi adotado como padrão por ser um pouco mais estável. A instabilidade das carteiras vem do retorno esperado
(mu): a de melhor risco/retorno troca cerca de 15% da carteira por mês, contra 5% da de menor risco.

**Fase 4: backtest de fev/2015 a nov/2026** (rebalanceamento mensal, custo de 0,1% por operação, teste
automático de que nenhum peso usa dados do futuro):

| Carteira | Retorno a.a. | Volatilidade | Sharpe | Pior queda | Giro a.a. |
|---|---|---|---|---|---|
| Menor risco | 15,2% | 19,4% | 0,33 | −38,8% | 77% |
| Maior retorno | 25,3% | 24,6% | 0,65 | −40,7% | 196% |
| Melhor risco/retorno | 19,5% | 22,4% | 0,47 | −40,5% | 194% |
| Pesos iguais | 21,5% | 23,5% | 0,53 | −43,5% | 40% |
| Ibovespa | 12,2% | 23,5% | 0,19 | −46,8% | — |
| CDI | 10,2% | 0,3% | — | 0,0% | — |

**O que o backtest ensina.**
- A carteira de melhor risco/retorno tinha Sharpe de 1,16 no papel (Fase 2, mesmos dados para escolher e
  medir) e entregou 0,47 fora da amostra, abaixo dos pesos iguais (0,53). Otimizar com retornos passados
  promete mais do que entrega.
- A de maior retorno foi a melhor: na prática, compra as ações que mais subiram no último ano ("momento"),
  um efeito conhecido. Mas é concentrada, gira quase 200% ao ano e paga 4,6% de custos.
- A de menor risco cumpriu o que promete: menor volatilidade e menor queda; em outubro de 2026 caiu 2,9%,
  contra 10,4% dos pesos iguais. Em março de 2020, porém, tudo caiu junto (cerca de −27% a −30%).
- Todas as carteiras bateram o Ibovespa, inclusive a de pesos iguais. Isso vem principalmente do viés de
  sobrevivência (ações escolhidas com o conhecimento de hoje); a comparação justa é contra os pesos iguais.
- Com 11,6 anos de dados, o erro de estimativa do Sharpe é de cerca de 0,3: as diferenças entre as
  carteiras não são estatisticamente significativas.

## Black-Litterman (Fase 5)

```powershell
python src/black_litterman.py     # carteira de hoje com o equilíbrio e as visões de config/visoes.json
python src/backtest_bl.py         # backtest com Black-Litterman e uma visão sistemática de momento
```

**A ideia.** Em vez da média do último ano, o retorno esperado parte de um equilíbrio: os retornos que fariam
a carteira de referência (pesos iguais) ser a melhor possível, pi = delta x S x w_ref. A aversão ao risco
(delta) é calibrada para que a referência renda 7,3% ao ano acima do CDI (prêmio de risco de 4,20% mais
risco-país de 3,10%, os mesmos dados de mercado do valuation da Embraer no projeto
[leitor-resultados](https://github.com/nunes144/leitor-resultados)). Sobre o equilíbrio entram as visões do
analista, cada uma com uma confiança; a fórmula de Black-Litterman combina os dois.

**A visão sobre a Embraer.** O valuation do primeiro projeto concluiu que o preço estava 16% acima do valor
esperado ("neutro, com viés negativo"). Ela virou uma visão de −8 pontos por ano em relação ao equilíbrio,
com confiança de 30%: o retorno esperado da Embraer cai de 3,0% para 0,6% acima do CDI e o peso dela na
carteira de melhor risco/retorno vai a zero (as outras ações ficam entre 8,7% e 9,6%). Na Fase 2, a média
do último ano mandava pôr o máximo (20%) em Embraer; agora a carteira reflete a análise do analista.

**Backtest (as visões de hoje não existiam no passado, então o teste usa uma visão de momento, calculada em
cada mês só com o passado; parâmetros fixados antes de rodar):**

| Carteira | Sharpe | Giro a.a. | Ações (média) |
|---|---|---|---|
| Melhor risco/retorno com a média histórica (Fase 4) | 0,47 | 194% | 6,3 |
| Pesos iguais | 0,53 | 40% | 12,0 |
| **Black-Litterman + momento** | **0,56** | **76%** | **11,9** |
| Maior retorno (Fase 4) | 0,65 | 196% | 5,0 |

**Conclusão.** O Black-Litterman resolve o problema da carteira de melhor risco/retorno: com o mesmo objetivo,
o Sharpe sobe de 0,47 para 0,56, o giro cai de 194% para 76% ao ano e a carteira passa de 6 para 12 ações.
Contra os pesos iguais, porém, o ganho é pequeno e está dentro da margem de erro; intensificar a visão de
momento (sensibilidade) não melhorou o resultado. Neste universo de 12 ações, nada bateu os pesos iguais de
forma convincente: o valor do Black-Litterman está em incorporar com disciplina as visões do analista sem
abrir mão da diversificação.