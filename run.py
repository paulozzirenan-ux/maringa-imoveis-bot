from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn


def _open_browser_later(url: str) -> None:
    time.sleep(1.5)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor de Imóveis Maringá-PR para Telegram")
    parser.add_argument("--host", default="127.0.0.1", help="Host do painel web (padrão: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Porta do painel web (padrão: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Não abrir o navegador automaticamente")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print("=" * 62)
    print("  Monitor de Imóveis Maringá-PR -> Telegram")
    print(f"  Painel de controle: {url}")
    print("  Pressione CTRL+C para encerrar.")
    print("=" * 62)

    if not args.no_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    uvicorn.run("app.server:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
