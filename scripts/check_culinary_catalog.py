"""Validate the actual resource, including a packaged copy when specified."""
import argparse
from pathlib import Path
from app.culinary import load_catalog
from app.resources import resource_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('path', nargs='?', type=Path,
                        default=resource_path('assets/culinary_catalog.json'))
    args = parser.parse_args()
    try:
        load_catalog(args.path, report=True)
    except Exception as exc:
        print(f'Validación FALLIDA: {type(exc).__name__}: {exc}', flush=True)
        raise


if __name__ == '__main__':
    main()
