// Painel do assistente de carteira (Fase 7).
// Só MOSTRA os resultados calculados pelo motor em Python (window.DADOS, de dados.js). Nenhuma conta de
// carteira é refeita aqui: assim um número do painel nunca diverge do número do motor.
// Textos que vêm de fora (títulos de notícias, justificativas) entram sempre como texto, nunca como HTML.
"use strict";

const D = window.DADOS;

const CARTEIRAS = [
  { chave: "menor_risco", titulo: "Menor risco", cor: "#2e7d32",
    explica: "A menor oscilação possível (mínima variância)." },
  { chave: "maior_retorno", titulo: "Maior retorno", cor: "#c62828",
    explica: "O maior retorno esperado, com no máximo 20% por ação." },
  { chave: "melhor_risco_retorno", titulo: "Melhor risco/retorno", cor: "#d99a00",
    explica: "O maior retorno acima do CDI por unidade de risco (máximo Sharpe)." },
  { chave: "pesos_iguais", titulo: "Pesos iguais", cor: "#555555",
    explica: "Referência simples: 1/12 em cada ação." },
];
const SERIES_BACKTEST = {
  menor_risco: { titulo: "Menor risco", cor: "#2e7d32" },
  maior_retorno: { titulo: "Maior retorno", cor: "#c62828" },
  melhor_risco_retorno: { titulo: "Melhor risco/retorno", cor: "#d99a00" },
  pesos_iguais: { titulo: "Pesos iguais", cor: "#555555" },
  "BL + momento": { titulo: "Black-Litterman + momento", cor: "#6a1b9a" },
  IBOV: { titulo: "Ibovespa", cor: "#1f4e79" },
  CDI: { titulo: "CDI", cor: "#9e9e9e" },
};
// O que cada resultado usa: se a configuração mudou depois do cálculo, o painel avisa.
const DEPENDE_DE = {
  fronteira: ["escopo"], black_litterman: ["escopo", "visoes"], backtest: ["escopo"],
  backtest_bl: ["escopo", "visoes"], radar: ["escopo", "visoes"],
};
const COMANDO = {
  fronteira: "python src/fronteira.py", black_litterman: "python src/black_litterman.py",
  backtest: "python src/backtest.py", backtest_bl: "python src/backtest_bl.py",
  radar: "python src/triagem_noticias.py",
};

// ---------- utilidades ----------

function pct(valor, casas = 1) {
  if (valor === null || valor === undefined) return "—";
  return new Intl.NumberFormat("pt-BR", { style: "percent", minimumFractionDigits: casas,
    maximumFractionDigits: casas }).format(valor);
}

function num(valor, casas = 2) {
  if (valor === null || valor === undefined) return "—";
  return valor.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
}

function dataBR(texto) {
  if (!texto) return "—";
  const [ano, mes, dia] = texto.slice(0, 10).split("-");
  return `${dia}/${mes}/${ano}` + (texto.length > 10 ? ` ${texto.slice(11)}` : "");
}

// Cria um elemento. Filhos em texto viram nós de texto (seguro contra HTML vindo de fora).
function el(tag, atributos = {}, ...filhos) {
  const elemento = document.createElement(tag);
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor !== null && valor !== undefined) elemento.setAttribute(nome, valor);
  }
  for (const filho of filhos.flat()) {
    if (filho === null || filho === undefined) continue;
    elemento.append(filho instanceof Node ? filho : document.createTextNode(String(filho)));
  }
  return elemento;
}

function sinal(valor) {
  return valor > 0 ? "positivo" : valor < 0 ? "negativo" : null;
}

function barraDePeso(peso, maximo, cor) {
  const largura = Math.max(0, Math.min(1, peso / maximo)) * 100;
  return el("span", { class: "barra" }, pct(peso),
    el("span", { class: "trilho" }, el("span", { class: "cheio", style: `width:${largura}%;background:${cor}` })));
}

