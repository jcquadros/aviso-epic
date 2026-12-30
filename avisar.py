"""Avisa no Telegram quando a Epic libera um jogo grátis novo.

Uso: python avisar.py            envia os jogos ainda não avisados
     python avisar.py --mostrar  só mostra a mensagem, não envia nem grava
"""
import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = ("https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
       "?locale=pt-BR&country=BR&allowCountries=BR")
STEAM = "https://store.steampowered.com"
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


def imagem(jogo):
    fotos = {f["type"]: f["url"] for f in jogo.get("keyImages") or []}
    return next((fotos[t] for t in ("OfferImageWide", "DieselStoreFrontWide", "OfferImageTall", "Thumbnail")
                 if fotos.get(t)), None)


def descricao(jogo):
    texto = (jogo.get("description") or "").strip()
    return None if normal(texto) == normal(jogo["title"]) else texto or None


def preco_epic(jogo):
    # Nos presentes de fim de ano a Epic manda o preço original zerado.
    total = jogo["price"]["totalPrice"]
    return total["fmtPrice"]["originalPrice"].replace("\xa0", " ") if total.get("originalPrice") else None


def normal(titulo):
    """Título só com letras e números, para comparar Epic e Steam."""
    sem_marca = re.sub("[™®©]", "", titulo)
    sem_acento = unicodedata.normalize("NFKD", sem_marca).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", sem_acento.lower())


def baixar(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def completar(jogo):
    """Junta gênero, descrição em português, imagem e preço da Steam, se o jogo existir lá.

    É só um extra: se a Steam falhar, o aviso sai com o que a Epic informou.
    """
    try:
        busca = urllib.parse.urlencode({"term": jogo["titulo"], "l": "brazilian", "cc": "BR"})
        itens = baixar(f"{STEAM}/api/storesearch/?{busca}")["items"]
        achado = next((i["id"] for i in itens if normal(i["name"]) == normal(jogo["titulo"])), None)
        if achado is None:
            return
        ficha = baixar(f"{STEAM}/api/appdetails?appids={achado}&l=brazilian&cc=BR")[str(achado)]
        if not ficha.get("success"):
            return
        ficha = ficha["data"]
        jogo["generos"] = [g["description"] for g in ficha.get("genres") or []]
        jogo["descricao"] = html.unescape(ficha.get("short_description") or "") or jogo["descricao"]
        jogo["imagem"] = jogo["imagem"] or ficha.get("header_image")
        centavos = (ficha.get("price_overview") or {}).get("initial")
        if not jogo["preco"] and centavos:
            jogo["preco"] = f"R$ {centavos // 100},{centavos % 100:02d} na Steam"
    except (OSError, ValueError, KeyError, TypeError) as erro:
        print(f"Sem dados da Steam para {jogo['titulo']}: {erro!r}")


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
                        "imagem": imagem(jogo),
                        "descricao": descricao(jogo),
                        "preco": preco_epic(jogo),
                    })
    return list({j["chave"]: j for j in achados}.values())


def mensagem(jogo):
    fim = data(jogo["fim"]).astimezone(BRASILIA)
    linhas = ["🎮 <b>Jogo grátis na Epic!</b>", "", f"<b>{html.escape(jogo['titulo'])}</b>"]
    if jogo.get("generos"):
        linhas.append("🏷️ " + html.escape(", ".join(jogo["generos"])))
    if jogo.get("preco"):
        linhas.append(f"💰 Preço normal: {html.escape(jogo['preco'])}")
    linhas.append(f"⏰ Resgate até {fim:%d/%m às %H:%M}")
    if jogo.get("descricao"):
        texto = jogo["descricao"]
        # A legenda de foto no Telegram aceita até 1024 caracteres.
        texto = texto if len(texto) <= 500 else texto[:499].rstrip() + "…"
        linhas += ["", html.escape(texto)]
    linhas += ["", f"<a href=\"{html.escape(jogo['link'])}\">Resgatar</a> · "
                   f"<a href=\"{PAGINA}\">Ver todos os grátis</a>"]
    return "\n".join(linhas)


def telegram(metodo, **dados):
    corpo = json.dumps({"chat_id": os.environ["TELEGRAM_CHAT_ID"], "parse_mode": "HTML", **dados}).encode()
    pedido = urllib.request.Request(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{metodo}",
                                    corpo, {"Content-Type": "application/json"})
    urllib.request.urlopen(pedido, timeout=60).read()


def enviar(jogo):
    texto = mensagem(jogo)
    if jogo.get("imagem"):
        try:
            telegram("sendPhoto", photo=jogo["imagem"], caption=texto)
            return
        except urllib.error.HTTPError as erro:
            print(f"A imagem não foi aceita ({erro.code}): {erro.read().decode()}. Enviando só o texto.")
    try:
        telegram("sendMessage", text=texto, link_preview_options={"is_disabled": True})
    except urllib.error.HTTPError as erro:
        sys.exit(f"O Telegram recusou a mensagem ({erro.code}): {erro.read().decode()}")


def main():
    atuais = jogos_gratis(baixar(API), datetime.now(timezone.utc))
    mostrar = "--mostrar" in sys.argv
    avisados = json.loads(AVISADOS.read_text(encoding="utf-8")) if AVISADOS.exists() else []
    novos = atuais if mostrar else [j for j in atuais if j["chave"] not in avisados]
    if not novos:
        print("Nada novo.")
    for jogo in novos:
        completar(jogo)
        if mostrar:
            print(f"[imagem: {jogo['imagem']}]\n{mensagem(jogo)}\n")
            continue
        enviar(jogo)
        # Grava a cada envio, para não repetir se o próximo falhar.
        avisados = (avisados + [jogo["chave"]])[-100:]
        AVISADOS.write_text(json.dumps(avisados, indent=1) + "\n", encoding="utf-8")
        print("Avisado:", jogo["titulo"])


if __name__ == "__main__":
    main()
