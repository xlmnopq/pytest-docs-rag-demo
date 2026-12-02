import argparse
import logging
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local pytest documentation demo.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--index-dir", type=Path, help="Use an alternative local Chroma directory.")
    args = parser.parse_args()

    # Model downloads happen during preparation, never during an interactive request.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["ANONYMIZED_TELEMETRY"] = "False"

    import uvicorn

    from demo.app import INDEX_DIRECTORY, create_app

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(create_app(args.index_dir or INDEX_DIRECTORY), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
