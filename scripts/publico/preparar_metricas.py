"""Acrescenta o beacon e a CSP correspondente a um build público já pronto.

Só recebe o identificador PÚBLICO de coleta, nunca o API token de consulta.
Não configura a conta Cloudflare e não publica o build.
"""
import argparse
import re
from pathlib import Path


def preparar(pasta: Path, site_token: str):
    if not re.fullmatch(r"[a-fA-F0-9]{32}", site_token):
        raise ValueError("Informe o site_token público de 32 caracteres hexadecimais, não um API token.")
    index = pasta / "index.html"
    headers = pasta / "_headers"
    html, politica = index.read_text(), headers.read_text()
    if "cloudflareinsights" in html:
        raise ValueError("O build já contém um beacon. Gere novamente o build antes de preparar a coleta.")
    if "</body>" not in html:
        raise ValueError("Build sem fechamento de body.")
    if "script-src 'self';" not in politica or "connect-src 'self';" not in politica:
        raise ValueError("Política de segurança inesperada; revise antes de habilitar a coleta.")
    snippet = ('<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
               f'data-cf-beacon=\'{{"token":"{site_token}"}}\'></script>')
    html = html.replace("</body>", f"{snippet}\n</body>", 1)
    politica = politica.replace("script-src 'self';", "script-src 'self' https://static.cloudflareinsights.com/beacon.min.js;", 1)
    politica = politica.replace("connect-src 'self';", "connect-src 'self' https://cloudflareinsights.com/cdn-cgi/rum;", 1)
    index.write_text(html)
    headers.write_text(politica)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pasta", type=Path, help="Pasta do build estático, normalmente web/dist-publico")
    cli.add_argument("--site-token", required=True, help="Identificador PÚBLICO do beacon Web Analytics")
    args = cli.parse_args()
    try:
        preparar(args.pasta, args.site_token)
    except (ValueError, OSError) as e:
        cli.exit(1, f"Coleta não preparada: {e}\n")
    print("Coleta preparada no build local. Execute a guarda antes de publicar.")