function empresa(codigo) {
  const acao = D.escopo.acoes.find((a) => a.codigo === codigo);
  return acao ? acao.empresa : "";
}

function linhaTabela(celulas, atributos = {}) {
  return el("tr", atributos, celulas.map((c) => (c instanceof Node && c.tagName === "TD" ? c : el("td", {}, c))));
}

function cabecalho(titulos) {
  return el("thead", {}, el("tr", {}, titulos.map((t) => el("th", {}, t))));
}

// Escreve o código da ação ao lado de cada ponto do gráfico da fronteira.
const rotulosDasAcoes = {
  id: "rotulosDasAcoes",
  afterDatasetsDraw(grafico) {
    const ctx = grafico.ctx;
    grafico.data.datasets.forEach((conjunto, i) => {
      if (!conjunto.rotulos) return;
      grafico.getDatasetMeta(i).data.forEach((ponto, j) => {
        ctx.save();
        ctx.font = "11px Segoe UI, Arial, sans-serif";
        ctx.fillStyle = "#5f6b7a";
        ctx.fillText(conjunto.data[j].acao, ponto.x + 6, ponto.y - 4);
        ctx.restore();
      });
    });
  },
};

// ---------- seções ----------

function avisos() {
  const caixa = document.getElementById("avisos");
  const atualizado = D.atualizado_em;
  for (const [resultado, configs] of Object.entries(DEPENDE_DE)) {
    for (const config of configs) {
      if (atualizado[config] > atualizado[resultado]) {
        caixa.append(el("div", { class: "aviso atencao" },
          `config/${config}.json foi alterado (${dataBR(atualizado[config])}) depois do último cálculo de `
          + `${resultado} (${dataBR(atualizado[resultado])}). Rode `, el("code", {}, COMANDO[resultado]),
          " e depois ", el("code", {}, "python src/exportar_painel.py"), "."));
      }
    }
  }
}

function secaoHoje() {
  const f = D.fronteira;
  document.getElementById("hoje-nota").textContent =
    `Calculadas com o último ano de dados (${dataBR(f.janela.inicio)} a ${dataBR(f.janela.fim)}, `
    + `${f.janela.pregoes} pregões), com a média histórica de cada ação como retorno esperado. CDI no período: `
    + `${pct(f.rf)} ao ano. Pesos entre ${pct(f.regras.peso_minimo, 0)} e ${pct(f.regras.peso_maximo, 0)}. `
    + "Números \"no papel\": o backtest abaixo mostra que eles prometem mais do que entregam.";

  const cards = document.getElementById("cards-carteiras");
  for (const c of CARTEIRAS) {
    const r = f.carteiras[c.chave];
    cards.append(el("div", { class: "card", style: `border-top-color:${c.cor}` },
      el("h3", {}, c.titulo), el("p", { class: "explica" }, c.explica),
      el("div", { class: "medida" }, "Retorno esperado", el("b", {}, pct(r.retorno))),
      el("div", { class: "medida" }, "Volatilidade", el("b", {}, pct(r.volatilidade))),
      el("div", { class: "medida" }, "Sharpe", el("b", {}, num(r.sharpe)))));
  }

  new Chart(document.getElementById("grafico-fronteira"), {
    type: "scatter",
    data: {
      datasets: [
        { label: "Fronteira eficiente", data: f.fronteira.map((p) => ({ x: p.volatilidade, y: p.retorno })),
          showLine: true, borderColor: "#1f4e79", backgroundColor: "#1f4e79", pointRadius: 0, borderWidth: 2 },
        { label: "Ações (sozinhas)", rotulos: true, backgroundColor: "#9e9e9e", pointRadius: 4,
          data: Object.entries(f.acoes).map(([acao, v]) => ({ x: v.volatilidade, y: v.retorno, acao })) },
        ...CARTEIRAS.map((c) => ({
          label: c.titulo, backgroundColor: c.cor, borderColor: "#ffffff", pointRadius: 9, pointStyle: "rectRot",
          data: [{ x: f.carteiras[c.chave].volatilidade, y: f.carteiras[c.chave].retorno }] })),
      ],
    },
    options: {
      maintainAspectRatio: false,
      scales: {
        x: { title: { display: true, text: "Volatilidade anual (risco)" }, ticks: { callback: (v) => pct(v, 0) } },
        y: { title: { display: true, text: "Retorno esperado anual" }, ticks: { callback: (v) => pct(v, 0) } },
      },
      plugins: {
        tooltip: { callbacks: { label: (ctx) => `${ctx.raw.acao || ctx.dataset.label}: retorno `
          + `${pct(ctx.raw.y)}, volatilidade ${pct(ctx.raw.x)}` } },
      },
    },
    plugins: [rotulosDasAcoes],
  });

  const tabela = document.getElementById("tabela-pesos");
  tabela.append(cabecalho(["Ação", ...CARTEIRAS.map((c) => c.titulo)]));
  const corpo = el("tbody");
  for (const acao of Object.keys(f.acoes)) {
    corpo.append(linhaTabela([
      el("td", {}, acao, el("span", { class: "empresa" }, empresa(acao))),
      ...CARTEIRAS.map((c) => barraDePeso(f.carteiras[c.chave].pesos[acao], f.regras.peso_maximo, c.cor)),
    ]));
  }
  tabela.append(corpo);
}

