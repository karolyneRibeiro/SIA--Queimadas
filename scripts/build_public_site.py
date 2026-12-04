"""Gera os arquivos do Static Site público para o Render."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "web"
OUTPUT = ROOT / "web-dist"


def main() -> None:
    api_url = os.getenv("PUBLIC_API_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(api_url)
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if (parsed.scheme != "https" and not local_http or not parsed.netloc or parsed.username or
            parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise SystemExit("PUBLIC_API_BASE_URL deve ser a origem HTTPS da API (HTTP só local).")
    image = ROOT / "server" / "assets" / "wildfire-web.png"
    if not image.is_file():
        raise SystemExit("Imagem pública ausente: server/assets/wildfire-web.png")
    OUTPUT.mkdir(exist_ok=True)
    for name in ("index.html", "app.css", "app.js", "demo.js"):
        shutil.copyfile(SOURCE / name, OUTPUT / name)
    shutil.copyfile(image, OUTPUT / "wildfire-web.png")
    (OUTPUT / "config.js").write_text(
        "window.SIA_CONFIG = {apiBaseUrl: " + json.dumps(api_url) + "};\n", encoding="utf-8")
    print(f"Site público gerado em {OUTPUT}")


if __name__ == "__main__":
    main()
