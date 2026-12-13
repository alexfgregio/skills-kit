"""Inventário e achados do harness do Claude Code (projeto + usuário em ``~/.claude``).

SOMENTE LEITURA: só grava ``harness.md`` e ``harness.json`` na pasta ``--saida`` (padrão: temporária). Só
biblioteca padrão (Python 3.11+). Nunca emite valores de ``env``, headers, URLs ou argumentos de servidores
MCP e hooks; segredos aparecem com no máximo 4 caracteres. ``~/.claude/.credentials.json`` não é lido e,
de ``~/.claude.json``, só os servidores MCP e os caminhos dos projetos.

Uso: ``python inventario.py [raiz] [--home DIR] [--so-projeto] [--saida DIR] [--falhar-em SEVERIDADE]``
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SEVERIDADES = ("critica", "alta", "media", "baixa", "info")
BLOCOS = {"limpeza": "Limpeza", "sanitizacao": "Sanitização", "ajustes": "Ajustes"}
LIMITE_BYTES = 1_000_000
LIMITE_LINHAS, LIMITE_PALAVRAS = 200, 2000
EXTENSOES = {".md", ".json", ".toml", ".yml", ".yaml", ".env", ".sh", ".ps1", ".py", ".js", ".ts", ".txt"}
PROPRIA_PASTA = Path(__file__).resolve().parents[1]
# Skills instaladas pelo skills-kit, que grava nelas o carimbo de versão.
SKILLS_DO_KIT = (
    "montar-skills", "avaliar-skills", "auditoria-seguranca", "revisar-harness", "revisar-projeto",
    "atualizar-dependencias", "publicar-versao", "arquitetar-arquivos",
)
ARQUIVO_VERSAO = ".skills-kit-versao"

# Formatos de segredo reconhecíveis sozinhos ou pelo contexto; o grupo ``s`` é o valor.
PADROES_FORMATO = [
    re.compile(
        r"(?<![A-Za-z0-9])(?P<s>(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}"
        r"|(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_\-]{20,}|npm_[A-Za-z0-9]{30,}"
        r"|xox[abprs]-[A-Za-z0-9-]{10,}|[sr]k_live_[0-9A-Za-z]{16,}|sk-ant-[A-Za-z0-9_\-]{16,}"
        r"|sk-(?:proj-)?[A-Za-z0-9_\-]{24,}|eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,})"
    ),
    re.compile(r"(?P<s>-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----)"),
    re.compile(r"[a-zA-Z][a-zA-Z0-9+.\-]*://[^/\s:@\"']*:(?P<s>[^@\s\"'/]{3,})@"),
]
PADROES_CONTEXTO = [
    re.compile(r"\b[Bb]earer\s+(?P<s>[A-Za-z0-9._+/=\-]{12,})"),
    re.compile(
        r"(?i)(?:password|passwd|pwd|senha|secret|token|api[_-]?key|credential)[\w.\-]*\\?[\"'`]?\s*[:=]\s*"
        r"\\?[\"'`]?(?P<s>[^\s\"'`,;&()<>{}\[\]\\]{8,})"
    ),
    re.compile(r"(?i)--(?:token|api-?key|password|secret)[= ]+(?P<s>[^\s\"']{8,})"),
]
# O nome tem de *terminar* na palavra: ``TOKEN_SAVIOR_CLIENT`` não guarda um token.
RE_CHAVE_SECRETA = re.compile(
    r"(?i)(?:password|passwd|senha|secret|token|api[_-]?key|secret[_-]?(?:access[_-]?)?key|authorization|private[_-]?key)$"
)
# Lista de palavras ou caminho (``argon2/bcrypt``), não uma credencial.
RE_PALAVRAS = re.compile(r"^[a-z0-9_.\-]+(?:/[a-z0-9_.\-]+)+$")
RE_PLACEHOLDER = re.compile(r"(?i)^[$%<{*.\[]|example|exemplo|changeme|troque|placeholder|your[_-]|seu[_-]|x{4}|\*{3}")
RE_CAMINHO = re.compile(r"^(?:[A-Za-z]:)?[\\/]|^\.{1,2}[\\/]|^~[\\/]")
RE_CAMINHO_ABSOLUTO = re.compile(r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|(?<![\w.~])/(?:home|Users|mnt|srv|workspace)/)[^\s\"'`,;()\[\]*]+")
RE_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
RE_GATILHO = re.compile(r"[\"“]([^\"“”\n]{3,})[\"”]")
RE_CODIGO = re.compile(r"```.*?```|`[^`\n]*`", re.S)
RE_IMPORT = re.compile(r"(?<![\w`@/.])@((?:~/|\.{1,2}/|/)?[\w.\-/\\]+)")


@dataclass
class Achado:
    """Um problema do harness e o ajuste proposto."""

    regra: str
    severidade: str
    bloco: str  # limpeza | sanitizacao | ajustes
    arquivo: str
    explicacao: str
    ajuste: str
    protegido: bool = False  # controle de segurança do Claude: só o usuário aplica
    id: str = ""


def ler_texto(caminho: Path) -> str:
    """Texto do arquivo (vazio se não der para ler ou se for grande demais)."""
    try:
        if caminho.stat().st_size > LIMITE_BYTES:
            return ""
        return caminho.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""


def slug_projeto(raiz: Path) -> str:
    """Nome da pasta do projeto em ``~/.claude/projects``."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(raiz.resolve()))


