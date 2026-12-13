"""Mapa da estrutura de pastas e arquivos do projeto e movimentação conforme um plano.

``mapear`` e ``conferir`` só leem. ``mover`` só simula; grava com ``--aplicar``, usando ``git mv`` quando há git.
O script não edita conteúdo: ``conferir`` aponta as referências que o agente precisa corrigir. Só biblioteca
padrão (Python 3.11+).

Plano (TOML), com caminhos relativos à raiz, de arquivos ou pastas::

    [[mover]]
    de = "src/utils.py"
    para = "src/comum/texto.py"

Uso: ``python estrutura.py mapear [raiz]`` | ``conferir <plano> [raiz]`` | ``mover <plano> [raiz] [--aplicar]``
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tomllib
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

LIMITE_BYTES = 1_000_000
LIMITE_LINHAS, LIMITE_ARQUIVOS, LIMITE_NIVEIS = 400, 15, 5
IGNORADAS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "target", "coverage", ".next",
    ".skills-kit",
}
NOMES_VAGOS = {"utils", "util", "helpers", "helper", "misc", "common", "comum", "diversos", "outros", "old", "novo"}
EXTENSOES = ("ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "json", "css", "scss", "vue", "svelte")
# Em TypeScript com ESM, o import escrito ``.js`` aponta para o arquivo ``.ts``.
FONTES_DE = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
RE_CAMINHO = re.compile(r"(?<![\w@:/.\-])(?:\.{1,2}/)*[\w.\-\[\]@]+(?:/[\w.\-\[\]@]+)*/?")
RE_PY_FROM = re.compile(r"^\s*from\s+(\.*[\w.]*)\s+import\s+\(?\s*([\w, ]*)")
RE_PY_IMPORT = re.compile(r"^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)")


class Erro(Exception):
    """Plano ou pasta que não dá para usar."""


def git(raiz: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    """Roda o git na raiz; ``None`` se não houver git."""
    # Caminho absoluto: no Windows, um ``git.exe`` do repositório analisado não pode rodar.
    exe = shutil.which("git")
    if not exe or Path(exe).resolve().is_relative_to(raiz.resolve()):
        return None
    return subprocess.run(
        [exe, "-C", str(raiz), "-c", "core.quotepath=off", "-c", "core.fsmonitor=false", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def listar(raiz: Path) -> list[str]:
    """Arquivos do projeto (caminhos com ``/``), sem o que o git ignora nem as pastas geradas."""
    r = git(raiz, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if r is not None and r.returncode == 0:
        nomes = [n for n in r.stdout.split("\0") if n and os.path.lexists(raiz / n)]
    else:
        nomes = []
        for atual, pastas, arquivos in os.walk(raiz):
            pastas[:] = [p for p in pastas if p not in IGNORADAS]
            nomes += [(Path(atual) / a).relative_to(raiz).as_posix() for a in arquivos]
    return sorted(n for n in set(nomes) if not IGNORADAS.intersection(n.split("/")[:-1]))


def ler(caminho: Path) -> str:
    """Texto do arquivo; vazio se for binário, grande demais ou ilegível."""
    try:
        if caminho.is_symlink() or caminho.stat().st_size > LIMITE_BYTES:
            return ""
        dados = caminho.read_bytes()
    except OSError:
        return ""
    return "" if b"\0" in dados else dados.decode("utf-8-sig", errors="replace")


# --- referências ---


def resolver_caminho(origem: str, texto: str, universo: set[str]) -> str | None:
    """O arquivo ou pasta que ``texto``, escrito em ``origem``, indica."""
    bases = [posixpath.dirname(origem)]
    if not texto.startswith("."):
        bases.insert(0, "")
    elif not texto.startswith(("./", "../")):
        bases.append("")  # ``.github/...`` é relativo à raiz
    for base in bases:
        alvo = posixpath.normpath(posixpath.join(base, texto))
        if alvo in (".", "..") or alvo.startswith(("../", "/")):
            continue
        tronco, ext = posixpath.splitext(alvo)
        candidatos = [alvo, *(f"{alvo}.{e}" for e in EXTENSOES), *(tronco + f for f in FONTES_DE.get(ext, ()))]
        candidatos += [f"{alvo}/index.{e}" for e in EXTENSOES]
        achado = next((c for c in candidatos if c in universo), None)
        if achado:
            return achado
    return None


def resolver_modulo(origem: str, modulo: str, universo: set[str]) -> str | None:
    """O arquivo de um módulo Python (``a.b`` ou relativo, ``..a``)."""
    nome = modulo.lstrip(".")
    pontos = len(modulo) - len(nome)
    partes = nome.split(".") if nome else []
    if pontos:
        pasta = origem.split("/")[:-1]
        if pontos - 1 > len(pasta):
            return None
        bases = ["/".join(pasta[: len(pasta) - (pontos - 1)])]
    else:
        bases = ["", "src", posixpath.dirname(origem)]
    for base in bases:
        alvo = "/".join([p for p in (base, *partes) if p])
        for candidato in (f"{alvo}.py", posixpath.join(alvo, "__init__.py")):
            if candidato in universo:
                return candidato
    return None


def referencias(origem: str, linha: str, universo: set[str]) -> Iterator[tuple[str, str, str]]:
    """``(tipo, texto, alvo)`` de cada referência da linha a um arquivo ou pasta do projeto."""
    if origem.endswith(".py"):
        modulos: list[str] = []
        if m := RE_PY_FROM.match(linha):
            base = m.group(1)
            sep = "" if base.endswith(".") else "."
            nomes = [n.split()[0] for n in m.group(2).split(",") if n.strip()]
            submodulos = [f"{base}{sep}{n}" for n in nomes if resolver_modulo(origem, f"{base}{sep}{n}", universo)]
            modulos = submodulos or [base]
        elif m := RE_PY_IMPORT.match(linha):
            modulos = [n.strip() for n in m.group(1).split(",")]
        if modulos:
            for modulo in modulos:
                if alvo := resolver_modulo(origem, modulo, universo):
                    yield "modulo", modulo, alvo
            return
    for m in RE_CAMINHO.finditer(linha):
        texto = m.group(0).rstrip("./")
        # Palavra solta não é caminho: exige barra ou extensão.
        if "/" not in texto and "." not in texto.lstrip("."):
            continue
        if alvo := resolver_caminho(origem, texto, universo):
            yield "caminho", texto, alvo


# --- plano ---


def com_pastas(arquivos: set[str]) -> set[str]:
    """Os arquivos e todas as pastas que os contêm."""
    todos = set(arquivos)
    for a in arquivos:
        partes = a.split("/")
        todos.update("/".join(partes[:i]) for i in range(1, len(partes)))
    return todos


def ler_plano(caminho: Path) -> list[tuple[str, str]]:
    """Pares ``(de, para)`` do plano."""
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise Erro(f"plano ilegível: {e}") from e
    pares = []
    for item in dados.get("mover", []):
        de, para = (str(item.get(k, "")).replace("\\", "/").strip("/") for k in ("de", "para"))
        for valor in (de, para):
            partes = valor.split("/")
            if not valor or ":" in valor or {"..", ".", ""} & set(partes) or ".git" in (p.lower() for p in partes):
                raise Erro(f'caminho inválido no plano: de = "{de}", para = "{para}"')
        if de != para:
            pares.append((de, para))
    if not pares:
        raise Erro("o plano não tem nenhum [[mover]]")
    for i, (de, para) in enumerate(pares):
        for outro_de, outro_para in pares[i + 1 :]:
            for a, b, campo in ((de, outro_de, "de"), (para, outro_para, "para")):
                if a == b or a.startswith(f"{b}/") or b.startswith(f"{a}/"):
                    raise Erro(f'movimentos sobrepostos em "{campo}": {a} e {b}')
        if para.startswith(f"{de}/"):
            raise Erro(f"não dá para mover {de} para dentro dela mesma")
    return pares


def expandir(raiz: Path, pares: list[tuple[str, str]], arquivos: set[str]) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Movimentos arquivo a arquivo (também os já feitos) e os pares ainda pendentes."""
    movidos: dict[str, str] = {}
    pendentes = []
    tudo = com_pastas(arquivos)
    for de, para in pares:
        so_caixa = de.lower() == para.lower()
        if de in tudo:
            destino = raiz / para
            if para in tudo or (os.path.lexists(destino) and not so_caixa):
                raise Erro(f"o destino já existe: {para}")
            pendentes.append((de, para))
            base, novo = de, para
        elif para in tudo:
            base, novo = para, para  # já movido
        else:
            raise Erro(f"origem não encontrada: {de}")
        for a in arquivos:
            if a == base or a.startswith(f"{base}/"):
                sufixo = a[len(base) :]
                movidos[de + sufixo] = novo + sufixo
    return movidos, pendentes


