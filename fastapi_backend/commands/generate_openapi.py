"""Write the API's OpenAPI schema to a file so the frontend can generate types from it.

Usage (from fastapi_backend/):
    uv run python -m commands.generate_openapi
    uv run python -m commands.generate_openapi --output ../nextjs-frontend/openapi.json
"""

import argparse
import json
from pathlib import Path

from app.main import create_app

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "nextjs-frontend" / "openapi.json"

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    
    schema = create_app().openapi()
    output: Path = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"OpenAPI schema written to {output}")


if __name__ == "__main__":
    main()