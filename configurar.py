"""Liga o bot do Telegram ao repositório. Rodar uma vez: python configurar.py DONO/REPO

O token é digitado aqui, fica escondido na tela e vai direto para os segredos do GitHub.
"""
import getpass
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request


def telegram(token, metodo, **dados):
    pedido = urllib.request.Request(f"https://api.telegram.org/bot{token}/{metodo}",
                                    json.dumps(dados).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=40) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as erro:
        sys.exit(f"O Telegram recusou ({erro.code}). Confira o token e rode de novo.")


def main():
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        sys.exit("Uso: python configurar.py DONO/REPO")
    repo = sys.argv[1]
    # Usa a conta dona do repositório, mesmo que outra esteja ativa no gh.
    ambiente = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_TOKEN")}
    conta = subprocess.run(["gh", "auth", "token", "--user", repo.split("/")[0]],
                           env=ambiente, capture_output=True, text=True)
    if conta.returncode:
        sys.exit(f"A conta {repo.split('/')[0]} não está conectada no gh.")
    ambiente["GH_TOKEN"] = conta.stdout.strip()

    token = getpass.getpass("Cole o token do BotFather e aperte Enter (não aparece na tela): ").strip()
    bot = telegram(token, "getMe")["username"]
    print(f"\nBot encontrado. Abra https://t.me/{bot} no Telegram, toque em Iniciar e mande um oi.")
    print("Esperando sua mensagem (até 5 minutos)...")
    chat, limite = None, time.time() + 300
    while chat is None and time.time() < limite:
        for item in telegram(token, "getUpdates", timeout=20):
            conversa = item.get("message", {}).get("chat", {})
            if conversa.get("type") == "private":
                chat = conversa
    if chat is None:
        sys.exit("Nenhuma mensagem chegou. Rode de novo.")
    if input(f"Chegou mensagem de {chat.get('first_name')}. É você? (s/n) ").strip().lower() != "s":
        sys.exit("Cancelado, nada foi salvo.")

    for nome, valor in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", str(chat["id"]))):
        subprocess.run(["gh", "secret", "set", nome, "--repo", repo], input=valor.encode(),
                       env=ambiente, check=True)
    telegram(token, "sendMessage", chat_id=chat["id"],
             text="Pronto! Vou te avisar aqui quando a Epic liberar jogo grátis. 🎮")
    print("Tudo certo. Veja a mensagem de teste no Telegram.")


if __name__ == "__main__":
    main()
