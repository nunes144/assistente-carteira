"""Fase 6, etapa 1: coleta as notícias recentes de cada ação da carteira (Google News).

Para cada ação do escopo, busca no Google News (formato RSS) o texto definido em config/radar.json, nos
últimos N dias. Junta tudo, remove repetidas (a mesma manchete aparece em buscas diferentes) e as já
coletadas em execuções anteriores, e grava as novas para a triagem com IA (etapa 2).

Para não ser bloqueado pelo Google (erro 429, "muitas requisições"), espera alguns segundos entre uma
busca e outra e, se for bloqueado, espera mais e tenta de novo.

Cada notícia guarda: ação, título, fonte, data, link. Só o título e a fonte são usados depois: o texto que
a IA vai ler e citar é o título (o código confere a citação nele). Não usa IA.

Lê: config/escopo.json e config/radar.json. Grava (em data/radar/, que não vai para o GitHub):
  noticias_novas.json   as notícias desta execução que ainda não tinham sido vistas
  vistas.json           o identificador de todas as notícias já coletadas

Uso:
    python src/coletar_noticias.py
"""
import email.utils
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

PASTA = "data/radar"
URL = "https://news.google.com/rss/search?q={busca}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
PAUSA_ENTRE_BUSCAS = 3          # segundos
ESPERAS_SE_BLOQUEADO = [15, 45]  # segundos antes da 2ª e da 3ª tentativa


def identificador(titulo, fonte):
    """A mesma manchete na mesma fonte é a mesma notícia, ainda que o link mude."""
    return hashlib.sha1(f"{titulo.strip().lower()}|{fonte.strip().lower()}".encode("utf-8")).hexdigest()[:16]


def ler_rss(texto_xml, acao, fontes_ignoradas):
    """Transforma o RSS do Google News numa lista de notícias."""
    noticias = []
    for item in ET.fromstring(texto_xml).iter("item"):
        titulo = (item.findtext("title") or "").strip()
        fonte = (item.findtext("source") or "").strip()
        if fonte and titulo.endswith(" - " + fonte):          # o Google acrescenta " - Fonte" ao título
            titulo = titulo[: -len(" - " + fonte)].strip()
        if not titulo or fonte in fontes_ignoradas:
            continue
        data = item.findtext("pubDate")
        data = email.utils.parsedate_to_datetime(data).date().isoformat() if data else None
        noticias.append({"id": identificador(titulo, fonte), "acao": acao, "titulo": titulo, "fonte": fonte,
                         "data": data, "link": item.findtext("link")})
    return noticias


def buscar(busca, dias):
    """Faz a busca; se o Google bloquear (429), espera e tenta de novo."""
    consulta = urllib.parse.quote(f"{busca} when:{dias}d")
    pedido = urllib.request.Request(URL.format(busca=consulta), headers={"User-Agent": "Mozilla/5.0"})
    for tentativa, espera in enumerate([0] + ESPERAS_SE_BLOQUEADO):
        if espera:
            print(f"    bloqueado pelo Google; esperando {espera} s (tentativa {tentativa + 1})...")
            time.sleep(espera)
        try:
            with urllib.request.urlopen(pedido, timeout=30) as resposta:
                return resposta.read()
        except urllib.error.HTTPError as erro:
            if erro.code != 429 or tentativa == len(ESPERAS_SE_BLOQUEADO):
                raise


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        acoes = [a["codigo"] for a in json.load(arquivo)["acoes"]]
    with open("config/radar.json", encoding="utf-8") as arquivo:
        config = json.load(arquivo)
    faltando = [a for a in acoes if a not in config["buscas"]]
    if faltando:
        raise SystemExit(f"Sem texto de busca em config/radar.json para: {', '.join(faltando)}")

    os.makedirs(PASTA, exist_ok=True)
    caminho_vistas = f"{PASTA}/vistas.json"
    vistas = set(json.load(open(caminho_vistas, encoding="utf-8"))) if os.path.exists(caminho_vistas) else set()

    novas, por_id, com_erro = [], {}, []
    print(f"Buscando notícias dos últimos {config['dias']} dias:")
    for i, acao in enumerate(acoes):
        if i:
            time.sleep(PAUSA_ENTRE_BUSCAS)
        try:
            noticias = ler_rss(buscar(config["buscas"][acao], config["dias"]), acao, set(config["fontes_ignoradas"]))
        except Exception as erro:
            print(f"  {acao}: erro na busca ({erro})")
            com_erro.append(acao)
            continue
        noticias = sorted(noticias, key=lambda n: n["data"] or "", reverse=True)[: config["maximo_por_acao"]]
        contagem = 0
        for n in noticias:
            if n["id"] in vistas:
                continue
            if n["id"] in por_id:                       # mesma manchete em duas buscas: guarda as duas ações
                if acao not in por_id[n["id"]]["acoes"]:
                    por_id[n["id"]]["acoes"].append(acao)
                continue
            n["acoes"] = [n.pop("acao")]
            por_id[n["id"]] = n
            novas.append(n)
            contagem += 1
        print(f"  {acao}: {len(noticias)} encontradas, {contagem} novas")

    with open(f"{PASTA}/noticias_novas.json", "w", encoding="utf-8") as arquivo:
        json.dump(novas, arquivo, ensure_ascii=False, indent=2)
    with open(caminho_vistas, "w", encoding="utf-8") as arquivo:
        json.dump(sorted(vistas | {n["id"] for n in novas}), arquivo)
    print(f"\nNotícias novas: {len(novas)} (gravadas em {PASTA}/noticias_novas.json)")
    if com_erro:
        print(f"Ações com erro (rode de novo mais tarde): {', '.join(com_erro)}")


if __name__ == "__main__":
    main()