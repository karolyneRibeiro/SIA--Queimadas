"""Abre o painel Flet a partir da raiz do projeto."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Abre o painel administrativo SIA-Queimadas.")
    parser.add_argument("--check", action="store_true", help="Verifica se o painel pode ser importado.")
    args = parser.parse_args()

    server_dir = Path(__file__).resolve().parent / "server"
    sys.path.insert(0, str(server_dir))
    import flet_console

    if args.check:
        print("Painel Flet pronto para abrir.")
        return

    flet_console.ft.run(flet_console.make_main(), assets_dir=str(flet_console.ASSETS_DIR))


if __name__ == "__main__":
    main()
