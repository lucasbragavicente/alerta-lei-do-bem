"""
Monitor de novos lotes da Lei do Bem (MCTI).

Confere as páginas do MCTI, identifica links/títulos que mencionam "lote",
compara com o que já foi visto (state.json) e envia e-mail quando aparece algo novo.
"""

import hashlib
import json
import os
import re
import smtplib
import sys
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

PAGES = [
    "https://www.gov.br/mcti/pt-br/acompanhe-o-mcti/lei-do-bem",
    "https://www.gov.br/mcti/pt-br/acompanhe-o-mcti/lei-do-bem/paginas/lotes",
]

# Palavra-chave que identifica um lote (ex.: "Lote 12", "lote de pareceres", etc.)
KEYWORD = re.compile(r"\blotes?\b", re.IGNORECASE)

STATE_FILE = Path(__file__).parent / "state.json"
MAX_FAILS_BEFORE_ALERT = 6  # avisa por e-mail se o site ficar bloqueado por várias execuções

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9",
}


class BlockedError(Exception):
    pass


def looks_blocked(html: str) -> bool:
    markers = ["testing whether you are a human", "What code is in the image", "support ID is"]
    return any(m.lower() in html.lower() for m in markers)


def fetch_requests(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=40)
    r.raise_for_status()
    return r.text


def fetch_browser(url: str) -> str:
    """Plano B: navegador real (Playwright), que passa por alguns bloqueios simples."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=HEADERS["User-Agent"], locale="pt-BR")
        page.goto(url, wait_until="networkidle", timeout=60000)
        html = page.content()
        browser.close()
        return html


def fetch(url: str) -> str:
    try:
        html = fetch_requests(url)
        if not looks_blocked(html):
            return html
        print(f"[aviso] bloqueio detectado via requests em {url}; tentando navegador")
    except Exception as e:  # noqa: BLE001
        print(f"[aviso] requests falhou em {url}: {e}; tentando navegador")
    html = fetch_browser(url)
    if looks_blocked(html):
        raise BlockedError(url)
    return html


def extract_lotes(html: str, base_url: str) -> dict:
    """Retorna {id: {"titulo": ..., "url": ...}} para cada item que menciona 'lote'."""
    soup = BeautifulSoup(html, "html.parser")
    # Ignora menu, rodapé e cabeçalho para evitar falsos positivos
    for tag in soup.select("header, footer, nav, #portal-footer, #portal-header, .portal-header"):
        tag.decompose()
    content = soup.select_one("#parent-fieldname-text, #content-core, #content, main, article") or soup

    found = {}
    for a in content.find_all("a", href=True):
        text = " ".join(a.get_text(" ", strip=True).split())
        title_attr = a.get("title", "")
        if not (KEYWORD.search(text) or KEYWORD.search(title_attr)):
            continue
        url = urljoin(base_url, a["href"]).split("#")[0]
        if url.rstrip("/") in [p.rstrip("/") for p in PAGES]:
            continue  # link para a própria página de lotes não é um lote novo
        key = hashlib.sha1(url.encode()).hexdigest()[:16]
        found[key] = {"titulo": text or title_attr or url, "url": url}
    return found


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"seen": {}, "fails": 0, "initialized": False}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def send_email(subject: str, body: str) -> None:
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT") or "465")
    # Aceita os nomes de secrets antigos do repositório (GMAIL_*) ou os novos (SMTP_*)
    user = (os.environ.get("GMAIL_ADDRESS") or os.environ["SMTP_USER"]).strip()
    # Senha de app do Google: remove espaços e quebras de linha coladas por engano
    password = "".join((os.environ.get("GMAIL_APP_PASSWORD") or os.environ["SMTP_PASSWORD"]).split())
    to_raw = os.environ.get("RECIPIENT_EMAILS") or os.environ["EMAIL_TO"]
    to = [x.strip() for x in to_raw.split(",") if x.strip()]

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = ", ".join(to)

    print(f"[info] enviando via {host}:{port} como {user[:3]}***; senha com {len(password)} caracteres")
    try:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            s.login(user, password)
            s.sendmail(user, to, msg.as_string())
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as e:
        raise SystemExit(
            f"[erro] o Gmail recusou o login ({e}).\n"
            "Confira: GMAIL_ADDRESS é o Gmail completo; GMAIL_APP_PASSWORD é uma senha de APP "
            "(16 letras, criada em https://myaccount.google.com/apppasswords), não a senha normal; "
            "a conta tem verificação em 2 etapas ativa."
        ) from e
    print(f"[ok] e-mail enviado para {to}")


def main() -> int:
    state = load_state()
    current = {}
    errors = []

    for url in PAGES:
        try:
            current.update(extract_lotes(fetch(url), url))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url}: {e.__class__.__name__} {e}")

    if errors and not current:
        state["fails"] = state.get("fails", 0) + 1
        print("[erro] nenhuma página lida:", *errors, sep="\n  ")
        if state["fails"] == MAX_FAILS_BEFORE_ALERT:
            send_email(
                "[Lei do Bem] Monitor sem acesso ao site do MCTI",
                "O monitor não conseguiu ler as páginas do MCTI nas últimas "
                f"{MAX_FAILS_BEFORE_ALERT} tentativas (provável bloqueio anti-robô).\n\n"
                + "\n".join(errors)
                + "\n\nConfira manualmente: " + PAGES[1],
            )
        save_state(state)
        return 0  # não falha o workflow; o aviso já foi tratado

    state["fails"] = 0
    new = {k: v for k, v in current.items() if k not in state["seen"]}

    if not state.get("initialized"):
        # Primeira execução: registra o que já existe sem disparar e-mail em massa
        print(f"[init] {len(current)} itens registrados como já existentes")
        state["initialized"] = True
    elif new:
        lines = [f"- {v['titulo']}\n  {v['url']}" for v in new.values()]
        body = (
            f"Foram encontrados {len(new)} novo(s) item(ns) de lote da Lei do Bem no site do MCTI:\n\n"
            + "\n\n".join(lines)
            + f"\n\nPágina de lotes: {PAGES[1]}\n"
            + f"Verificado em {datetime.now(ZoneInfo('America/Sao_Paulo')).strftime('%d/%m/%Y %H:%M')}"
        )
        send_email(f"[Lei do Bem] Novo lote publicado ({len(new)})", body)
    else:
        print(f"[ok] nada novo ({len(current)} itens conhecidos)")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for k, v in new.items():
        state["seen"][k] = {**v, "visto_em": now}
    save_state(state)
    return 0


if __name__ == "__main__":
    if "--test-email" in sys.argv:
        send_email("[Lei do Bem] Teste do monitor", "Se você recebeu isto, o envio de e-mail está funcionando.")
    else:
        sys.exit(main())