function secaoBlackLitterman() {
  const b = D.black_litterman;
  const p = b.parametros;
  document.getElementById("bl-nota").textContent =
    `O retorno esperado parte do equilíbrio (o que faria a carteira de pesos iguais ser a melhor), calibrado `
    + `para um prêmio de ${pct(p.premio_de_risco_referencia)} ao ano acima do CDI (aversão ao risco calculada: `
    + `${num(b.delta)}; tau = ${num(p.tau)}). Sobre ele entram as visões do analista, cada uma com sua `
    + `confiança. Janela: ${dataBR(b.janela.inicio)} a ${dataBR(b.janela.fim)}.`;

  const caixa = document.getElementById("visoes");
  const visoes = D.visoes.visoes.filter((v) => v.ativa !== false);
  if (visoes.length === 0) caixa.append(el("p", { class: "nota" }, "Nenhuma visão ativa."));
  for (const v of visoes) {
    caixa.append(el("div", { class: "visao" },
      el("p", {}, el("b", {}, `Visão do analista sobre ${v.acao}: `),
        `${pct(v.diferenca_vs_equilibrio)} ao ano em relação ao equilíbrio, confiança de ${pct(v.confianca, 0)} `
        + `(${dataBR(v.data)}).`),
      el("p", {}, v.justificativa),
      el("p", { class: "fonte" }, `Fonte: ${v.fonte}`)));
  }

  const comVisao = new Set(visoes.map((v) => v.acao));
  const retornos = b.retornos_esperados_acima_cdi;
  const nomesRetorno = Object.keys(retornos);
  const nomesCarteira = Object.keys(b.carteiras);
  const tabela = document.getElementById("tabela-bl");
  tabela.append(el("thead", {},
    el("tr", {}, el("th", {}, ""),
      el("th", { colspan: nomesRetorno.length, style: "text-align:center" }, "Retorno esperado acima do CDI (a.a.)"),
      el("th", { colspan: nomesCarteira.length, style: "text-align:center" },
        "Peso na carteira de melhor risco/retorno")),
    el("tr", {}, el("th", {}, "Ação"), nomesRetorno.map((n) => el("th", {}, n.replace(/\s*\(.*\)/, ""))),
      nomesCarteira.map((n) => el("th", {}, n)))));
  const corpo = el("tbody");
  for (const acao of Object.keys(retornos[nomesRetorno[0]])) {
    corpo.append(linhaTabela([
      el("td", {}, acao, el("span", { class: "empresa" }, empresa(acao))),
      ...nomesRetorno.map((n) => el("td", { class: sinal(retornos[n][acao]) }, pct(retornos[n][acao]))),
      ...nomesCarteira.map((n) => barraDePeso(b.carteiras[n][acao], D.escopo.regras.peso_maximo,
        n === "BL com visões" ? "#6a1b9a" : "#9e9e9e")),
    ], comVisao.has(acao) ? { class: "destaque" } : {}));
  }
  tabela.append(corpo);
}

