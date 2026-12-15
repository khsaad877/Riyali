"""Entrypoint for running the Riyali web server."""

import os

from riyali.server import create_server


def main() -> None:
    host = os.environ.get("RIYALI_HOST", "127.0.0.1")
    port = int(os.environ.get("RIYALI_PORT", "8000"))
    db_path = os.environ.get("RIYALI_DB", "data/riyali.db")
    server = create_server((host, port), db_path=db_path)
    print(f"Riyali server running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
