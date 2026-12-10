"""Fixa as actions dos workflows pelo SHA do commit (com a tag em comentário).

Uso: ``python scripts/fixar_actions.py`` na raiz. Atualize o dicionário ``PINS`` ao subir de versão
(``gh api repos/<dono>/<repo>/commits/<tag> --jq .sha``).
"""

from __future__ import annotations

import re
from pathlib import Path

PINS = {
    "actions/checkout": ("v7.0.1", "3d3c42e5aac5ba805825da76410c181273ba90b1"),
    "actions/setup-node": ("v7.2.0", "8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce"),
    "actions/setup-python": ("v7.1.0", "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"),
    "actions/upload-artifact": ("v7.0.2", "cf430e030ddbb5b0abf93d22962f4752f3646cd9"),
    "astral-sh/setup-uv": ("v10.4.1", "2a39bcff78b189a5800d31cfcf0205c7a3e8381e"),
    "aquasecurity/setup-trivy": ("v0.3.1", "81e514348e19b6112ce2a7e3ecbafe19c1e1f567"),
    "actions/setup-go": ("v7.1.0", "d8cbb8045d7f43706b9177cceb36c1f91a6644d5"),
}
RE_USES = re.compile(r"uses: ([\w.-]+/[\w.-]+)@[\w.-]+(?:\s+#.*)?$", re.M)


def fixar(texto: str) -> str:
    """Troca ``dono/repo@qualquer`` por ``dono/repo@<sha> # <tag>`` para as actions conhecidas."""

    def troca(m: re.Match[str]) -> str:
        nome = m.group(1)
        if nome not in PINS:
            return m.group(0)
        tag, sha = PINS[nome]
        return f"uses: {nome}@{sha} # {tag}"

    return RE_USES.sub(troca, texto)


def main() -> None:
    """Reescreve os workflows do repositório e os modelos."""
    raiz = Path(__file__).resolve().parents[1]
    for arquivo in [*raiz.glob(".github/workflows/*.yml"), *raiz.glob("templates/workflows/*.yml")]:
        novo = fixar(arquivo.read_text(encoding="utf-8"))
        arquivo.write_text(novo, encoding="utf-8", newline="\n")
        print(arquivo.relative_to(raiz))


if __name__ == "__main__":
    main()