function secaoBacktest() {
  const bt = D.backtest;
  const bl = D.backtest_bl;
  document.getElementById("backtest-nota").textContent =
    `Quanto teria virado R$ 1 investido em ${dataBR(bt.periodo.inicio)}, rebalanceando todo mês só com dados `
    + `do passado (teste de não olhar o futuro: ${bt.teste_nao_olhar_futuro}) e pagando `
    + `${pct(bt.regras.custo_transacao)} por operação, até ${dataBR(bt.periodo.fim)}.`;

  const datas = bt.acumulado_semanal.datas;
  const posicaoBL = new Map(bl.datas_semanais.map((d, i) => [d, i]));
  const serieBL = datas.map((d) => (posicaoBL.has(d) ? bl.acumulado_semanal["BL + momento"][posicaoBL.get(d)] : null));
  const conjuntos = Object.entries(SERIES_BACKTEST).map(([chave, s]) => ({
    label: s.titulo, borderColor: s.cor, backgroundColor: s.cor, pointRadius: 0, spanGaps: true,
    borderWidth: ["IBOV", "CDI", "pesos_iguais"].includes(chave) ? 1.3 : 2.2,
    data: chave === "BL + momento" ? serieBL : bt.acumulado_semanal[chave],
  }));
  new Chart(document.getElementById("grafico-backtest"), {
    type: "line",
    data: { labels: datas, datasets: conjuntos },
    options: {
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 12, callback: (v, i) => datas[i].slice(0, 4) } },
        y: { type: "logarithmic", title: { display: true, text: "Valor de R$ 1 investido" },
          ticks: { callback: (v) => ([0.5, 1, 2, 3, 5, 10, 20, 30, 50].includes(v) ? `R$ ${num(v, 0)}` : "") } },
      },
      plugins: {
        tooltip: { callbacks: { title: (itens) => dataBR(itens[0].label),
          label: (ctx) => `${ctx.dataset.label}: R$ ${num(ctx.parsed.y)}` } },
      },
    },
  });

  const linhas = Object.keys(SERIES_BACKTEST).map((chave) => {
    const m = chave === "BL + momento" ? bl.medidas["BL + momento"] : bt.medidas[chave];
    return [SERIES_BACKTEST[chave].titulo, m];
  });
  const tabela = document.getElementById("tabela-medidas");
  tabela.append(cabecalho(["Carteira", "Retorno a.a.", "Volatilidade", "Sharpe", "Pior queda", "Giro a.a."]));
  const corpo = el("tbody");
  for (const [titulo, m] of linhas) {
    const semGiro = titulo === "Ibovespa" || titulo === "CDI";
    corpo.append(linhaTabela([titulo, pct(m.retorno_anual), pct(m.volatilidade_anual), num(m.sharpe),
      el("td", { class: "negativo" }, pct(m.pior_queda)), semGiro ? "—" : pct(m.giro_anual, 0)]));
  }
  tabela.append(corpo);

  const anos = Object.keys(bt.anual);
  const nomes = Object.keys(bt.anual[anos[0]]);
  const anual = document.getElementById("tabela-anual");
  anual.append(cabecalho(["Ano", ...nomes]));
  const corpoAnual = el("tbody");
  for (const ano of anos) {
    corpoAnual.append(linhaTabela([ano, ...nomes.map((n) => el("td", { class: sinal(bt.anual[ano][n]) },
      pct(bt.anual[ano][n])))]));
  }
  anual.append(corpoAnual);
}

