"""Avisa no Telegram quando a Epic libera um jogo grátis novo.

Uso: python avisar.py            envia os jogos ainda não avisados
     python avisar.py --mostrar  só mostra a mensagem, não envia nem grava
"""
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = ("https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
       "?locale=pt-BR&country=BR&allowCountries=BR")
PAGINA = "https://store.epicgames.com/pt-BR/free-games"
AVISADOS = Path(__file__).with_name("avisados.json")
BRASILIA = timezone(timedelta(hours=-3))


def data(texto):
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def link(jogo):
    mapas = (jogo.get("offerMappings") or []) + ((jogo.get("catalogNs") or {}).get("mappings") or [])
    slug = next((m["pageSlug"] for m in mapas if m.get("pageSlug")), None) or jogo.get("productSlug")
    if not isinstance(slug, str) or not slug or slug == "[]":
        return PAGINA
    return "https://store.epicgames.com/pt-BR/p/" + slug.removesuffix("/home")


def jogos_gratis(resposta, agora):
    """Jogos com 100% de desconto valendo agora."""
    achados = []
    for jogo in resposta["data"]["Catalog"]["searchStore"]["elements"]:
        preco = ((jogo.get("price") or {}).get("totalPrice") or {}).get("discountPrice")
        if preco != 0:
            continue
        for grupo in (jogo.get("promotions") or {}).get("promotionalOffers") or []:
            for oferta in grupo["promotionalOffers"]:
                gratis = oferta["discountSetting"].get("discountPercentage") == 0
                if gratis and data(oferta["startDate"]) <= agora < data(oferta["endDate"]):
                    achados.append({
                        "chave": f"{jogo['id']}|{oferta['startDate']}",
                        "titulo": jogo["title"],
                        "fim": oferta["endDate"],
                        "link": link(jogo),
                    })
    return list({j["chave"]: j for j in achados}.values())


def mensagem(jogos):
    linhas = ["🎮 <b>Jogo grátis na Epic!</b>" if len(jogos) == 1 else "🎮 <b>Jogos grátis na Epic!</b>"]
    for j in jogos:
        fim = data(j["fim"]).astimezone(BRASILIA)
        linhas.append(f"\n<b>{html.escape(j['titulo'])}</b>\n"
                      f"Resgate até {fim:%d/%m às %H:%M}\n"
                      f"<a href=\"{html.escape(j['link'])}\">Resgatar</a>")
    linhas.append(f"\n<a href=\"{PAGINA}\">Ver todos os grátis</a>")
    return "\n".join(linhas)


def enviar(texto):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    corpo = json.dumps({"chat_id": chat, "text": texto, "parse_mode": "HTML",
                        "link_preview_options": {"is_disabled": True}}).encode()
    pedido = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", corpo,
                                    {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(pedido, timeout=30).read()
    except urllib.error.HTTPError as erro:
        sys.exit(f"O Telegram recusou a mensagem ({erro.code}): {erro.read().decode()}")


def main():
    with urllib.request.urlopen(API, timeout=30) as r:
        atuais = jogos_gratis(json.load(r), datetime.now(timezone.utc))
    if "--mostrar" in sys.argv:
        print(mensagem(atuais) if atuais else "Nenhum jogo grátis agora.")
        return
    avisados = json.loads(AVISADOS.read_text(encoding="utf-8")) if AVISADOS.exists() else []
    novos = [j for j in atuais if j["chave"] not in avisados]
    if not novos:
        print("Nada novo.")
        return
    enviar(mensagem(novos))
    avisados = (avisados + [j["chave"] for j in novos])[-100:]
    AVISADOS.write_text(json.dumps(avisados, indent=1) + "\n", encoding="utf-8")
    print("Avisado:", ", ".join(j["titulo"] for j in novos))


if __name__ == "__main__":
    main()