def quebradas(raiz: Path, pares: list[tuple[str, str]]) -> list[tuple[str, int, str, str]]:
    """``(arquivo, linha, texto, novo alvo)`` das referências que o plano quebra e ainda não foram corrigidas."""
    arquivos = set(listar(raiz))
    movidos, _ = expandir(raiz, pares, arquivos)
    inverso = {para: de for de, para in movidos.items() if para in arquivos}
    antes = {inverso.get(a, a) for a in arquivos}
    depois = {movidos.get(a, a) for a in antes}
    # Pastas movidas inteiras também são referenciadas pelo nome.
    pastas = {de: para for de, para in pares if de not in movidos}
    nova = {**pastas, **movidos}
    antes_tudo, depois_tudo = com_pastas(antes) | set(pastas), com_pastas(depois)
    achadas = []
    for atual in sorted(arquivos):
        origem = inverso.get(atual, atual)
        destino = movidos.get(origem, origem)
        for n, linha in enumerate(ler(raiz / atual).splitlines(), 1):
            for tipo, texto, alvo in referencias(origem, linha, antes_tudo):
                resolve = resolver_modulo if tipo == "modulo" else resolver_caminho
                esperado = nova.get(alvo, alvo)
                if resolve(destino, texto, depois_tudo) != esperado:
                    achadas.append((destino, n, texto, esperado))
    return achadas


