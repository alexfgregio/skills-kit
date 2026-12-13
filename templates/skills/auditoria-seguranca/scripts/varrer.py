"""Varredura de segurança genérica: roda os scanners de mercado instalados e regras próprias.

Só biblioteca padrão (Python 3.10+), funciona em qualquer projeto. Ferramentas usadas quando presentes no
PATH (ou via ``uvx``/``npx``): Semgrep (SAST, regras OWASP), Bandit (Python), Gitleaks (segredos),
Trivy (dependências, IaC/Dockerfile, segredos), OSV-Scanner (dependências), ``npm``/``pnpm``/``yarn audit``
e Hadolint (Dockerfile). As regras próprias (``REGRAS``) rodam sempre, como rede de segurança.

Cada achado sai normalizado com severidade, categoria OWASP Top 10:2025 (ou LLM Top 10:2025), CWE,
arquivo e linha. Saída: ``achados.json`` e ``achados.md`` na pasta ``--saida``.

Uso: ``python varrer.py [raiz] [--saida DIR] [--sem-ferramentas] [--falhar-em alta]``
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SEVERIDADES = ("critica", "alta", "media", "baixa", "info")
PESOS = {"critica": 25, "alta": 10, "media": 3, "baixa": 1, "info": 0}

OWASP = {
    "A01": "Quebra de controle de acesso",
    "A02": "Configuração insegura",
    "A03": "Falhas na cadeia de suprimentos de software",
    "A04": "Falhas criptográficas",
    "A05": "Injeção",
    "A06": "Design inseguro",
    "A07": "Falhas de autenticação",
    "A08": "Falhas de integridade de software ou dados",
    "A09": "Falhas de log e alerta",
    "A10": "Tratamento incorreto de condições excepcionais",
    "LLM01": "LLM: injeção de prompt",
    "LLM02": "LLM: vazamento de informação sensível",
    "LLM05": "LLM: saída do modelo sem tratamento",
    "LLM06": "LLM: agência excessiva",
}

# Nome (2021 ou 2025) → código 2025, para traduzir os metadados do Semgrep e afins.
OWASP_POR_NOME = [
    ("access control", "A01"), ("server-side request forgery", "A01"), ("ssrf", "A01"),
    ("misconfiguration", "A02"), ("vulnerable and outdated", "A03"), ("supply chain", "A03"),
    ("cryptographic", "A04"), ("sensitive data", "A04"), ("injection", "A05"), ("xss", "A05"),
    ("insecure design", "A06"), ("authentication", "A07"), ("identification", "A07"),
    ("integrity", "A08"), ("deserialization", "A08"), ("logging", "A09"), ("monitoring", "A09"),
    ("exceptional", "A10"), ("xml external", "A02"),
]

# CWE → categoria 2025 (as mais comuns nos scanners).
OWASP_POR_CWE = {
    22: "A01", 200: "A01", 284: "A01", 285: "A01", 352: "A01", 601: "A01", 639: "A01", 862: "A01",
    863: "A01", 918: "A01", 16: "A02", 611: "A02", 614: "A02", 942: "A02", 1004: "A02", 489: "A02",
    1104: "A03", 1395: "A03", 261: "A04", 295: "A04", 319: "A04", 326: "A04", 327: "A04", 328: "A04",
    330: "A04", 338: "A04", 916: "A04", 20: "A05", 77: "A05", 78: "A05", 79: "A05", 89: "A05",
    94: "A05", 95: "A05", 643: "A05", 1336: "A05", 209: "A06", 256: "A06", 259: "A07", 287: "A07",
    306: "A07", 307: "A07", 347: "A07", 384: "A07", 521: "A07", 798: "A07", 345: "A08", 494: "A08",
    502: "A08", 829: "A08", 117: "A09", 532: "A09", 778: "A09", 248: "A10", 390: "A10", 391: "A10",
    396: "A10", 703: "A10", 755: "A10", 636: "A10",
}

PASTAS_IGNORADAS = {
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", "out", "target",
    "vendor", ".next", ".nuxt", "coverage", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox",
    ".idea", ".vscode", ".terraform", "bin", "obj", ".gradle", "Pods", "site-packages", "worktrees",
}
# Nomes que tanto são saída de build quanto pasta de código: se versionados, entram na varredura.
PASTAS_AMBIGUAS = {"bin", "env", "out", "obj", "build", "target", "vendor"}
EXTENSOES_TEXTO = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".kt", ".go", ".rb", ".php", ".cs",
    ".rs", ".swift", ".scala", ".c", ".cc", ".cpp", ".h", ".sh", ".bash", ".ps1", ".yml", ".yaml",
    ".json", ".toml", ".ini", ".cfg", ".conf", ".env", ".properties", ".xml", ".tf", ".html", ".vue",
    ".svelte", ".sql", ".dockerfile", ".gradle",
}
NOMES_TEXTO = {"Dockerfile", "Containerfile", ".env", "docker-compose.yml", "compose.yml", "Jenkinsfile"}
LIMITE_BYTES = 1_000_000
# Marcas na linha que suprimem o achado (já triado): as do Bandit/Semgrep/Ruff/Gitleaks e a própria.
SUPRESSOES = ("nosec", "nosemgrep", "noqa: S", "seguranca:ignorar", "gitleaks:allow")
# A própria skill contém os padrões que procura.
PROPRIA_PASTA = Path(__file__).resolve().parent
RE_TESTE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e|fixtures?|mocks?|examples?)(/|$)|[._-](test|spec)\.")
RE_PLACEHOLDER = re.compile(
    r"(example|exemplo|changeme|change-me|troque|dummy|fake|placeholder|your[_-]|sua[_-]|xxx|\*\*\*|<|\$\{|"
    r"\{\{|os\.environ|getenv|process\.env|test|teste|sample|redacted|none|null|secret_key_here)",
    re.I,
)


# Formatos de segredo reconhecíveis sozinhos (os das regras ``segredo-*``, tolerando valor cortado).
RE_SEGREDO_SOLTO = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:AKIA|ASIA)[0-9A-Z]{8,}|AIza[0-9A-Za-z_\-]{20,}"
    r"|(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{10,}|xox[abprs]-[A-Za-z0-9-]{8,}"
    r"|[sr]k_live_[0-9A-Za-z]{8,}|sk-ant-[A-Za-z0-9_\-]{8,}|sk-(?:proj-)?[A-Za-z0-9_\-]{20,})"
)
# Corpo de chave privada: tudo depois do cabeçalho.
RE_CHAVE_PRIVADA = re.compile(
    r"(-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----(?:\\[rn]|\s)*)([^\s\\\"'`-][\s\S]*)"
)
# Mensagem do B105/B106/B107: o valor vai até a última aspa, mesmo que contenha aspas.
RE_SENHA_BANDIT = re.compile(r"(Possible hardcoded password: ')(.*)(?=')")  # seguranca:ignorar regex da própria varredura, não é senha
# ``nome = valor`` em que o nome indica segredo; o valor vem entre aspas (grupos 2 e 3) ou solto (4 e 5).
RE_ATRIBUICAO = re.compile(
    r"""(?i)(?<![\w.-])"""
    r"""([\w.-]*?(?:password|passwd|pwd|senha|secret|token|api[_-]?key)[\w.-]*+\\?["']?\]?"""
    r"""(?:\s*:\s*[A-Za-z_][\w\[\]| .]*?(?=\s*=))?"""
    r"""\s*(?:===|!==|==|!=|=>|:=|=|:)\s*)"""
    r"""(?:([rbuf]{0,2}\\?(["'`]))((?:\\.|(?!\3)[^\\\n])+)|([^\s"'`,;&#)}\]]+))"""
)
# Valor solto que é código (chamada, atributo, índice), marcador ou palavra da linguagem, não um segredo.
RE_VALOR_CODIGO = re.compile(
    r"(?i)^(?:[$%{<*\[(].*|[A-Za-z_]\w*[.(\[].*|none|null|nil|undefined|true|false|await|new|yield|str|string|bytes|int"
    r"|\d{1,5}|[A-Za-z_]*(?:password|passwd|senha|secret|token|api_?key)[A-Za-z_]*)$"
)


def _cortar(segredo: str) -> str:
    return (segredo[:4] if len(segredo) > 4 else "") + "…"


def _mascarar_atribuicao(m: re.Match[str]) -> str:
    nome, abre, _, entre_aspas, solto = m.groups()
    if entre_aspas is not None:
        marcador = re.fullmatch(r"\$?\{.*\}|<.*>|%\w", entre_aspas)
        return m.group(0) if marcador else nome + abre + _cortar(entre_aspas)
    resto = m.string[m.end() :]
    # "secret: use um cofre" é prosa, não atribuição: depois de ":" o valor solto tem de encerrar o trecho.
    prosa = nome.rstrip().endswith(":") and re.match(r"[ \t]+[^\s#]", resto)
    if prosa or RE_VALOR_CODIGO.match(solto):
        return m.group(0)
    return nome + _cortar(solto)


def mascarar(texto: str) -> str:
    """Esconde os segredos de um texto, deixando só os 4 primeiros caracteres de cada um."""
    texto = RE_CHAVE_PRIVADA.sub(lambda m: m.group(1) + _cortar(m.group(2)), texto)
    texto = RE_SEGREDO_SOLTO.sub(lambda m: _cortar(m.group(0)), texto)
    texto = RE_SENHA_BANDIT.sub(lambda m: m.group(1) + _cortar(m.group(2)), texto)
    return RE_ATRIBUICAO.sub(_mascarar_atribuicao, texto)


# Impedem que o gerenciador de pacotes execute código ou troque de versão a mando do repositório analisado.
AMBIENTE_SEGURO = {
    "YARN_IGNORE_PATH": "1",  # yarnPath / yarn-path
    "COREPACK_ENABLE_PROJECT_SPEC": "0",  # packageManager do package.json
    "COREPACK_ENV_FILE": "0",  # .corepack.env
    "pnpm_config_ignore_pnpmfile": "true",  # .pnpmfile.cjs (pnpm 11+; o npm_config_ vale nos anteriores)
    "npm_config_ignore_pnpmfile": "true",
    "pnpm_config_pm_on_fail": "ignore",  # versão do pnpm pedida em packageManager
    "pnpm_config_manage_package_manager_versions": "false",
    "npm_config_manage_package_manager_versions": "false",
}
# Nomes que um .cmd/.bat recebe sem que o cmd.exe interprete nada neles.
RE_NOME_SEGURO_NO_CMD = re.compile(r"[\w .+@~#/\\-]+")


class Pulada(Exception):
    """A ferramenta não foi rodada de propósito; a mensagem diz por quê."""


@dataclass
class Achado:
    """Um problema de segurança normalizado."""

    ferramenta: str
    regra: str
    severidade: str
    owasp: str
    mensagem: str
    arquivo: str = ""
    linha: int = 0
    cwe: str = ""
    trecho: str = ""
    correcao: str = ""
    em_teste: bool = False

    def chave(self) -> tuple[str, int, str]:
        """Identidade para remover duplicatas entre ferramentas."""
        return (self.arquivo, self.linha, self.owasp)


@dataclass
class Execucao:
    """Como foi a rodada de uma ferramenta."""

    ferramenta: str
    status: str  # "ok" | "ausente" | "erro" | "pulada"
    achados: int = 0
    detalhe: str = ""


@dataclass
class Resultado:
    """Tudo o que a varredura produziu."""

    raiz: str
    stack: list[str] = field(default_factory=list)
    execucoes: list[Execucao] = field(default_factory=list)
    achados: list[Achado] = field(default_factory=list)


# ---------------------------------------------------------------- utilidades


def owasp_de(texto: str = "", cwe: int | None = None, padrao: str = "A06") -> str:
    """Categoria 2025 a partir de um rótulo OWASP qualquer ou de um CWE."""
    if cwe and cwe in OWASP_POR_CWE:
        return OWASP_POR_CWE[cwe]
    baixo = texto.lower()
    for nome, codigo in OWASP_POR_NOME:
        if nome in baixo:
            return codigo
    return padrao


def severidade_de(valor: str) -> str:
    """Normaliza severidades de ferramentas diferentes."""
    v = (valor or "").lower()
    if v in ("critical", "critica", "crítica"):
        return "critica"
    if v in ("high", "error", "alta"):
        return "alta"
    if v in ("medium", "moderate", "warning", "media", "média"):
        return "media"
    if v in ("low", "baixa", "style"):
        return "baixa"
    return "info"


def _cwe_num(valor: Any) -> int | None:
    m = re.search(r"(\d+)", str(valor or ""))
    return int(m.group(1)) if m else None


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


def ambiente() -> dict[str, str]:
    """Ambiente dos subprocessos: o atual mais ``AMBIENTE_SEGURO``.

    No Windows, um ``.cmd`` como o do npm chama ``node`` por nome e o ``cmd.exe`` procuraria primeiro no
    diretório atual, que é o repositório analisado; ``NoDefaultCurrentDirectoryInExePath`` desliga essa busca.
    """
    env = {**os.environ, **AMBIENTE_SEGURO}
    if sys.platform == "win32":
        env["NoDefaultCurrentDirectoryInExePath"] = "1"
    return env


def localizar(nome: str, *, via_uvx: str | None = None, via_npx: str | None = None) -> list[str] | None:
    """Comando para rodar a ferramenta: binário no PATH, ``uvx`` ou ``npx``; ``None`` se não houver."""
    caminho = executavel(nome)
    if caminho:
        return [caminho]
    if via_uvx and (uvx := executavel("uvx")):
        return [uvx, "--python", "3.12", via_uvx]
    if via_npx and (npx := executavel("npx")):
        return [npx, "--yes", via_npx]
    return None


def rodar(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
    """Roda um comando e devolve (código, stdout, stderr)."""
    proc = subprocess.run(
        cmd, cwd=raiz, env=ambiente(), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=tempo, stdin=subprocess.DEVNULL,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _json(texto: str) -> Any:
    texto = texto.strip()
    inicio = min((i for i in (texto.find("{"), texto.find("[")) if i >= 0), default=-1)
    return json.loads(texto[inicio:]) if inicio >= 0 else None


def _cauda(texto: str) -> str:
    linhas = [linha for linha in (texto or "").strip().splitlines() if linha.strip()]
    return linhas[-1] if linhas else "sem mensagem"


def _lista(valor: Any) -> str:
    if isinstance(valor, list):
        return ",".join(str(v) for v in valor)
    return str(valor or "")


def _titulo(modulo: Any, titulo: Any) -> str:
    titulo = str(titulo or "")
    return titulo if titulo.startswith(str(modulo)) else f"{modulo}: {titulo}"


def suprimido(raiz: Path, achado: Achado, cache: dict[str, list[str]]) -> bool:
    """A linha do achado (ou a seguinte/anterior) tem marca de supressão já triada?"""
    if not achado.arquivo or not achado.linha:
        return False
    if achado.arquivo not in cache:
        try:
            cache[achado.arquivo] = (raiz / achado.arquivo).read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
        except OSError:
            cache[achado.arquivo] = []
    linhas = cache[achado.arquivo]
    perto = " ".join(linhas[max(0, achado.linha - 2) : achado.linha + 1])
    return any(marca in perto for marca in SUPRESSOES)


def _rel(raiz: Path, caminho: str) -> str:
    try:
        return Path(caminho).resolve().relative_to(raiz.resolve()).as_posix()
    except (ValueError, OSError):
        return caminho.replace("\\", "/").removeprefix("./")


def _git_ls(raiz: Path, *opcoes: str) -> list[str] | None:
    git = executavel("git")
    if git is None:
        return None
    r = subprocess.run(
        [git, "ls-files", *opcoes], cwd=raiz, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    return r.stdout.splitlines() if r.returncode == 0 else None


def _ignorado(raiz: Path, arquivo: str, ignoradas: set[str]) -> bool:
    partes = Path(arquivo).parts
    if set(partes) & ignoradas:
        return True
    # "env" versionado entra, menos quando é um ambiente virtual.
    return any(
        parte == "env" and any(raiz.joinpath(*partes[:j], "pyvenv.cfg").is_file() for j in range(i + 1, len(partes)))
        for i, parte in enumerate(partes)
    )


def listar_arquivos(raiz: Path) -> list[str]:
    """Arquivos do projeto (``git ls-files`` respeita o .gitignore; senão, percorre o disco)."""
    if (raiz / ".git").exists():
        versionados = _git_ls(raiz, "-c")
        soltos = _git_ls(raiz, "-o", "--exclude-standard")
        if versionados is not None and soltos is not None:
            grupos = ((versionados, PASTAS_IGNORADAS - PASTAS_AMBIGUAS), (soltos, PASTAS_IGNORADAS))
            return [
                f for lista, ignoradas in grupos for f in lista
                if f and not _ignorado(raiz, f, ignoradas) and (raiz / f).is_file()
            ]
    arquivos: list[str] = []
    for pasta, subpastas, nomes in os.walk(raiz):
        subpastas[:] = [s for s in subpastas if s not in PASTAS_IGNORADAS]
        for n in nomes:
            arquivos.append((Path(pasta) / n).relative_to(raiz).as_posix())
    return arquivos


def detectar_stack(arquivos: list[str]) -> list[str]:
    """Linguagens e plataformas presentes, para escolher ferramentas e checklist."""
    nomes = {Path(a).name for a in arquivos}
    exts = Counter(Path(a).suffix for a in arquivos)
    stack = []
    if exts[".py"] or nomes & {"pyproject.toml", "requirements.txt", "setup.py"}:
        stack.append("python")
    if nomes & {"package.json"}:
        stack.append("node")
    if exts[".ts"] + exts[".tsx"]:
        stack.append("typescript")
    if exts[".go"]:
        stack.append("go")
    if exts[".java"] + exts[".kt"]:
        stack.append("jvm")
    if exts[".php"]:
        stack.append("php")
    if exts[".rb"]:
        stack.append("ruby")
    if exts[".cs"]:
        stack.append("dotnet")
    if any(n.startswith(("Dockerfile", "Containerfile")) or n.endswith(".dockerfile") for n in nomes):
        stack.append("docker")
    if exts[".tf"]:
        stack.append("terraform")
    if any(a.startswith(".github/workflows/") for a in arquivos):
        stack.append("github-actions")
    return stack


# ---------------------------------------------------------------- regras próprias

Regra = tuple[str, str, str, int, str, str, str, tuple[str, ...]]
# (id, regex, severidade, cwe, owasp, mensagem, correção, globs de arquivo — vazio = todos)
REGRAS: list[Regra] = [
    ("segredo-chave-privada", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----", "critica",
     798, "A07", "Chave privada versionada", "Remova do repositório, revogue a chave e use um cofre.", ()),
    ("segredo-aws", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "critica", 798, "A07", "Chave de acesso AWS",
     "Revogue a chave e leia de variável de ambiente ou cofre.", ()),
    ("segredo-google", r"\bAIza[0-9A-Za-z_\-]{35}\b", "alta", 798, "A07", "Chave de API Google",
     "Revogue a chave e leia de variável de ambiente ou cofre.", ()),
    ("segredo-github", r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{30,}\b", "critica", 798, "A07",
     "Token do GitHub", "Revogue o token e use segredos do CI.", ()),
    ("segredo-slack", r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b", "alta", 798, "A07", "Token do Slack",
     "Revogue o token e use variável de ambiente.", ()),
    ("segredo-stripe", r"\b[sr]k_live_[0-9A-Za-z]{20,}\b", "critica", 798, "A07", "Chave live do Stripe",
     "Revogue a chave e use variável de ambiente.", ()),
    ("segredo-ia", r"\b(?:sk-ant-[A-Za-z0-9_\-]{20,}|sk-(?:proj-)?[A-Za-z0-9]{32,})\b", "critica", 798,
     "A07", "Chave de API de provedor de IA", "Revogue a chave e use variável de ambiente.", ()),
    ("segredo-generico",
     r"""(?i)\b(?:password|passwd|senha|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)\b"""
     r"""\s*[:=]\s*["']([^"'\s]{8,})["']""",
     "alta", 798, "A07", "Credencial fixa no código",
     "Leia de variável de ambiente ou cofre; revogue o valor se já foi publicado.", ()),
    ("sql-concatenado",
     r"""(?i)(?:execute|query|raw|cursor\.execute|\.exec)\s*\(\s*(?:f["']|["'][^"']*\b(?:select|insert|update|delete)\b[^"']*["']\s*(?:\+|%|\.format))""",
     "alta", 89, "A05", "SQL montado com concatenação/formatação de string",
     "Use consulta parametrizada (placeholders do driver ou ORM).", ()),
    ("shell-injecao", r"(?:subprocess\.\w+\([^)]*shell\s*=\s*True|os\.system\(|os\.popen\(|child_process\.exec\(|\bexecSync\()",
     "alta", 78, "A05", "Comando de shell montado em tempo de execução",
     "Use a forma com lista de argumentos (sem shell) e valide a entrada.", ()),
    ("eval-dinamico", r"(?<![\w.])(?:eval|exec)\s*\((?!\s*\))|new Function\(", "alta", 95, "A05",
     "eval/exec de código dinâmico", "Remova o eval; use um parser ou mapa de funções permitido.",
     ("*.py", "*.js", "*.ts", "*.jsx", "*.tsx", "*.mjs", "*.php", "*.rb")),
    ("xss-html-cru", r"dangerouslySetInnerHTML|\.innerHTML\s*=|v-html=|\{\{\{|\|\s*safe\b|mark_safe\(|html_safe",
     "media", 79, "A05", "HTML inserido sem escape",
     "Renderize como texto ou sanitize (ex.: DOMPurify) antes de inserir.", ()),
    ("desserializacao", r"pickle\.loads?\(|yaml\.load\((?![^)]*SafeLoader)|marshal\.loads|ObjectInputStream|unserialize\(",  # seguranca:ignorar padrão da regra, não desserializa nada
     "alta", 502, "A08", "Desserialização insegura",
     "Use formatos sem execução (JSON, yaml.safe_load) e valide a origem.", ()),
    ("tls-desligado", r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]?0",
     "alta", 295, "A04", "Verificação de certificado TLS desligada",
     "Mantenha a verificação; para CA interna, configure o bundle da CA.", ()),
    ("hash-fraco", r"\b(?:md5|sha1)\s*\(|hashlib\.(?:md5|sha1)\(|createHash\(\s*['\"](?:md5|sha1)['\"]",
     "media", 328, "A04", "Hash fraco (MD5/SHA-1)",
     "Senhas: argon2/bcrypt/scrypt. Integridade: SHA-256+. Ignore se for só checksum não-crítico.", ()),
    ("aleatorio-fraco", r"(?:\brandom\.(?:random|randint|choice)\(|Math\.random\(\)).{0,60}(?i:token|senha|password|secret|otp|nonce|salt)",
     "media", 338, "A04", "Aleatório não criptográfico para segredo",
     "Use secrets (Python) ou crypto.randomUUID/getRandomValues.", ()),
    ("jwt-sem-verificar", r"verify_signature['\"]?\s*:\s*False|algorithms\s*=\s*\[\s*['\"]none['\"]|jwt\.decode\([^)]*verify\s*=\s*False",
     "critica", 347, "A07", "JWT aceito sem verificar assinatura",
     "Verifique a assinatura e fixe os algoritmos aceitos.", ()),
    ("cors-aberto", r"""(?i)(?:allow_origins\s*=\s*\[\s*["']\*["']|Access-Control-Allow-Origin["']?\s*[:,]\s*["']\*|origin\s*:\s*["']\*["']|cors\(\s*\))""",
     "media", 942, "A02", "CORS liberado para qualquer origem",
     "Liste as origens permitidas; nunca combine * com credenciais.", ()),
    ("debug-ligado", r"""(?i)\b(?:DEBUG\s*=\s*True|app\.run\([^)]*debug\s*=\s*True|FLASK_DEBUG\s*=\s*1|APP_DEBUG\s*=\s*true)""",
     "media", 489, "A02", "Modo debug ligado", "Desligue em produção e leia do ambiente.", ()),
    ("cookie-inseguro", r"""(?i)(?:secure|httponly)\s*[:=]\s*false|SESSION_COOKIE_SECURE\s*=\s*False""",
     "media", 614, "A02", "Cookie sem Secure/HttpOnly", "Use Secure, HttpOnly e SameSite.", ()),
    ("bind-todas-interfaces", r"""(?:host\s*=\s*["']0\.0\.0\.0["']|--host\s+0\.0\.0\.0)""",
     "baixa", 16, "A02", "Serviço escutando em todas as interfaces",
     "Confirme que é intencional (container) e que há proxy/firewall na frente.", ()),
    ("excecao-engolida", r"except\s*(?:Exception)?\s*:\s*\n\s*pass\b|catch\s*\([^)]*\)\s*\{\s*\}",
     "baixa", 390, "A10", "Exceção engolida em silêncio",
     "Trate o erro, registre em log e falhe fechado (negue acesso) quando for verificação.", ()),
    ("erro-exposto", r"traceback\.format_exc\(\)|res\.(?:send|json)\(\s*(?:err|error)(?:\.stack)?\s*\)|\.stack\b.*res\.",
     "media", 209, "A10", "Detalhe interno de erro devolvido ao cliente",
     "Devolva mensagem genérica com id de correlação e registre o detalhe só no log.", ()),
    ("log-de-segredo", r"(?i)(?:log(?:ger)?\.\w+|print|console\.\w+)\([^)\n]{0,80}(?:\{|\+\s*|,\s*|%\s*\(?)[\w.]*(?:password|senha|token|secret|api_?key)\w*\s*[)},\]]",
     "media", 532, "A09", "Possível segredo escrito em log", "Remova ou mascare o valor antes de logar.", ()),
    ("ssrf-url-do-usuario", r"(?:requests\.(?:get|post)|httpx\.(?:get|post)|fetch|axios\.(?:get|post)|urlopen)\(\s*(?:req|request)\.(?:query|body|params|args|json|GET|POST)",
     "alta", 918, "A01", "Requisição para URL vinda do usuário (SSRF)",
     "Valide contra lista de hosts permitidos e bloqueie IPs internos/metadados.", ()),
    ("path-traversal", r"(?:open|send_file|sendFile|readFile|createReadStream)\(\s*(?:[^)]*\+\s*)?(?:req|request)\.(?:query|params|args|body)",
     "alta", 22, "A01", "Caminho de arquivo vindo do usuário",
     "Normalize, resolva e confirme que fica dentro da pasta permitida.", ()),
    ("redirect-aberto", r"redirect\(\s*(?:req|request)\.(?:query|args|params|GET)",
     "media", 601, "A01", "Redirecionamento para destino do usuário",
     "Aceite só caminhos relativos ou hosts de uma lista.", ()),
    ("docker-latest", r"^\s*FROM\s+[^\s:@]+(?::latest)?\s*(?:AS\s+\w+)?\s*$", "baixa", 1104, "A03",
     "Imagem base sem versão fixa", "Fixe a tag (e de preferência o digest @sha256).",
     ("Dockerfile*", "*.dockerfile", "Containerfile")),
    ("docker-add-remoto", r"^\s*ADD\s+https?://", "media", 494, "A08",
     "ADD de URL remota sem verificação", "Baixe com checksum verificado ou use COPY.",
     ("Dockerfile*", "*.dockerfile", "Containerfile")),
    ("curl-pipe-shell", r"(?:curl|wget)\s[^|\n]*\|\s*(?:sudo\s+)?(?:ba)?sh\b", "media", 494, "A08",
     "Script remoto executado sem verificação", "Baixe, confira o checksum/assinatura e só então execute.", ()),
    ("actions-sem-pin", r"uses:\s*[\w.-]+/[\w.-]+@(?:main|master|latest)\b", "media", 829, "A03",
     "Action do GitHub em ramo móvel", "Fixe a versão (de preferência pelo SHA do commit).",
     (".github/workflows/*",)),
    ("actions-injecao", r"run:.*\$\{\{\s*github\.event\.(?:issue|pull_request|comment|review|head_commit)\.[\w.]*(?:title|body|message|ref|label)",
     "alta", 78, "A05", "Expressão do evento interpolada direto no shell do workflow",
     "Passe o valor por env: e use \"$VAR\" entre aspas.", (".github/workflows/*",)),
    ("llm-prompt-concatenado", r"""(?i)(?:system|prompt|instructions?)\s*[:=+]\s*f?["'`].{0,120}(?:\{|\$\{)\s*(?:user|input|query|question|pergunta|message|req\.)""",
     "media", 77, "LLM01", "Entrada do usuário interpolada no prompt de sistema",
     "Separe instruções de dados (mensagens distintas, delimitadores) e trate a entrada como não confiável.", ()),
    ("llm-saida-executada", r"(?:eval|exec|subprocess\.\w+|os\.system|cursor\.execute)\(\s*(?:response|completion|output|resposta|llm_?\w*|result)\b",
     "alta", 94, "LLM05", "Saída do modelo executada como código/comando/SQL",
     "Nunca execute a saída do modelo; valide contra um esquema e use lista de ações permitidas.", ()),
]

REGRAS_COMPILADAS = [(r, re.compile(r[1], re.M)) for r in REGRAS]


def _casa_glob(arquivo: str, globs: tuple[str, ...]) -> bool:
    nome = Path(arquivo).name
    return not globs or any(fnmatch.fnmatch(nome, g) or fnmatch.fnmatch(arquivo, g) for g in globs)


def regras_proprias(raiz: Path, arquivos: list[str]) -> list[Achado]:
    """Aplica ``REGRAS`` linha a linha (multilinha para exceção engolida)."""
    achados: list[Achado] = []
    for arquivo in arquivos:
        p = Path(arquivo)
        if (raiz / arquivo).resolve().parent == PROPRIA_PASTA:
            continue
        if p.suffix.lower() not in EXTENSOES_TEXTO and p.name not in NOMES_TEXTO and not p.name.startswith(
            ("Dockerfile", ".env")
        ):
            continue
        if p.name.startswith(".env") and p.name not in (".env",) and "example" in p.name:
            continue
        try:
            caminho = raiz / arquivo
            if caminho.stat().st_size > LIMITE_BYTES:
                continue
            texto = caminho.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        em_teste = bool(RE_TESTE.search(arquivo))
        linhas = texto.splitlines()
        for (rid, _, sev, cwe, owasp, msg, fix, globs), rx in REGRAS_COMPILADAS:
            if not _casa_glob(arquivo, globs):
                continue
            for m in rx.finditer(texto):
                if rid == "segredo-generico" and RE_PLACEHOLDER.search(m.group(1)):
                    continue
                n = texto.count("\n", 0, m.start()) + 1
                trecho = linhas[n - 1].strip() if n <= len(linhas) else ""
                fim = texto.count("\n", 0, m.end()) + 1
                vizinhas = " ".join(linhas[max(0, n - 1) : min(len(linhas), fim + 1)])
                if any(marca in vizinhas for marca in SUPRESSOES):
                    continue
                achados.append(
                    Achado("regras-proprias", rid, "baixa" if em_teste and sev != "critica" else sev,
                           owasp, msg, arquivo, n, f"CWE-{cwe}", trecho, fix, em_teste)
                )
    # .env versionado
    for arquivo in arquivos:
        nome = Path(arquivo).name
        if nome == ".env" or (nome.startswith(".env.") and not re.search(r"example|sample|template|dist", nome)):
            achados.append(Achado("regras-proprias", "env-versionado", "alta", "A02",
                                  "Arquivo .env dentro do projeto (fora do .gitignore?)", arquivo, 0, "CWE-538",
                                  "", "Adicione ao .gitignore, remova do histórico e troque os segredos."))
    return achados


# ---------------------------------------------------------------- ferramentas externas


@contextmanager
def _relatorio_cru(arq: Path) -> Iterator[Path]:
    """Apaga o relatório da ferramenta ao sair, com ou sem erro: ele traz os segredos sem máscara."""
    try:
        yield arq
    finally:
        arq.unlink(missing_ok=True)


def ferramenta_semgrep(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """Semgrep com os conjuntos OWASP Top 10, segredos e segurança geral."""
    cmd = localizar("semgrep", via_uvx="semgrep")
    if not cmd:
        raise FileNotFoundError
    with _relatorio_cru(saida / "semgrep.json") as arq:
        _, _, err = rodar(cmd + ["scan", "--config", "p/owasp-top-ten", "--config", "p/secrets", "--config",
                     "p/security-audit", "--json", "--quiet", "--metrics=off", "--output", str(arq), "."],
              raiz, tempo)
        if not arq.exists():
            raise RuntimeError(f"semgrep não gerou saída: {_cauda(err)}")
        dados = json.loads(arq.read_text(encoding="utf-8", errors="replace"))
    out = []
    for r in dados.get("results", []):
        extra = r.get("extra", {})
        meta = extra.get("metadata", {})
        cwe = _cwe_num((meta.get("cwe") or [""])[0] if isinstance(meta.get("cwe"), list) else meta.get("cwe"))
        rotulo = " ".join(meta.get("owasp", [])) if isinstance(meta.get("owasp"), list) else str(meta.get("owasp", ""))
        out.append(Achado("semgrep", r.get("check_id", "").rsplit(".", 1)[-1],
                          severidade_de(meta.get("impact") or extra.get("severity", "")),
                          owasp_de(rotulo, cwe), extra.get("message", "").strip(),
                          _rel(raiz, r.get("path", "")), int(r.get("start", {}).get("line", 0)),
                          f"CWE-{cwe}" if cwe else "",
                          "" if extra.get("lines") == "requires login" else (extra.get("lines") or "").strip()))
    return out


def ferramenta_bandit(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """Bandit para código Python."""
    cmd = localizar("bandit", via_uvx="bandit")
    if not cmd:
        raise FileNotFoundError
    # Pasta ambígua com arquivo versionado não pode ir para o -x.
    presentes = {Path(a).parts[0] for a in listar_arquivos(raiz) if len(Path(a).parts) > 1}
    excl = ",".join(f"./{p}" for p in sorted(PASTAS_IGNORADAS - (PASTAS_AMBIGUAS & presentes)))
    _, out_txt, err = rodar(cmd + ["-r", ".", "-f", "json", "-q", "-s", "B101", "-x", excl], raiz, tempo)
    dados = _json(out_txt)
    if dados is None:
        raise RuntimeError(f"bandit não gerou saída: {_cauda(err)}")
    out = []
    for r in dados.get("results", []):
        cwe = _cwe_num((r.get("issue_cwe") or {}).get("id"))
        arquivo = _rel(raiz, r.get("filename", ""))
        em_teste = bool(RE_TESTE.search(arquivo))
        sev = severidade_de(r.get("issue_severity", ""))
        if r.get("issue_confidence") == "LOW" and sev in SEVERIDADES[:3]:
            sev = SEVERIDADES[SEVERIDADES.index(sev) + 1]  # baixa confiança: um nível abaixo
        out.append(Achado("bandit", f"{r.get('test_id')}-{r.get('test_name')}",
                          "baixa" if em_teste else sev, owasp_de(cwe=cwe), r.get("issue_text", ""),
                          arquivo, int(r.get("line_number", 0)), f"CWE-{cwe}" if cwe else "",
                          (r.get("code") or "").strip().splitlines()[0] if r.get("code") else "",
                          em_teste=em_teste))
    return out


def ferramenta_gitleaks(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """Gitleaks: segredos no diretório (e no histórico, se for repositório git)."""
    cmd = localizar("gitleaks")
    if not cmd:
        raise FileNotFoundError
    with _relatorio_cru(saida / "gitleaks.json") as arq:
        modo = ["detect", "--source", "."] if (raiz / ".git").exists() else ["detect", "--no-git", "--source", "."]
        rodar(cmd + modo + ["--redact", "--no-banner", "--report-format", "json", "--report-path", str(arq)],
              raiz, tempo)
        dados = json.loads(arq.read_text(encoding="utf-8", errors="replace") or "[]") if arq.exists() else []
    return [
        Achado("gitleaks", r.get("RuleID", ""), "critica", "A07",
               f"Segredo: {r.get('Description', '')}" + (f" (commit {r['Commit'][:8]})" if r.get("Commit") else ""),
               _rel(raiz, r.get("File", "")), int(r.get("StartLine", 0)), "CWE-798",
               correcao="Revogue o segredo (já está no histórico) e reescreva o histórico se o repo for público.")
        for r in dados
    ]


def ferramenta_trivy(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """Trivy fs: dependências vulneráveis, configuração de IaC/Dockerfile e segredos."""
    cmd = localizar("trivy")
    if not cmd:
        raise FileNotFoundError
    with _relatorio_cru(saida / "trivy.json") as arq:
        rodar(cmd + ["fs", "--scanners", "vuln,misconfig,secret", "--format", "json", "--quiet",
                     "--output", str(arq), "."], raiz, tempo)
        dados = json.loads(arq.read_text(encoding="utf-8", errors="replace")) if arq.exists() else {}
    out = []
    for res in dados.get("Results", []) or []:
        alvo = _rel(raiz, res.get("Target", ""))
        for v in res.get("Vulnerabilities", []) or []:
            fix = v.get("FixedVersion")
            out.append(Achado("trivy", v.get("VulnerabilityID", ""), severidade_de(v.get("Severity", "")),
                              "A03", f"{v.get('PkgName')} {v.get('InstalledVersion')}: {v.get('Title', '')}",
                              alvo, 0, _lista(v.get("CweIDs"))[:40],
                              correcao=f"Atualize para {fix}." if fix else "Sem versão corrigida: avalie trocar/mitigar."))
        for m in res.get("Misconfigurations", []) or []:
            out.append(Achado("trivy", m.get("ID", ""), severidade_de(m.get("Severity", "")), "A02",
                              m.get("Title", ""), alvo, int((m.get("CauseMetadata") or {}).get("StartLine") or 0),
                              correcao=m.get("Resolution", "")))
        for s in res.get("Secrets", []) or []:
            out.append(Achado("trivy", s.get("RuleID", ""), severidade_de(s.get("Severity", "")), "A07",
                              f"Segredo: {s.get('Title', '')}", alvo, int(s.get("StartLine", 0)), "CWE-798"))
    return out


def ferramenta_osv(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """OSV-Scanner: dependências com vulnerabilidade conhecida (base OSV.dev)."""
    cmd = localizar("osv-scanner")
    if not cmd:
        raise FileNotFoundError
    _, out_txt, _ = rodar(cmd + ["scan", "source", "-r", "--format", "json", "."], raiz, tempo)
    dados = _json(out_txt) or {}
    out = []
    for res in dados.get("results", []):
        alvo = _rel(raiz, (res.get("source") or {}).get("path", ""))
        for pac in res.get("packages", []):
            info = pac.get("package", {})
            grupos = {g.get("ids", [""])[0]: g.get("max_severity", "") for g in pac.get("groups", [])}
            for v in pac.get("vulnerabilities", []):
                cvss = grupos.get(v.get("id"), "")
                try:
                    nota = float(cvss)
                    sev = "critica" if nota >= 9 else "alta" if nota >= 7 else "media" if nota >= 4 else "baixa"
                except ValueError:
                    sev = "media"
                out.append(Achado("osv-scanner", v.get("id", ""), sev, "A03",
                                  f"{info.get('name')} {info.get('version')}: {v.get('summary', '')}", alvo))
    return out


def _yarnrc_que_executa(raiz: Path) -> Path | None:
    """O ``.yarnrc``/``.yarnrc.yml`` do repositório que faria o Yarn carregar código dele, se houver.

    Sem parser de YAML, recusa na dúvida: menção a ``yarnPath`` ou ``plugins``, ou barra invertida (que pode
    esconder o nome da chave).
    """
    raiz = raiz.resolve()
    topo = next((p for p in (raiz, *raiz.parents) if (p / ".git").exists()), raiz)
    for pasta in (raiz, *raiz.parents):
        for nome in (".yarnrc.yml", ".yarnrc"):
            rc = pasta / nome
            if rc.is_file() and re.search(r"(?i)yarn-?path|plugins|\\", rc.read_text("utf-8", errors="replace")):
                return rc
        if pasta == topo:
            break
    return None


def _args_yarn(cmd: list[str], raiz: Path, tempo: int) -> list[str]:
    """Argumentos do audit conforme a versão; recusa rodar se o repositório puder injetar código."""
    rc = _yarnrc_que_executa(raiz)
    if rc:
        raise Pulada(f"{rc.name} do repositório define yarnPath/plugins (ou escapes): yarn audit não rodado")
    with tempfile.TemporaryDirectory() as neutra:  # a versão é perguntada fora do repositório
        _, versao, _ = rodar(cmd + ["--version"], Path(neutra), tempo)
    maior = re.match(r"\s*(\d+)\.", versao)
    if not maior:
        raise RuntimeError("versão do yarn não identificada")
    # No Yarn 1 não existe "yarn npm": ele rodaria o script "npm" do package.json analisado.
    return ["audit", "--json"] if maior.group(1) == "1" else ["npm", "audit", "--json"]


def _audit_yarn_classico(texto: str) -> dict[str, Any]:
    """O Yarn 1 devolve uma linha JSON por evento; junta os avisos no formato do npm 6."""
    eventos = [json.loads(linha) for linha in texto.splitlines() if linha.startswith("{")]
    avisos = [e["data"]["advisory"] for e in eventos if e.get("type") == "auditAdvisory"]
    return {"advisories": {a.get("id"): a for a in avisos}}


def ferramenta_audit_js(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """``pnpm``/``npm``/``yarn audit`` conforme o lockfile presente."""
    if (raiz / "pnpm-lock.yaml").exists():
        gerente = "pnpm"
    elif (raiz / "package-lock.json").exists():
        gerente = "npm"
    elif (raiz / "yarn.lock").exists():
        gerente = "yarn"
    else:
        return []
    cmd = localizar(gerente)
    if not cmd:
        raise FileNotFoundError
    if gerente == "yarn":
        args = _args_yarn(cmd, raiz, tempo)
    elif gerente == "pnpm":
        args = ["--config.ignore-pnpmfile=true", "audit", "--json"]
    else:
        args = ["audit", "--json"]
    _, out_txt, _ = rodar(cmd + args, raiz, tempo)
    out = []
    try:
        classico = gerente == "yarn" and args[0] == "audit"
        dados = (_audit_yarn_classico(out_txt) if classico else _json(out_txt)) or {}
    except json.JSONDecodeError:
        dados = {}
    for adv in (dados.get("advisories") or {}).values():  # pnpm / npm v6
        out.append(Achado(f"{gerente}-audit", str(adv.get("github_advisory_id") or adv.get("id")),
                          severidade_de(adv.get("severity", "")), "A03",
                          _titulo(adv.get("module_name"), adv.get("title")), "package.json",
                          cwe=_lista(adv.get("cwe"))[:40],
                          correcao=f"Atualize para {adv.get('patched_versions')}."))
    for nome, vul in (dados.get("vulnerabilities") or {}).items():  # npm v7+
        via = [v for v in vul.get("via", []) if isinstance(v, dict)]
        titulo = via[0].get("title", "") if via else "dependência vulnerável (transitiva)"
        out.append(Achado(f"{gerente}-audit", nome, severidade_de(vul.get("severity", "")), "A03",
                          f"{nome}: {titulo}", "package.json",
                          correcao="Rode `npm audit fix` ou atualize a dependência." if vul.get("fixAvailable")
                          else "Sem correção automática: atualize o pacote pai ou substitua."))
    return out


def ferramenta_hadolint(raiz: Path, tempo: int, saida: Path) -> list[Achado]:
    """Hadolint em cada Dockerfile."""
    cmd = localizar("hadolint")
    if not cmd:
        raise FileNotFoundError
    out = []
    for arquivo in listar_arquivos(raiz):
        nome = Path(arquivo).name
        if not (nome.startswith(("Dockerfile", "Containerfile")) or nome.endswith(".dockerfile")):
            continue
        if cmd[0].lower().endswith((".cmd", ".bat")) and not RE_NOME_SEGURO_NO_CMD.fullmatch(arquivo):
            out.append(Achado("hadolint", "nome-nao-analisado", "info", "A05",
                              "Não analisado: o nome tem caracteres que o cmd.exe interpretaria "
                              "(hadolint instalado como .cmd/.bat).", arquivo))
            continue
        _, out_txt, _ = rodar(cmd + ["-f", "json", arquivo], raiz, tempo)
        for r in _json(out_txt) or []:
            sev = {"error": "media", "warning": "baixa"}.get(r.get("level", ""), "info")
            out.append(Achado("hadolint", r.get("code", ""), sev, "A02", r.get("message", ""), arquivo,
                              int(r.get("line", 0))))
    return out


FERRAMENTAS: list[tuple[str, Callable[[Path, int, Path], list[Achado]], set[str] | None, str]] = [
    ("semgrep", ferramenta_semgrep, None, "pip install semgrep  (ou uvx semgrep)"),
    ("bandit", ferramenta_bandit, {"python"}, "pip install bandit  (ou uvx bandit)"),
    ("gitleaks", ferramenta_gitleaks, None, "https://github.com/gitleaks/gitleaks/releases (brew/winget/scoop)"),
    ("trivy", ferramenta_trivy, None, "https://trivy.dev (brew/winget/scoop/apt)"),
    ("osv-scanner", ferramenta_osv, None, "https://github.com/google/osv-scanner/releases (go install/brew/scoop)"),
    ("audit-js", ferramenta_audit_js, {"node"}, "vem com npm/pnpm/yarn"),
    ("hadolint", ferramenta_hadolint, {"docker"}, "https://github.com/hadolint/hadolint/releases"),
]


# ---------------------------------------------------------------- consolidação e relatório


def _sanear(achado: Achado) -> None:
    """Mascara e só então corta: cortar antes deixaria pedaço de segredo irreconhecível."""
    achado.trecho = mascarar(achado.trecho[:4000])[:160]
    achado.mensagem = mascarar(achado.mensagem[:4000])[:300]


def deduplicar(achados: list[Achado]) -> list[Achado]:
    """Remove repetidos (mesmo arquivo, linha e problema) mantendo a maior severidade."""
    melhores: dict[tuple[str, int, str], Achado] = {}
    for a in achados:
        k = a.chave() if a.linha else (a.arquivo, 0, a.regra)
        atual = melhores.get(k)
        if atual is None or SEVERIDADES.index(a.severidade) < SEVERIDADES.index(atual.severidade):
            melhores[k] = a
    return sorted(melhores.values(), key=lambda a: (SEVERIDADES.index(a.severidade), a.owasp, a.arquivo, a.linha))


def nota(achados: list[Achado]) -> tuple[int, str]:
    """Nota de 0 a 100 (desconta por severidade, fora testes, até 3× por regra) e conceito A–F."""
    # A mesma regra repetida conta no máximo 3 vezes: é uma causa só, não N problemas.
    por_regra = Counter((a.ferramenta, a.regra, a.severidade) for a in achados if not a.em_teste)
    pontos = sum(PESOS[sev] * min(qtd, 3) for (_, _, sev), qtd in por_regra.items())
    n = max(0, 100 - pontos)
    conceito = "A" if n >= 90 else "B" if n >= 75 else "C" if n >= 60 else "D" if n >= 40 else "F"
    if any(a.severidade == "critica" and not a.em_teste for a in achados):
        conceito = max(conceito, "D")  # achado crítico limita o conceito a D
    return n, conceito


def relatorio_md(res: Resultado) -> str:
    """Resumo bruto em Markdown (a skill transforma em relatório final após triagem)."""
    n, conceito = nota(res.achados)
    sev = Counter(a.severidade for a in res.achados)
    cat = Counter(a.owasp for a in res.achados)
    out = [
        "# Varredura de segurança (bruta, antes da triagem)", "",
        f"Projeto: `{res.raiz}` — stack: {', '.join(res.stack) or 'não detectada'}", "",
        f"**Nota automática: {n}/100 (conceito {conceito})** — "
        + ", ".join(f"{s}: {sev[s]}" for s in SEVERIDADES if sev[s]) if res.achados else
        f"**Nota automática: {n}/100 (conceito {conceito})** — nenhum achado automático.",
        "", "## Cobertura das ferramentas", "", "| Ferramenta | Status | Achados | Detalhe |", "|---|---|---:|---|",
    ]
    out += [f"| {e.ferramenta} | {e.status} | {e.achados} | {e.detalhe} |" for e in res.execucoes]
    out += ["", "## Por categoria", "", "| Categoria | Achados |", "|---|---:|"]
    out += [f"| {c} {OWASP.get(c, '')} | {cat[c]} |" for c in sorted(cat)]
    out += ["", "## Achados", "", "| # | Sev. | Cat. | Onde | Problema | Ferramenta/regra |", "|---:|---|---|---|---|---|"]
    em_teste = [a for a in res.achados if a.em_teste]
    for i, a in enumerate((a for a in res.achados if not a.em_teste), 1):
        onde = f"`{a.arquivo}:{a.linha}`" if a.linha else f"`{a.arquivo}`" if a.arquivo else "—"
        msg = a.mensagem.replace("|", "\\|").replace("\n", " ")[:180]
        out.append(f"| {i} | {a.severidade}{' (teste)' if a.em_teste else ''} | {a.owasp} | {onde} | {msg} | {a.ferramenta}/{a.regra} |")
    if em_teste:
        out += ["", f"{len(em_teste)} achado(s) em arquivos de teste omitidos daqui e da nota "
                "(lista completa em achados.json)."]
    return "\n".join(out) + "\n"


def varrer(raiz: Path, saida: Path, *, com_ferramentas: bool = True, tempo: int = 600) -> Resultado:
    """Roda tudo e devolve o resultado consolidado."""
    arquivos = listar_arquivos(raiz)
    res = Resultado(str(raiz), detectar_stack(arquivos))
    todos: list[Achado] = []
    proprias = regras_proprias(raiz, arquivos)
    res.execucoes.append(Execucao("regras-proprias", "ok", len(proprias), f"{len(REGRAS)} regras"))
    todos += proprias
    for nome, fn, requer, instalar in FERRAMENTAS:
        if not com_ferramentas:
            res.execucoes.append(Execucao(nome, "pulada", detalhe="--sem-ferramentas"))
            continue
        if requer and not requer & set(res.stack):
            res.execucoes.append(Execucao(nome, "pulada", detalhe="não se aplica à stack"))
            continue
        try:
            achados = fn(raiz, tempo, saida)
            res.execucoes.append(Execucao(nome, "ok", len(achados)))
            todos += achados
        except Pulada as aviso:
            res.execucoes.append(Execucao(nome, "pulada", detalhe=str(aviso)))
        except FileNotFoundError:
            res.execucoes.append(Execucao(nome, "ausente", detalhe=f"instale: {instalar}"))
        except (subprocess.SubprocessError, json.JSONDecodeError, OSError, ValueError, RuntimeError) as erro:
            res.execucoes.append(Execucao(nome, "erro", detalhe=mascarar(str(erro)[:4000])[:150]))
    cache: dict[str, list[str]] = {}
    res.achados = deduplicar([a for a in todos if not suprimido(raiz, a, cache)])
    for achado in res.achados:  # ponto único: nada chega a achados.json/.md sem passar por aqui
        _sanear(achado)
    return res


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("raiz", nargs="?", default=".", type=Path)
    p.add_argument("--saida", type=Path, help="pasta dos resultados (padrão: pasta temporária)")
    p.add_argument("--sem-ferramentas", action="store_true", help="só as regras próprias (rápido)")
    p.add_argument("--tempo", type=int, default=600, help="tempo máximo por ferramenta, em segundos")
    p.add_argument("--falhar-em", choices=SEVERIDADES[:4], help="sai com 1 se houver achado desta severidade ou maior")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raiz = args.raiz.resolve()
    saida = (args.saida or Path(tempfile.mkdtemp(prefix="auditoria-seguranca-"))).resolve()
    saida.mkdir(parents=True, exist_ok=True)
    res = varrer(raiz, saida, com_ferramentas=not args.sem_ferramentas, tempo=args.tempo)
    n, conceito = nota(res.achados)
    (saida / "achados.json").write_text(
        json.dumps({**asdict(res), "nota": n, "conceito": conceito}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (saida / "achados.md").write_text(relatorio_md(res), encoding="utf-8")
    sev = Counter(a.severidade for a in res.achados)
    print(f"Nota automática {n}/100 ({conceito}); " + ", ".join(f"{s}={sev[s]}" for s in SEVERIDADES))
    for e in res.execucoes:
        print(f"  {e.ferramenta:16} {e.status:8} {e.achados:4}  {e.detalhe}")
    print(f"Resultados: {saida / 'achados.md'} e achados.json")
    if args.falhar_em:
        limite = SEVERIDADES.index(args.falhar_em)
        if any(SEVERIDADES.index(a.severidade) <= limite and not a.em_teste for a in res.achados):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
