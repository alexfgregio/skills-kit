"""Avaliação estática das skills do projeto (sem modelo, sem custo).

Cada skill em ``<pasta das skills>/<nome>/SKILL.md`` é conferida em quatro eixos:

- **estrutura** (erro): frontmatter com ``name`` igual à pasta e ``description`` de até 1024 caracteres;
- **referências** (erro): skills e subagentes citados, alvos do ``make`` e scripts do ``package.json``
  existem;
- **acerto** (aviso): símbolos de código citados ainda existem no código, a descrição diz quando usar e o
  procedimento termina com um passo de verificação;
- **simplicidade** (aviso): tamanho, frases copiadas das regras que o agente já recebe (``CLAUDE.md``,
  ``.claude/rules``) e frases de gatilho repetidas entre skills (disputa de gatilho).

Erros devem reprovar a verificação do projeto; avisos só entram no relatório e no placar.
A configuração vem de ``.claude/skills-kit.toml`` (ver ``Config``); tudo tem padrão.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ARQUIVO_CONFIG = Path(".claude/skills-kit.toml")
LIMITE_DESCRICAO = 1024
PESO_ERRO = 25
PESO_AVISO = 6

# Palavras entre crases que parecem identificadores mas não são símbolos do código.
NAO_SIMBOLOS = frozenset(
    {
        "ok", "latest", "accept", "upgrade", "downgrade", "load", "page", "section", "version",
        "__version__", "SHALL", "MUST", "label", "style", "it", "describe", "tmp_path", "true",
        "false", "null", "None", "True", "False", "README", "TODO", "SKILL",
    }
)
RE_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
RE_BLOCO_YAML = re.compile(r"[>|][+-]?\d?[+-]?")  # indicador de valor em bloco: >, |, >-, |2+ …
RE_CRASE = re.compile(r"`([^`\n]+)`")
RE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RE_MAKE = re.compile(r"(?:^|[\s;&(])make ([a-z][a-z0-9_-]*)", re.M)
RE_SCRIPT_JS = re.compile(r"(?:^|[\s;&(])(?:pnpm|npm run|yarn) ([a-z][\w:-]*)", re.M)
SUBCOMANDOS_JS = frozenset(
    {"install", "i", "add", "remove", "exec", "dlx", "audit", "why", "update", "run", "test", "ci",
     "init", "create", "publish", "pack", "list", "ls", "outdated", "build", "dev", "start"}
)
RE_BLOCO = re.compile(r"```.*?```", re.S)
RE_GATILHO = re.compile(r"\"([^\"]{3,})\"")
# Seção final que confere o resultado (verificar, conferir, relatório, validar, "Fim").
RE_VERIFICAR = re.compile(r"^#+\s*(\d+\.\s*)?(verific|confer|relat|valid|fim|check|verify)", re.I | re.M)


def executavel(nome: str) -> str | None:
    """Caminho do programa no PATH, sem procurar no diretório atual.

    O repositório analisado não é confiável, e no Windows o ``shutil.which`` e o ``CreateProcess`` olham o
    diretório atual antes do PATH. Aqui só valem as entradas absolutas do PATH; uma pasta do projeto que o
    usuário pôs nele (um venv, por exemplo) é escolha dele e continua valendo. Fora do Windows, ``which``.
    """
    if sys.platform != "win32":
        return shutil.which(nome)
    extensoes = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(os.pathsep)
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        pasta = pasta.strip('"')
        if not os.path.isabs(pasta):
            continue
        for extensao in filter(None, extensoes):
            arquivo = os.path.join(pasta, nome + extensao)
            if os.path.isfile(arquivo):
                return arquivo
    return None


def ambiente() -> dict[str, str] | None:
    """Ambiente dos subprocessos (``None`` herda o atual).

    No Windows, um ``.cmd`` como o do npm chama ``node`` por nome e o ``cmd.exe`` procuraria primeiro no
    diretório atual, que é o repositório analisado; a variável desliga essa busca.
    """
    if sys.platform != "win32":
        return None
    return {**os.environ, "NoDefaultCurrentDirectoryInExePath": "1"}


@dataclass
class Config:
    """Configuração do avaliador (``.claude/skills-kit.toml``)."""

    pasta_skills: str = ".claude/skills"
    pasta_agentes: str = ".claude/agents"
    prefixo: str = ""  # ex.: "meuapp-": citações `meuapp-*` precisam ser skill ou subagente
    ignorar: list[str] = field(default_factory=list)  # skills fora da avaliação (ex.: de terceiros)
    regras: list[str] = field(default_factory=lambda: ["CLAUDE.md", "AGENTS.md", ".claude/rules/*.md"])
    nao_simbolos: list[str] = field(default_factory=list)
    limite_linhas: int = 80
    limite_palavras: int = 900
    alvo_placar: int = 90
    modelo: str = "sonnet"
    modelo_proposta: str = "opus"
    paralelo: int = 4
    pasta_relatorios: str = ".skills-kit/relatorios"

    @classmethod
    def ler(cls, root: Path) -> Config:
        """Lê a configuração do projeto (padrões para o que faltar)."""
        arquivo = root / ARQUIVO_CONFIG
        if not arquivo.exists():
            return cls()
        dados: dict[str, Any] = tomllib.loads(arquivo.read_text(encoding="utf-8"))
        plano: dict[str, Any] = {}
        for secao in dados.values():
            if isinstance(secao, dict):
                plano.update(secao)
        conhecidos = {k: v for k, v in plano.items() if k in cls.__dataclass_fields__}
        return cls(**conhecidos)


@dataclass
class Achado:
    """Um problema encontrado numa skill."""

    skill: str
    gravidade: str  # "erro" | "aviso"
    eixo: str  # "estrutura" | "referências" | "acerto" | "simplicidade"
    mensagem: str


@dataclass
class Metricas:
    """Tamanho e placar estático de uma skill."""

    linhas: int = 0
    palavras: int = 0
    tokens_estimados: int = 0
    chars_descricao: int = 0
    placar: int = 100
    achados: list[Achado] = field(default_factory=list)


@dataclass
class Skill:
    """Uma skill lida do disco."""

    nome: str
    caminho: Path
    texto: str
    meta: dict[str, str]
    corpo: str


def _valor_em_bloco(marca: str, seguintes: list[str]) -> str:
    """Lê o bloco indentado de uma chave: ``|`` mantém as linhas; ``>`` junta as de um mesmo parágrafo."""
    bloco: list[str] = []
    for linha in seguintes:
        if linha.strip() and not linha[0].isspace():
            break
        bloco.append(linha)
    texto = textwrap.dedent("\n".join(bloco)).strip()
    if marca.startswith("|"):
        return texto
    paragrafos = re.split(r"\n\s*\n", texto)
    return "\n".join(" ".join(p.split()) for p in paragrafos)


def _separar(texto: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    m = RE_FRONTMATTER.match(texto)
    if not m:
        return meta, texto
    linhas = m.group(1).splitlines()
    for i, linha in enumerate(linhas):
        chave, sep, valor = linha.partition(":")
        if sep and not linha.startswith(" "):
            valor = valor.strip()
            if RE_BLOCO_YAML.fullmatch(valor):
                meta[chave.strip()] = _valor_em_bloco(valor, linhas[i + 1 :])
            else:
                meta[chave.strip()] = valor.strip("\"'")
    return meta, texto[m.end() :]


def ler_skill(caminho: Path) -> Skill:
    """Lê o ``SKILL.md`` e separa frontmatter e corpo."""
    texto = caminho.read_text(encoding="utf-8").replace("\r\n", "\n")
    meta, corpo = _separar(texto)
    return Skill(caminho.parent.name, caminho, texto, meta, corpo)


def listar_skills(root: Path, cfg: Config | None = None) -> list[Skill]:
    """Todas as skills do projeto (menos as ignoradas), em ordem alfabética."""
    cfg = cfg or Config.ler(root)
    caminhos = sorted((root / cfg.pasta_skills).glob("*/SKILL.md"))
    return [ler_skill(p) for p in caminhos if p.parent.name not in cfg.ignorar]


def _sem_blocos_de_codigo(texto: str) -> str:
    return RE_BLOCO.sub("", texto)


def _frases(texto: str) -> set[str]:
    limpo = re.sub(r"[`*|#>]", " ", _sem_blocos_de_codigo(texto))
    partes = re.split(r"(?<=[.;:])\s+|\n", limpo)
    return {" ".join(p.lower().split()) for p in partes if len(" ".join(p.split())) >= 60}


def _trechos_de_comando(texto: str) -> str:
    """Só o que é comando: citações entre crases e blocos de código (prosa como "make it" fica fora)."""
    return "\n".join(RE_CRASE.findall(texto) + RE_BLOCO.findall(texto))


def _alvos_make(root: Path) -> set[str] | None:
    makefile = root / "Makefile"
    if not makefile.exists():
        return None
    return set(re.findall(r"^([a-zA-Z0-9_.-]+)\s*:", makefile.read_text(encoding="utf-8"), re.M))


def _scripts_js(root: Path) -> set[str] | None:
    pacote = root / "package.json"
    if not pacote.exists():
        return None
    dados = json.loads(pacote.read_text(encoding="utf-8"))
    return set(dados.get("scripts", {}))


def referencias_a_skills(corpo: str, prefixo: str, conhecidos: set[str]) -> set[str]:
    """Nomes de skill/subagente citados.

    Conta a crase com o nome sozinho (``outra-skill``) quando o nome tem o ``prefixo`` do projeto ou é
    parecido com um nome conhecido; nomes dentro de comandos (``app migrate``) não contam.
    """
    sem_blocos = _sem_blocos_de_codigo(corpo)
    achados: set[str] = set()
    if prefixo:
        rx = re.compile(rf"(?<![\w/.-]){re.escape(prefixo)}[a-z0-9-]+(?![\w/.-])")
        exatos = {t for t in RE_CRASE.findall(sem_blocos) if rx.fullmatch(t)}
        achados |= exatos | set(rx.findall(RE_CRASE.sub(" ", sem_blocos)))
    for token in RE_CRASE.findall(sem_blocos):
        if token in conhecidos:
            achados.add(token)
    return achados


def _simbolo(token: str, extras: frozenset[str] = frozenset()) -> str | None:
    """Extrai o símbolo de código de uma citação, ou ``None`` se não for um."""
    token = token.strip()
    if "::" in token:
        token = token.rsplit("::", 1)[1]
    token = token.removesuffix("()")
    if "." in token and "/" not in token and " " not in token:
        token = token.rsplit(".", 1)[1]
    if not RE_IDENT.match(token) or token in NAO_SIMBOLOS or token in extras:
        return None
    constante = token.isupper() and "_" in token
    camel = re.search(r"[a-z][A-Z]", token) is not None
    snake = "_" in token.strip("_") and token.islower()
    classe = token[0].isupper() and any(c.islower() for c in token) and len(token) > 3
    return token if (camel or constante or snake or classe) else None


def simbolos_citados(skill: Skill, extras: frozenset[str] = frozenset()) -> list[str]:
    """Símbolos de código citados entre crases fora de blocos de código."""
    vistos: list[str] = []
    for token in RE_CRASE.findall(_sem_blocos_de_codigo(skill.corpo)):
        s = _simbolo(token, extras)
        if s and s not in vistos:
            vistos.append(s)
    return vistos


def simbolo_existe(root: Path, simbolo: str) -> bool:
    """O símbolo aparece em algum arquivo versionado (fora de Markdown e de ``.claude``)?

    Fora de um repositório git (ou sem ``git``), não dá para conferir: considera que existe.
    """
    git = executavel("git")
    if git is None:
        return True
    r = subprocess.run(
        [git, "grep", "--untracked", "-qwF", simbolo, "--", ":!*.md", ":!.claude", ":!.agents"],
        cwd=root,
        capture_output=True,
    )
    return r.returncode != 1


def _texto_da_pasta(pasta: Path) -> str:
    """Scripts e arquivos de apoio da própria skill (símbolos citados podem morar ali)."""
    if not pasta.is_dir():
        return ""
    partes = [
        p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(pasta.rglob("*"))
        if p.is_file() and p.name != "SKILL.md" and p.suffix in {".py", ".js", ".ts", ".mjs", ".sh", ".toml"}
    ]
    return "\n".join(partes)


def _texto_das_regras(root: Path, cfg: Config) -> str:
    partes: list[str] = []
    for padrao in cfg.regras:
        for p in sorted(root.glob(padrao)):
            if p.is_file():
                partes.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(partes)


def avaliar_skill(
    root: Path,
    skill: Skill,
    todas: list[Skill],
    *,
    cfg: Config | None = None,
    checar_simbolos: bool = True,
) -> Metricas:
    """Avalia uma skill e devolve métricas com os achados e o placar."""
    cfg = cfg or Config.ler(root)
    m = Metricas()
    achar = m.achados.append
    nome = skill.nome
    m.linhas = skill.texto.count("\n") + 1
    m.palavras = len(skill.texto.split())
    m.tokens_estimados = round(len(skill.texto) / 3.6)
    descricao = skill.meta.get("description", "")
    m.chars_descricao = len(descricao)

    # Estrutura.
    if not RE_FRONTMATTER.match(skill.texto):
        achar(Achado(nome, "erro", "estrutura", "sem frontmatter `---` no topo"))
    if skill.meta.get("name") != nome:
        achar(Achado(nome, "erro", "estrutura", f"`name` ({skill.meta.get('name')}) ≠ pasta ({nome})"))
    if not descricao:
        achar(Achado(nome, "erro", "estrutura", "sem `description`: a skill nunca é escolhida"))
    elif len(descricao) > LIMITE_DESCRICAO:
        achar(Achado(nome, "erro", "estrutura", f"descrição com {len(descricao)} caracteres (> 1024)"))

    # Referências.
    agentes = {p.stem for p in (root / cfg.pasta_agentes).glob("*.md")}
    todas_locais = {p.parent.name for p in (root / cfg.pasta_skills).glob("*/SKILL.md")}
    conhecidos = todas_locais | agentes
    for ref in sorted(referencias_a_skills(skill.corpo, cfg.prefixo, conhecidos)):
        if ref not in conhecidos:
            achar(Achado(nome, "erro", "referências", f"cita `{ref}`, que não é skill nem subagente"))
    comandos = _trechos_de_comando(skill.corpo)
    alvos = _alvos_make(root)
    if alvos is not None:
        for alvo in sorted(set(RE_MAKE.findall(comandos))):
            if alvo not in alvos:
                achar(Achado(nome, "erro", "referências", f"`make {alvo}` não existe no Makefile"))
    scripts = _scripts_js(root)
    if scripts is not None:
        for script in sorted(set(RE_SCRIPT_JS.findall(comandos)) - SUBCOMANDOS_JS):
            if script not in scripts and ":" in script:
                achar(Achado(nome, "erro", "referências", f"script `{script}` não existe no package.json"))

    # Acerto.
    if descricao and not re.search(r"\b(use|usar|quando|when)\b", descricao, re.I):
        achar(Achado(nome, "aviso", "acerto", "descrição não diz quando usar (\"Use quando …\")"))
    if not RE_VERIFICAR.search(skill.corpo) and not re.search(r"verifica|valida", skill.corpo, re.I):
        achar(Achado(nome, "aviso", "acerto", "procedimento sem passo de verificação"))
    if checar_simbolos:
        proprios = _texto_da_pasta(skill.caminho.parent)
        for s in simbolos_citados(skill, frozenset(cfg.nao_simbolos)):
            if not re.search(rf"\b{re.escape(s)}\b", proprios) and not simbolo_existe(root, s):
                achar(Achado(nome, "aviso", "acerto", f"símbolo `{s}` não aparece mais no código"))

    # Simplicidade.
    if m.linhas > cfg.limite_linhas or m.palavras > cfg.limite_palavras:
        achar(
            Achado(
                nome,
                "aviso",
                "simplicidade",
                f"{m.linhas} linhas / {m.palavras} palavras (alvo ≤ {cfg.limite_linhas} / "
                f"{cfg.limite_palavras}): mova detalhe para references/ ou para as regras",
            )
        )
    repetidas = _frases(skill.corpo) & _frases(_texto_das_regras(root, cfg))
    for frase in sorted(repetidas)[:3]:
        achar(Achado(nome, "aviso", "simplicidade", f"repete as regras/CLAUDE.md: \"{frase[:80]}…\""))
    meus = {g.lower() for g in RE_GATILHO.findall(descricao)}
    for outra in todas:
        if outra.nome == nome:
            continue
        comuns = meus & {g.lower() for g in RE_GATILHO.findall(outra.meta.get("description", ""))}
        for g in sorted(comuns):
            achar(Achado(nome, "aviso", "acerto", f"gatilho \"{g}\" também está em `{outra.nome}`"))

    erros = sum(a.gravidade == "erro" for a in m.achados)
    avisos = len(m.achados) - erros
    m.placar = max(0, 100 - PESO_ERRO * erros - PESO_AVISO * avisos)
    return m


def avaliar_texto(
    root: Path, nome: str, texto: str, todas: list[Skill], cfg: Config | None = None
) -> Metricas:
    """Avalia um texto de SKILL.md que ainda não está no disco (proposta)."""
    cfg = cfg or Config.ler(root)
    caminho = root / cfg.pasta_skills / nome / "SKILL.md"
    meta, corpo = _separar(texto)
    provisoria = Skill(nome, caminho, texto, meta, corpo)
    outras = [s for s in todas if s.nome != nome] + [provisoria]
    return avaliar_skill(root, provisoria, outras, cfg=cfg)