def mover(raiz: Path, pares: list[tuple[str, str]], plano: Path, aplicar: bool) -> None:
    """Mostra os movimentos pendentes e, com ``aplicar``, executa."""
    _, pendentes = expandir(raiz, pares, set(listar(raiz)))
    for de, para in pendentes:
        print(f"  {de} -> {para}")
    if not pendentes:
        print("Nada a mover: o plano já foi aplicado.")
        return
    if not aplicar:
        print("Simulação: nada foi alterado. Use --aplicar para mover.")
        return
    status = git(raiz, "status", "--porcelain", "--untracked-files=all", "-z")
    usa_git = status is not None and status.returncode == 0
    if usa_git:
        assert status is not None
        topo = git(raiz, "rev-parse", "--show-toplevel")
        assert topo is not None
        proprio = plano.resolve()
        sujos = [
            item[3:]
            for item in status.stdout.split("\0")
            if len(item) > 3 and item[2] == " " and (Path(topo.stdout.strip()) / item[3:]).resolve() != proprio
        ]
        if sujos:
            raise Erro(f"há alterações não commitadas ({', '.join(sujos[:5])}); faça commit ou stash antes de mover")
    for de, para in pendentes:
        (raiz / para).parent.mkdir(parents=True, exist_ok=True)
        r = git(raiz, "mv", "--", de, para) if usa_git else None
        if r is None or r.returncode != 0:
            # Sem git, ou origem não versionada.
            os.rename(raiz / de, raiz / para)
        pasta = (raiz / de).parent
        while pasta != raiz and pasta.is_dir() and not any(pasta.iterdir()):
            pasta.rmdir()
            pasta = pasta.parent
    print(f"{len(pendentes)} movimento(s) aplicado(s). Rode conferir e corrija as referências.")


# --- mapa ---


def estilo(nome: str) -> str:
    """Convenção de nome do arquivo, ou vazio se o nome não permitir dizer."""
    base = nome.split(".")[0]
    if not base or base.startswith("_") or base.isupper():
        return ""
    if "-" in base:
        return "kebab-case"
    if "_" in base:
        return "snake_case"
    if base[0].isupper():
        return "PascalCase"
    return "camelCase" if base != base.lower() else ""