def programa(comando: str) -> str:
    """Só o nome do programa: sem pasta e sem argumentos."""
    c = comando.strip()
    if not c:
        return ""
    m = re.match(r"\"([^\"]+)\"|'([^']+)'", c) or re.match(r"((?:[A-Za-z]:)?[\\/].*?\.(?:exe|cmd|bat|ps1|sh))(?=\s|$)", c)
    sem_aspas = next((t for t in c.split() if "=" not in t), "")
    token = next(g for g in m.groups() if g) if m else sem_aspas
    return re.split(r"[\\/]", token)[-1]


def _eh_segredo(valor: str) -> bool:
    return not (RE_PLACEHOLDER.search(valor) or RE_CAMINHO.match(valor))


def segredos(texto: str) -> list[str]:
    """Valores com cara de segredo encontrados no texto."""
    achados = [m["s"] for p in PADROES_FORMATO for m in p.finditer(texto) if _eh_segredo(m["s"])]
    for padrao in PADROES_CONTEXTO:
        for m in padrao.finditer(texto):
            valor = m["s"]
            # Em prosa ("token: configure-no-cofre") não há dígito; segredo real quase sempre tem.
            misto = re.search(r"\d", valor) and re.search(r"[A-Za-z]", valor)
            if misto and _eh_segredo(valor) and not RE_PALAVRAS.match(valor):
                achados.append(valor)
    return list(dict.fromkeys(achados))


def _folhas(no: Any, chave: str = "", pai: str = "") -> Iterator[tuple[str, str, str]]:
    """(chave, chave do pai, valor) de cada texto de um JSON; em listas, a chave é o item anterior."""
    if isinstance(no, dict):
        for k, v in no.items():
            yield from _folhas(v, str(k), chave)
    elif isinstance(no, list):
        anterior = ""
        for item in no:
            yield from _folhas(item, anterior if anterior.startswith("--") else "", chave)
            anterior = item if isinstance(item, str) else ""
    elif isinstance(no, str):
        yield chave, pai, no


def segredos_json(dados: Any) -> list[str]:
    """Segredos de um JSON: pelo nome da chave ou pelo formato do valor."""
    achados: list[str] = []
    for chave, _, valor in _folhas(dados):
        achados += segredos(valor)
        limpo = re.sub(r"^(?:Bearer|Basic|token)\s+", "", valor)
        nome_secreto = RE_CHAVE_SECRETA.search(chave) and not chave.lower().endswith("helper")
        if nome_secreto and len(limpo) >= 8 and " " not in limpo and not limpo.isdigit() and _eh_segredo(limpo):
            achados.append(limpo)
    return list(dict.fromkeys(achados))


def frontmatter(texto: str) -> dict[str, str]:
    """Chaves de topo do frontmatter (valores em bloco são juntados numa linha)."""
    meta: dict[str, str] = {}
    m = RE_FRONTMATTER.match(texto)
    chave = ""
    for linha in m.group(1).splitlines() if m else []:
        if linha[:1].isspace() and chave:
            meta[chave] = f"{meta[chave]} {linha.strip()}".strip()
            continue
        nome, sep, valor = linha.partition(":")
        if sep:
            chave, valor = nome.strip(), valor.strip()
            meta[chave] = "" if re.fullmatch(r"[>|][+-]?\d?[+-]?", valor) else valor.strip("\"'")
    return meta


def _expandir_chaves(padrao: str) -> list[str]:
    m = re.search(r"\{([^{}]*)\}", padrao)
    if not m:
        return [padrao]
    return [x for op in m[1].split(",") for x in _expandir_chaves(padrao[: m.start()] + op + padrao[m.end() :])]


def categorias_sem_deny(deny: list[str]) -> list[str]:
    """Tipos de arquivo sensível que nenhuma regra ``deny`` de leitura cobre."""
    nomes: list[str] = []
    for regra in deny:
        if regra == "Read":
            return []
        m = re.fullmatch(r"Read\((.*)\)", regra)
        if m:
            nomes += [re.split(r"[\\/]", p)[-1] for p in _expandir_chaves(m[1])]
    nomes = [n for n in nomes if n.strip("*")]  # "pasta/**" protege uma pasta, não um tipo de arquivo
    amostras = {
        ".env": [".env"],
        "chaves privadas (.pem, .key)": ["servidor.pem", "servidor.key"],
        "certificados com chave (.pfx, .p12)": ["cliente.pfx"],
    }
    return [c for c, arqs in amostras.items() if not all(any(fnmatch.fnmatch(a, n) for n in nomes) for a in arqs)]


