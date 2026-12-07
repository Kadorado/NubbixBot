"""Punto de entrada: python -m src.main "consulta" [--provider mock|openai|anthropic]"""
import sys

from src.entrypoints.cli import main

if __name__ == "__main__":
    sys.exit(main())
