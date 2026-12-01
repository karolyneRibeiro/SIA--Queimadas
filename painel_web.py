"""Abre a versão local de consulta do painel no navegador."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Abre o monitoramento web SIA-Queimadas.")
    parser.add_argument("--port", type=int, default=8765, help="Porta local (padrão: 8765).")
    parser.add_argument("--check", action="store_true", help="Verifica as dependências e o fundo.")
    args = parser.parse_args()

    server_dir = Path(__file__).resolve().parent / "server"
    sys.path.insert(0, str(server_dir))
    import flet as ft
    import flet_web  # noqa: F401 — dependência necessária à execução no navegador.
    import flet_console

    if not (flet_console.ASSETS_DIR / "wildfire-reference.jpeg").is_file():
        parser.error("Imagem de fundo não encontrada em server/assets.")
    if args.check:
        print("Painel web pronto para abrir em http://127.0.0.1:" + str(args.port))
        return

    ft.run(
        flet_console.make_main(public_web=True),
        view=ft.AppView.WEB_BROWSER,
        host="127.0.0.1",
        port=args.port,
        assets_dir=str(flet_console.ASSETS_DIR),
    )


if __name__ == "__main__":
    main()