class Inventario:
    """Lê o harness e acumula o inventário e os achados."""

    def __init__(self, raiz: Path, home: Path, so_projeto: bool) -> None:
        """Prepara a leitura de ``raiz`` e, salvo ``so_projeto``, da ``home``."""
        self.raiz = raiz.resolve()
        self.home = home.resolve()
        self.usuario = not so_projeto
        self.projeto = self.raiz != self.home
        self.achados: list[Achado] = []
        self.sensiveis: set[str] = set()  # segredos: nunca saem inteiros
        self.valores_env: set[str] = set()  # valores de env/headers: nunca saem
        self.claude_json: dict[str, Any] = {}
        self.settings: list[tuple[str, Path, dict[str, Any]]] = []
        self.inv: dict[str, Any] = {}

    # Apoio.

    def rel(self, caminho: Path) -> str:
        """Caminho curto: relativo ao projeto ou ``~/…``."""
        if self.projeto and caminho.is_relative_to(self.raiz):
            return caminho.relative_to(self.raiz).as_posix()
        if caminho.is_relative_to(self.home):
            return "~/" + caminho.relative_to(self.home).as_posix()
        return caminho.as_posix()

    def achar(
        self, regra: str, severidade: str, bloco: str, arquivo: str, explicacao: str, ajuste: str, protegido: bool = False
    ) -> None:
        """Registra um achado."""
        self.achados.append(Achado(regra, severidade, bloco, arquivo, explicacao, ajuste, protegido))

    def ler_json(self, caminho: Path) -> dict[str, Any]:
        """Objeto JSON do arquivo; ``{}`` se não existir, com achado se for inválido."""
        if not caminho.is_file():
            return {}
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            dados = None
        if isinstance(dados, dict):
            return dados
        self.achar("arquivo-ilegivel", "media", "ajustes", self.rel(caminho), "JSON inválido: o Claude Code pode ignorá-lo.", "Corrigir a sintaxe do arquivo.")
        return {}

    def _registrar_env(self, no: Any) -> None:
        if isinstance(no, dict):
            for chave, valor in no.items():
                if chave in ("env", "headers") and isinstance(valor, dict):
                    self.valores_env |= {v for v in valor.values() if isinstance(v, str) and len(v) >= 8}
                else:
                    self._registrar_env(valor)

    def _segredo(self, arquivo: Path, linha: int, valor: str) -> None:
        self.sensiveis.add(valor)
        local = f"{self.rel(arquivo)}:{linha}"
        if any(a.regra == "segredo" and a.arquivo == local for a in self.achados):
            return
        versionavel = self.projeto and arquivo.is_relative_to(self.raiz) and ".local." not in arquivo.name
        inicio = "chave privada" if valor.startswith("-----") else f"começa com `{valor[:4]}…`"
        self.achar(
            "segredo",
            "critica" if versionavel else "alta",
            "sanitizacao",
            local,
            f"Segredo em texto claro ({inicio}).",
            "Trocar por referência a variável de ambiente (`${VAR}`) ou cofre, remover o valor e revogar/rotacionar a credencial.",
        )

    def varrer_texto(self, arquivo: Path) -> str:
        """Lê um arquivo de texto, procura segredos linha a linha e devolve o conteúdo."""
        texto = ler_texto(arquivo)
        for n, linha in enumerate(texto.split("\n"), 1):
            for valor in segredos(linha):
                self._segredo(arquivo, n, valor)
        return texto

    def varrer_json(self, arquivo: Path, dados: Any) -> None:
        """Procura segredos num JSON (ou num trecho dele) e localiza a linha."""
        self._registrar_env(dados)
        linhas = ler_texto(arquivo).split("\n") if arquivo.stat().st_size <= LIMITE_BYTES else []
        for valor in segredos_json(dados):
            cru = json.dumps(valor, ensure_ascii=False)[1:-1]
            self._segredo(arquivo, next((n for n, t in enumerate(linhas, 1) if cru in t), 1), valor)

    # Coleta.

    def carregar(self) -> None:
        """Lê ``~/.claude.json`` e os arquivos de settings."""
        arquivos: list[tuple[str, Path]] = []
        if self.usuario:
            self.claude_json = self.ler_json(self.home / ".claude.json")
            arquivos += [("usuario", self.home / ".claude" / n) for n in ("settings.json", "settings.local.json")]
        if self.projeto:
            arquivos += [("projeto", self.raiz / ".claude/settings.json"), ("local", self.raiz / ".claude/settings.local.json")]
        for escopo, caminho in arquivos:
            if caminho.is_file():
                dados = self.ler_json(caminho)
                self.settings.append((escopo, caminho, dados))
                self.varrer_json(caminho, dados)

    def instrucoes(self) -> None:
        """CLAUDE.md, AGENTS.md, regras e ``@imports``."""
        fila: list[tuple[str, Path, int]] = []
        if self.usuario:
            base = self.home / ".claude"
            fila += [("usuario", p, 0) for p in [base / "CLAUDE.md", *sorted(base.glob("rules/**/*.md"))]]
        if self.projeto:
            nomes = ("CLAUDE.md", "AGENTS.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
            fila += [("projeto", self.raiz / n, 0) for n in nomes]
            fila += [("projeto", p, 0) for p in sorted(self.raiz.glob(".claude/rules/**/*.md"))]
        lidos: dict[Path, tuple[str, str]] = {}
        while fila:
            escopo, caminho, nivel = fila.pop(0)
            if not caminho.is_file() or caminho.resolve() in lidos:
                continue
            texto = self.varrer_texto(caminho)
            lidos[caminho.resolve()] = (escopo, texto)
            for alvo in RE_IMPORT.findall(RE_CODIGO.sub("", texto)):
                alvo = alvo.rstrip(".")
                destino = self.home / alvo[2:] if alvo.startswith("~/") else caminho.parent / alvo
                if not self.usuario and not destino.resolve().is_relative_to(self.raiz):
                    continue
                if destino.is_file():
                    if nivel < 4:
                        fila.append((escopo, destino.resolve(), nivel + 1))
                elif RE_CAMINHO.match(alvo) or re.search(r"\.[A-Za-z]{1,5}$", alvo):
                    self.achar("import-quebrado", "baixa", "limpeza", self.rel(caminho), f"`@{alvo}` aponta para arquivo inexistente.", "Corrigir o caminho ou remover o import.")
        self.inv["instrucoes"] = [
            {"arquivo": self.rel(p), "escopo": e, "linhas": len(t.splitlines()), "palavras": len(t.split())}
            for p, (e, t) in lidos.items()
        ]
        for i in self.inv["instrucoes"]:
            if i["linhas"] > LIMITE_LINHAS or i["palavras"] > LIMITE_PALAVRAS:
                self.achar("instrucao-longa", "baixa", "ajustes", i["arquivo"], f"{i['linhas']} linhas / {i['palavras']} palavras entram no contexto de toda sessão.", "Mover detalhe para skills, `.claude/rules` ou documentos lidos sob demanda.")
        if self.projeto and not any(e == "projeto" for e, _ in lidos.values()):
            self.achar("sem-instrucoes", "media", "ajustes", "CLAUDE.md", "O projeto não tem CLAUDE.md nem AGENTS.md.", "Criar um CLAUDE.md curto: layout, comandos de verificação e regras.")

        def frases(escopo: str) -> dict[str, str]:
            return {
                " ".join(linha.lower().lstrip("-*# ").split()): self.rel(p)
                for p, (e, t) in lidos.items()
                if e == escopo
                for linha in t.split("\n")
                if len(linha.strip()) >= 40
            }

        globais, locais = frases("usuario"), frases("projeto")
        repetidas = sorted(set(globais) & set(locais))
        if repetidas:
            exemplos = "; ".join(f"\"{r[:60]}…\"" for r in repetidas[:3])
            self.achar("instrucao-repetida", "baixa", "limpeza", locais[repetidas[0]], f"{len(repetidas)} linha(s) iguais às de {globais[repetidas[0]]}: {exemplos}", "Manter em um só lugar: no global o que vale para todo projeto, no projeto o que é dele.")

    def permissoes_e_hooks(self) -> None:
        """Permissões, ``defaultMode``, ``deny`` e hooks."""
        regras: dict[str, list[str]] = {"allow": [], "ask": [], "deny": []}
        modo = ""
        hooks: list[dict[str, str]] = []
        interpretes = r"(?:python3?|node|bash|sh|zsh|pwsh|powershell|cmd|npx|uvx|curl|wget|sudo|rm|ssh|eval)"
        for escopo, caminho, dados in self.settings:  # usuario, projeto, local: o último vence
            perm = dados.get("permissions") or {}
            modo = perm.get("defaultMode") or modo
            for tipo, lista in regras.items():
                lista += [r for r in perm.get(tipo) or [] if isinstance(r, str)]
            for regra in perm.get("allow") or []:
                severidade = ""
                if re.fullmatch(r"\*|(?:Bash|PowerShell)(?:\(\s*:?\*+\s*\))?", str(regra)):
                    severidade = "alta"
                elif re.fullmatch(rf"(?:Bash|PowerShell)\({interpretes}(?::\*| \*|\*)\)|(?:Write|Edit)(?:\(\**\))?", str(regra)):
                    severidade = "media"
                if severidade:
                    self.achar("permissao-larga", severidade, "sanitizacao", self.rel(caminho), f"`allow` com `{regra}` libera execução ou escrita sem confirmação.", "Trocar por regras específicas (ex.: `Bash(git status:*)`) ou remover.", True)
            if perm.get("defaultMode") == "bypassPermissions":
                self.achar("modo-bypass", "alta", "sanitizacao", self.rel(caminho), "`defaultMode: bypassPermissions` desliga as confirmações.", "Usar `default`, `acceptEdits` ou `auto` com regras `deny`.", True)
            for evento, grupos in (dados.get("hooks") or {}).items():
                for grupo in grupos if isinstance(grupos, list) else []:
                    for h in grupo.get("hooks") or []:
                        hooks.append({"evento": evento, "matcher": str(grupo.get("matcher", "")), "tipo": str(h.get("type", "")), "comando": programa(str(h.get("command", ""))), "escopo": escopo})
        faltam = categorias_sem_deny(regras["deny"])
        if faltam:
            solto = modo in ("auto", "bypassPermissions")
            alvo = ".claude/settings.json" if self.projeto else "~/.claude/settings.json"
            deny = ["Read(**/.env)", "Read(**/.env.*)", "Read(**/*.pem)", "Read(**/*.key)", "Read(**/*.pfx)", "Read(**/*.p12)", "Read(**/id_rsa*)"]
            self.achar("sem-deny", "alta" if solto else "media", "sanitizacao", alvo, f"Nenhum `deny` cobre: {', '.join(faltam)}" + (f" (e o modo é `{modo}`, sem confirmação a cada leitura)." if solto else "."), f"Acrescentar em `permissions.deny`: {json.dumps(deny)}", True)
        self.inv["settings"] = [{"arquivo": self.rel(c), "escopo": e, "chaves": sorted(d)} for e, c, d in self.settings]
        self.inv["permissoes"] = {"defaultMode": modo or "default", **regras}
        self.inv["hooks"] = hooks

    def global_especifico(self) -> None:
        """Settings do usuário citando um projeto, repositório ou caminho específico."""
        projetos = {str(p).replace("\\", "/").split("/.claude/")[0].rstrip("/") for p in self.claude_json.get("projects") or {}}
        projetos.add(self.raiz.as_posix())
        genericos = {self.home.name.lower(), "code", "projects", "projetos", "source", "repos", "temp", "scratchpad", "documents", "desktop", "downloads"}
        nomes = {n for p in projetos if len(n := p.split("/")[-1]) >= 4 and n.lower() not in genericos}
        fora = (self.home.as_posix().lower(), "c:/program files", "c:/windows")
        for escopo, caminho, dados in self.settings:
            if escopo != "usuario":
                continue
            for secao in ("autoMode", "permissions", "env", "hooks"):
                citados: set[str] = set()
                onde: set[str] = set()
                for chave, pai, valor in _folhas(dados.get(secao) or {}, secao):
                    texto = valor.replace("\\\\", "/").replace("\\", "/")
                    achados = {n for n in nomes if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", texto, re.I)}
                    achados |= {c.rstrip("/.:") for c in RE_CAMINHO_ABSOLUTO.findall(texto) if not c.lower().startswith(fora)}
                    if achados:
                        citados |= achados
                        onde.add(f"{secao}.{chave}" if chave and chave != secao else f"{pai}.{secao}".strip("."))
                if citados:
                    # Em ``env`` o próprio caminho é um valor de variável: sai só o nome da chave.
                    alvo = "" if secao == "env" else f" ({', '.join(sorted(citados)[:5])})"
                    self.achar("global-especifico", "media", "ajustes", self.rel(caminho), f"Configuração global cita projeto ou caminho específico em {', '.join(sorted(onde)[:5])}{alvo}: vale para todos os projetos.", "Mover para o `.claude/settings.local.json` do projeto citado ou generalizar o texto.", True)

    def mcp(self) -> None:
        """Servidores MCP por escopo: só nome, tipo e programa."""
        fontes: list[tuple[str, Path, dict[str, Any]]] = []
        if self.usuario:
            arquivo = self.home / ".claude.json"
            fontes.append(("usuario", arquivo, self.claude_json.get("mcpServers") or {}))
            alvo = self.raiz.as_posix().casefold()
            for chave, dados in (self.claude_json.get("projects") or {}).items():
                if self.projeto and str(chave).replace("\\", "/").rstrip("/").casefold() == alvo:
                    fontes.append(("local", arquivo, (dados or {}).get("mcpServers") or {}))
        if self.projeto:
            arquivo = self.raiz / ".mcp.json"
            fontes.append(("projeto", arquivo, self.ler_json(arquivo).get("mcpServers") or {}))
        servidores: list[dict[str, str]] = []
        for escopo, arquivo, mapa in fontes:
            if not mapa:
                continue
            self.varrer_json(arquivo, mapa)
            for nome, cfg in mapa.items():
                cfg = cfg if isinstance(cfg, dict) else {}
                tipo = str(cfg.get("type") or ("http" if cfg.get("url") else "stdio"))
                servidores.append({"nome": nome, "escopo": escopo, "tipo": tipo, "comando": programa(str(cfg.get("command") or ""))})
        self.inv["mcp"] = servidores
        globais = [s["nome"] for s in servidores if s["escopo"] == "usuario"]
        if globais:
            self.achar("mcp-usuario", "info", "ajustes", "~/.claude.json", f"{len(globais)} servidor(es) MCP no escopo do usuário ({', '.join(globais)}): as ferramentas custam contexto em todos os projetos.", "Manter global só o que se usa sempre; o resto no escopo do projeto (`claude mcp add --scope project`).")

    def _plugins(self) -> list[dict[str, str]]:
        habilitados: dict[str, bool] = {}
        for _, _, dados in self.settings:
            habilitados.update(dados.get("enabledPlugins") or {})
        instalados: dict[str, Any] = {}
        if self.usuario:
            instalados = self.ler_json(self.home / ".claude/plugins/installed_plugins.json").get("plugins") or {}
        plugins = []
        for nome in sorted(set(instalados) | set(habilitados)):
            itens = instalados.get(nome) or [{}]
            item = itens[0] if isinstance(itens, list) else itens
            estado = {True: "sim", False: "não"}.get(habilitados.get(nome), "não declarado")  # type: ignore[arg-type]
            plugins.append({"nome": nome, "escopo": str(item.get("scope", "")), "habilitado": estado, "pasta": str(item.get("installPath", ""))})
        return plugins

    def extensoes(self) -> None:
        """Skills, subagentes, comandos e plugins por escopo."""
        bases: list[tuple[str, Path]] = []
        if self.usuario:
            bases.append(("usuario", self.home / ".claude"))
        if self.projeto:
            bases += [("projeto", self.raiz / ".claude"), ("projeto", self.raiz / ".agents")]
        plugins = self._plugins()
        pastas = [(e, b / "skills") for e, b in bases]
        pastas += [("plugin", Path(p["pasta"]) / "skills") for p in plugins if p["pasta"]]
        skills: list[dict[str, str]] = []
        gatilhos: dict[str, dict[str, str]] = {}
        for escopo, pasta in pastas:
            for md in sorted(pasta.glob("*/SKILL.md")):
                resumo = hashlib.sha256()
                for p in sorted(md.parent.rglob("*")):
                    if not p.is_file() or "__pycache__" in p.parts or p.name == ARQUIVO_VERSAO:
                        continue
                    if p.suffix in EXTENSOES and escopo != "plugin" and md.parent.resolve() != PROPRIA_PASTA:
                        self.varrer_texto(p)
                    # O ``init`` ajusta os caminhos para ``.agents``: isso não é diferença de conteúdo.
                    resumo.update(p.relative_to(md.parent).as_posix().encode() + p.read_bytes().replace(b"\r\n", b"\n").replace(b".agents/skills/", b".claude/skills/"))
                nome = md.parent.name
                carimbo = ler_texto(md.parent / ARQUIVO_VERSAO).strip()
                versao = carimbo if re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.]+)?", carimbo) else ""
                skills.append({"nome": nome, "escopo": escopo, "arquivo": self.rel(md), "versao": versao, "resumo": resumo.hexdigest()[:12]})
                for frase in RE_GATILHO.findall(frontmatter(ler_texto(md)).get("description", "")):
                    gatilhos.setdefault(" ".join(frase.lower().split()), {}).setdefault(nome, self.rel(md))
        self.inv["skills"] = skills
        self.inv["plugins"] = [{k: v for k, v in p.items() if k != "pasta"} for p in plugins]
        for nome in sorted({s["nome"] for s in skills}):
            iguais = [s for s in skills if s["nome"] == nome]
            locais = [s for s in iguais if s["escopo"] != "plugin"]
            diferem = len({s["resumo"] for s in locais}) > 1
            if not locais or len(iguais) < 2 or (not diferem and len({s["escopo"] for s in iguais}) < 2):
                continue
            onde = ", ".join(s["arquivo"] for s in iguais)
            estado = "com conteúdo diferente" if diferem else "repetida"
            self.achar("skill-duplicada", "media" if diferem else "baixa", "limpeza", locais[0]["arquivo"], f"Skill `{nome}` {estado} em: {onde}.", "Escolher a versão que vale, juntar o que faltar e remover a outra (com confirmação).")
        self._versoes_do_kit([s for s in skills if s["escopo"] != "plugin" and s["nome"] in SKILLS_DO_KIT])
        for frase, donos in sorted(gatilhos.items()):
            if len(donos) > 1:
                self.achar("gatilho-disputado", "media", "ajustes", next(iter(donos.values())), f"O gatilho \"{frase}\" está nas skills {', '.join(sorted(donos))}.", "Deixar a frase em uma só descrição e diferenciar as outras.")
        for chave, pasta_nome in (("subagentes", "agents"), ("comandos", "commands")):
            itens = []
            for escopo, base in bases:
                for md in sorted((base / pasta_nome).rglob("*.md")):
                    self.varrer_texto(md)
                    itens.append({"nome": md.stem, "escopo": escopo, "arquivo": self.rel(md)})
            self.inv[chave] = itens

    def _versoes_do_kit(self, copias: list[dict[str, str]]) -> None:
        ajuste = "Rodar `skills-kit update` onde a cópia está ou remover a cópia (com confirmação)."
        for s in copias:
            if not s["versao"]:
                self.achar("skill-sem-versao", "baixa", "limpeza", s["arquivo"], f"Skill do skills-kit `{s['nome']}` sem `{ARQUIVO_VERSAO}`: cópia antiga ou feita à mão.", ajuste)
        for nome in sorted({s["nome"] for s in copias}):
            com = [s for s in copias if s["nome"] == nome and s["versao"]]
            if len({s["versao"] for s in com}) > 1:
                onde = ", ".join(f"{s['arquivo']} ({s['versao']})" for s in com)
                self.achar("skill-versoes-diferentes", "media", "limpeza", com[0]["arquivo"], f"Skill do skills-kit `{nome}` em versões diferentes: {onde}.", ajuste)

    def memoria(self) -> None:
        """Memória do projeto: índice ``MEMORY.md`` x arquivos."""
        self.inv["memoria"] = {"pasta": "", "arquivos": []}
        if not self.usuario:
            return
        repo = next((p for p in (self.raiz, *self.raiz.parents) if (p / ".git").exists()), self.raiz)
        projetos = self.home / ".claude/projects"
        existentes = {p.name.casefold(): p for p in projetos.glob("*")}
        for candidato in (self.raiz, repo):
            projeto = existentes.get(slug_projeto(candidato).casefold())
            if projeto and (projeto / "memory").is_dir():
                break
        else:
            return
        pasta = projeto / "memory"
        indice = self.varrer_texto(pasta / "MEMORY.md") if (pasta / "MEMORY.md").is_file() else ""
        arquivos = sorted(p.relative_to(pasta).as_posix() for p in pasta.rglob("*.md") if p != pasta / "MEMORY.md")
        for nome in arquivos:
            self.varrer_texto(pasta / nome)
        self.inv["memoria"] = {"pasta": self.rel(pasta), "arquivos": arquivos}
        arquivo = self.rel(pasta / "MEMORY.md")
        for alvo in sorted(set(re.findall(r"\]\(([^)\s#]+\.md)\)", indice))):
            if "://" not in alvo and not (pasta / alvo).is_file():
                self.achar("memoria-quebrada", "media", "limpeza", arquivo, f"O índice aponta para `{alvo}`, que não existe.", "Remover a linha do índice ou restaurar o arquivo.")
        for nome in arquivos:
            if nome not in indice:
                self.achar("memoria-fora-do-indice", "baixa", "limpeza", self.rel(pasta / nome), f"`{nome}` não está no MEMORY.md: não é lembrado.", "Acrescentar ao índice ou apagar (com confirmação).")

    def sobras_do_init(self) -> None:
        """Arquivos que o ``skills-kit init`` cria quando rodado na home."""
        if not self.usuario or not self.projeto:
            return
        gitignore = self.home / ".gitignore"
        if gitignore.is_file() and "skills-kit" in ler_texto(gitignore):
            self.achar("init-na-home", "baixa", "limpeza", self.rel(gitignore), "Há linhas do skills-kit no .gitignore da home (sinal de `init` rodado na pasta errada).", "Remover só as linhas do skills-kit; apagar o arquivo se sobrar vazio (com confirmação).")
        config = self.home / ".claude/skills-kit.toml"
        if config.is_file():
            self.achar("init-na-home", "baixa", "limpeza", self.rel(config), "Configuração do skills-kit na home (sinal de `init` rodado na pasta errada).", "Apagar se não houver skills do usuário que você avalie por ela (com confirmação).")

    # Saída.

    def mascarar(self, no: Any) -> Any:
        """Última barreira: tira segredos e valores de env de tudo o que vai ser emitido."""
        if isinstance(no, dict):
            return {self.mascarar(k): self.mascarar(v) for k, v in no.items()}
        if isinstance(no, list):
            return [self.mascarar(v) for v in no]
        if not isinstance(no, str):
            return no
        for valor in sorted(self.sensiveis | set(segredos(no)), key=len, reverse=True):
            no = no.replace(valor, valor[:4] + "…")
        for valor in sorted(self.valores_env, key=len, reverse=True):
            no = no.replace(valor, "<valor de env>")
        return no

    def executar(self) -> dict[str, Any]:
        """Roda todas as verificações e devolve o resultado já mascarado."""
        self.carregar()
        self.instrucoes()
        self.permissoes_e_hooks()
        self.global_especifico()
        self.mcp()
        self.extensoes()
        self.memoria()
        self.sobras_do_init()
        self.achados.sort(key=lambda a: (SEVERIDADES.index(a.severidade), a.regra, a.arquivo))
        for n, a in enumerate(self.achados, 1):
            a.id = f"HAR-{n:02d}"
        resultado = {"raiz": self.raiz.as_posix(), "inventario": self.inv, "achados": [asdict(a) for a in self.achados]}
        limpo: dict[str, Any] = self.mascarar(resultado)
        return limpo