function secaoRadar() {
  const r = D.radar;
  document.getElementById("radar-nota").textContent =
    `Notícias dos últimos ${r.dias} dias até ${dataBR(r.data)}, classificadas pela IA e conferidas pelo código. `
    + "Saldo: fatos de relevância alta valem 2 pontos e média 1 (positivos somam, negativos subtraem); "
    + "reportagens repetidas do mesmo dia contam uma vez. z compara o saldo com o das outras ações. "
    + "A IA não altera visões nem pesos.";

  const tabela = document.getElementById("tabela-radar");
  tabela.append(cabecalho(["Ação", "Saldo", "z", "Fatos", "Reportagens", "Visão atual", "Alerta"]));
  const corpo = el("tbody");
  for (const [acao, a] of Object.entries(r.acoes)) {
    const selo = !a.alerta ? "" : el("span", { class: `selo ${a.alerta.startsWith("REVISAR") ? "revisar" : "considerar"}` },
      a.alerta);
    const linha = linhaTabela([
      el("td", {}, acao, el("span", { class: "empresa" }, empresa(acao))),
      el("td", { class: sinal(a.saldo) }, a.saldo), num(a.z, 1), a.fatos, a.reportagens,
      a.visao === null ? "—" : `${pct(a.visao, 0)} a.a.`, el("td", { class: "texto" }, selo),
    ], { class: a.noticias.length ? "clicavel" : null });
    corpo.append(linha);
    if (!a.noticias.length) continue;

    const lista = el("ul", {}, a.noticias.map((n) => el("li", {},
      el("b", { class: sinal(n.efeito === "positivo" ? 1 : -1) }, `${n.relevancia}, ${n.efeito}`), " ",
      /^https?:\/\//.test(n.link) ? el("a", { href: n.link, target: "_blank", rel: "noopener" }, n.titulo) : n.titulo,
      el("div", { class: "meta" }, `${dataBR(n.data)} · ${n.fonte}`
        + (n.repeticoes ? ` · +${n.repeticoes} reportagens do mesmo fato` : "")
        + (n.motivo ? ` · IA: ${n.motivo}` : "")))));
    const detalhe = el("tr", { class: "detalhe", hidden: "" }, el("td", { colspan: "7" }, lista));
    linha.addEventListener("click", () => { detalhe.hidden = !detalhe.hidden; });
    corpo.append(detalhe);
  }
  tabela.append(corpo);
}

function secaoConferencias() {
  const lista = document.getElementById("lista-conferencias");
  const ok = (texto) => el("span", { class: texto === "OK" ? "ok" : "negativo" }, texto);
  lista.append(
    el("li", {}, "Fronteira (pesos dentro das regras, fórmula fechada da menor variância): ",
      ok(D.fronteira.conferencias)),
    el("li", {}, "Black-Litterman (equilíbrio e combinação com as visões): ", ok(D.black_litterman.conferencias)),
    el("li", {}, "Backtest, teste de não olhar o futuro: ", ok(D.backtest.teste_nao_olhar_futuro)),
    el("li", {}, "Backtest com Black-Litterman, teste de não olhar o futuro: ",
      ok(D.backtest_bl.teste_nao_olhar_futuro)),
    el("li", {}, `Painel gerado em ${dataBR(D.gerado_em)}. Última atualização de cada arquivo: `
      + Object.entries(D.atualizado_em).map(([nome, quando]) => `${nome} ${dataBR(quando)}`).join(" · ")));
}

// ---------- início ----------

if (!D) {
  document.getElementById("sem-dados").hidden = false;
} else if (typeof Chart === "undefined") {
  document.getElementById("avisos").append(el("div", { class: "aviso erro" },
    "Não consegui carregar a biblioteca de gráficos (Chart.js). Confira a conexão com a internet."));
} else {
  avisos();
  secaoHoje();
  secaoBlackLitterman();
  secaoBacktest();
  secaoRadar();
  secaoConferencias();
}