def mapear(raiz: Path) -> str:
    """Resumo em Markdown: pastas, sinais de desorganização e dependências entre pastas."""
    arquivos = listar(raiz)
    universo = com_pastas(set(arquivos))
    pastas: dict[str, list[str]] = {}
    grandes, profundos = [], []
    dependencias: Counter[tuple[str, str]] = Counter()
    for a in arquivos:
        pastas.setdefault(posixpath.dirname(a) or ".", []).append(posixpath.basename(a))
        texto = ler(raiz / a)
        linhas = texto.splitlines()
        if len(linhas) > LIMITE_LINHAS and posixpath.splitext(a)[1].lstrip(".") in EXTENSOES:
            grandes.append((len(linhas), a))
        if a.count("/") > LIMITE_NIVEIS:
            profundos.append(a)
        if posixpath.splitext(a)[1].lstrip(".") not in EXTENSOES:
            continue
        for linha in linhas:
            for _, _, alvo in referencias(a, linha, universo):
                origem, fim = posixpath.dirname(a) or ".", posixpath.dirname(alvo) or "."
                if alvo in arquivos and origem != fim:
                    dependencias[origem, fim] += 1

    saida = [f"# Estrutura atual: {len(arquivos)} arquivos, {len(pastas)} pastas", "", "## Pastas", ""]
    for pasta in sorted(pastas):
        nomes = pastas[pasta]
        exts = Counter(posixpath.splitext(n)[1] or n for n in nomes).most_common(3)
        saida.append(f"- `{pasta}`: {len(nomes)} ({', '.join(f'{e} {q}' for e, q in exts)})")

    sinais = [f"`{p}` tem {len(n)} arquivos soltos" for p, n in sorted(pastas.items()) if len(n) > LIMITE_ARQUIVOS]
    sinais += [f"`{a}` tem {n} linhas" for n, a in sorted(grandes, reverse=True)[:10]]
    sinais += [f"`{a}` está fundo demais" for a in profundos[:10]]
    vagos = {c for a in arquivos for c in (a, *a.split("/")[:-1]) if c.split("/")[-1].split(".")[0].lower() in NOMES_VAGOS}
    sinais += [f"nome vago: `{v}`" for v in sorted(vagos)]
    for pasta, nomes in sorted(pastas.items()):
        estilos = Counter(e for n in nomes if posixpath.splitext(n)[1].lstrip(".") in EXTENSOES if (e := estilo(n)))
        if len(estilos) > 1:
            sinais.append(f"`{pasta}` mistura {', '.join(sorted(estilos))}")
    saida += ["", "## Sinais (confirmar antes de mudar)", ""]
    saida += [f"- {s}" for s in sinais] or ["Nenhum."]

    saida += ["", "## Dependências entre pastas (referências)", ""]
    saida += [f"- `{o}` -> `{d}`: {q}" for (o, d), q in dependencias.most_common(30)] or ["Nenhuma encontrada."]
    ciclos = sorted({(o, d) for o, d in dependencias if o < d and (d, o) in dependencias})
    saida += [f"- ida e volta: `{o}` <-> `{d}`" for o, d in ciclos]
    return "\n".join(saida) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada. Sai com 1 se ``conferir`` achar referência quebrada e 2 em erro."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    for nome in ("mapear", "conferir", "mover"):
        c = sub.add_parser(nome)
        if nome != "mapear":
            c.add_argument("plano", type=Path)
        if nome == "mover":
            c.add_argument("--aplicar", action="store_true", help="move de verdade")
        c.add_argument("raiz", nargs="?", default=".", type=Path)
    args = p.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    if not args.raiz.is_dir():
        p.error(f"pasta não encontrada: {args.raiz}")
    raiz = args.raiz.resolve()
    try:
        if args.comando == "mapear":
            print(mapear(raiz), end="")
            return 0
        pares = ler_plano(args.plano)
        if args.comando == "mover":
            mover(raiz, pares, args.plano, args.aplicar)
            return 0
        achadas = quebradas(raiz, pares)
        for arquivo, linha, texto, novo in achadas:
            print(f"  {arquivo}:{linha}: `{texto}` -> `{novo}`")
        print(f"{len(achadas)} referência(s) a corrigir.")
        return 1 if achadas else 0
    except (Erro, OSError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