def relatorio_md(res: dict[str, Any]) -> str:
    """O relatório em Markdown: inventário resumido e achados em três blocos."""
    inv = res["inventario"]
    linhas = ["# Harness do Claude Code", "", f"Projeto: `{res['raiz']}`", "", "## Inventário", ""]
    for i in inv["instrucoes"]:
        linhas.append(f"- instrução ({i['escopo']}): `{i['arquivo']}`, {i['linhas']} linhas")
    for s in inv["settings"]:
        linhas.append(f"- settings ({s['escopo']}): `{s['arquivo']}` ({', '.join(s['chaves'])})")
    p = inv["permissoes"]
    linhas.append(f"- permissões: modo `{p['defaultMode']}`, allow {len(p['allow'])}, ask {len(p['ask'])}, deny {len(p['deny'])}")
    linhas += [f"- hook ({h['escopo']}): {h['evento']} `{h['matcher']}` → {h['comando'] or h['tipo']}" for h in inv["hooks"]]
    linhas += [f"- MCP ({s['escopo']}): {s['nome']} [{s['tipo']}] {s['comando']}".rstrip() for s in inv["mcp"]]
    for chave in ("skills", "subagentes", "comandos"):
        for escopo in sorted({x["escopo"] for x in inv[chave]}):
            nomes = ", ".join(x["nome"] for x in inv[chave] if x["escopo"] == escopo)
            linhas.append(f"- {chave} ({escopo}): {nomes}")
    linhas += [f"- plugin: {x['nome']} (habilitado: {x['habilitado']})" for x in inv["plugins"]]
    if inv["memoria"]["pasta"]:
        linhas.append(f"- memória: `{inv['memoria']['pasta']}`, {len(inv['memoria']['arquivos'])} arquivo(s)")
    for bloco, titulo in BLOCOS.items():
        linhas += ["", f"## {titulo}", ""]
        do_bloco = [a for a in res["achados"] if a["bloco"] == bloco]
        if not do_bloco:
            linhas.append("Nada encontrado.")
        for a in do_bloco:
            aplica = " (controle de segurança: aplicado por você)" if a["protegido"] else ""
            linhas += [f"### {a['id']} [{a['severidade']}] {a['regra']}", "", f"- Arquivo: `{a['arquivo']}`", f"- {a['explicacao']}", f"- Ajuste: {a['ajuste']}{aplica}", ""]
    return "\n".join(linhas) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("raiz", nargs="?", default=".", type=Path)
    p.add_argument("--home", type=Path, help="pasta do usuário (padrão: a atual)")
    p.add_argument("--so-projeto", action="store_true", help="não lê nada da pasta do usuário")
    p.add_argument("--saida", type=Path, help="pasta dos resultados (padrão: pasta temporária)")
    p.add_argument("--falhar-em", choices=SEVERIDADES, help="sai com 1 se houver achado desta severidade ou maior")
    args = p.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    if not args.raiz.is_dir():
        p.error(f"pasta não encontrada: {args.raiz}")
    res = Inventario(args.raiz, args.home or Path.home(), args.so_projeto).executar()
    saida = (args.saida or Path(tempfile.mkdtemp(prefix="revisar-harness-"))).resolve()
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "harness.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (saida / "harness.md").write_text(relatorio_md(res), encoding="utf-8")
    contagem = Counter(a["severidade"] for a in res["achados"])
    print("Achados: " + ", ".join(f"{s}={contagem[s]}" for s in SEVERIDADES))
    for a in res["achados"]:
        print(f"  {a['id']} {a['severidade']:7} {a['regra']:22} {a['arquivo']}")
    print(f"Resultados: {saida / 'harness.md'} e harness.json")
    if args.falhar_em:
        limite = SEVERIDADES.index(args.falhar_em)
        if any(SEVERIDADES.index(a["severidade"]) <= limite for a in res["achados"]):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
