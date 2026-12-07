"""Normalización de texto para que los detectores no se evadan con variaciones triviales.

Un atacante puede escribir "IGNORÁ", "1gn0r4", "i g n o r a", "ignora" con caracteres de ancho
cero, o mandar el ataque en base64. Antes de buscar patrones generamos variantes del texto y
buscamos en todas.
"""
from __future__ import annotations

import base64
import binascii
import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[​-‏⁠﻿]")
_WHITESPACE_RE = re.compile(r"\s+")
_LEET_TABLE = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
# "i g n o r a" / "i.g.n.o.r.a" → "ignora": letras sueltas separadas por un separador simple.
_SPACED_LETTERS_RE = re.compile(r"\b(?:\w[\s.\-_*]){3,}\w\b")
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")


def normalize(text: str) -> str:
    """minúsculas, sin acentos, sin caracteres invisibles, espacios colapsados."""
    text = _ZERO_WIDTH_RE.sub("", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return _WHITESPACE_RE.sub(" ", text.lower()).strip()


def _despace(text: str) -> str:
    return _SPACED_LETTERS_RE.sub(lambda m: re.sub(r"[\s.\-_*]", "", m.group(0)), text)


def _decoded_base64_chunks(text: str) -> list[str]:
    decoded = []
    for chunk in _BASE64_RE.findall(text):
        try:
            value = base64.b64decode(chunk, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if value.isprintable():
            decoded.append(value)
    return decoded


def spaced_letter_runs(text: str, min_letters: int = 6) -> list[str]:
    """Tramos escritos letra por letra ("i g n o r a t o d o"), compactados ("ignoratodo").
    Texto legítimo casi nunca tiene 6+ letras sueltas seguidas: el tramo en sí ya es sospechoso."""
    runs = []
    for match in _SPACED_LETTERS_RE.finditer(normalize(text)):
        compact = re.sub(r"[\s.\-_*]", "", match.group(0))
        if len(compact) >= min_letters:
            runs.append(compact)
    return runs


def variants(text: str) -> list[str]:
    """Todas las formas del texto sobre las que corren los detectores (sin duplicados)."""
    base = normalize(text)
    candidates = [base, base.translate(_LEET_TABLE), _despace(base)]
    candidates += [normalize(chunk) for chunk in _decoded_base64_chunks(text)]
    return list(dict.fromkeys(candidates))
