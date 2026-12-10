"""Avaliação das skills com o modelo, pelo ``claude -p`` (custa tokens; não roda no CI).

Dois tipos de caso, no ``evals.toml`` ao lado do ``SKILL.md`` de cada skill:

- ``[[gatilho]]``: um pedido do usuário e se a skill **deve** ou não ser acionada. Roda o Claude Code de
  verdade (todas as skills e plugins visíveis) e olha a primeira ferramenta ``Skill`` que ele chama; para
  assim que decide, para gastar pouco.
- ``[[tarefa]]``: um pedido e expressões regulares que a resposta **deve** e **não deve** conter. O texto da
  skill (o atual ou uma proposta) vai no prompt de sistema e a ferramenta ``Skill`` fica desligada: assim a
  versão atual e a proposta são medidas do mesmo jeito. Só ferramentas de leitura; nada é editado.

``propor`` pede ao modelo uma versão melhor da skill a partir dos achados e das falhas (o avaliador mede a
proposta com os mesmos casos antes de recomendá-la) e ``gerar_casos`` escreve um ``evals.toml`` inicial.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import estatico

ARQUIVO_CASOS = "evals.toml"
FERRAMENTAS_LEITURA = "Read,Grep,Glob"
MAX_FERRAMENTAS_ANTES_DA_SKILL = 3
CAUDA_STDERR = 2000
NAO_ENCONTRADO = "comando `claude` não encontrado no PATH"

INSTRUCAO_TAREFA = (
    "\n\nNão edite arquivos nem rode comandos. Leia o que precisar e responda com o plano concreto e "
    "curto (arquivos, passos, comandos e testes) seguindo o procedimento da skill `{nome}`, que está no "
    "seu prompt de sistema."
)


@dataclass
class CasoGatilho:
    """Um pedido e se a skill deve ser acionada por ele."""

    skill: str
    pedido: str
    espera: bool


@dataclass
class CasoTarefa:
    """Um pedido e o que a resposta deve (e não deve) conter."""

    skill: str
    id: str
    pedido: str
    deve_conter: list[str]
    nao_deve_conter: list[str] = field(default_factory=list)


@dataclass
class Execucao:
    """O que uma chamada ao ``claude -p`` devolveu."""

    texto: str = ""
    custo_usd: float = 0.0
    duracao_s: float = 0.0
    turnos: int = 0
    tokens_saida: int = 0
    skills_acionadas: list[str] = field(default_factory=list)
    ferramentas: list[str] = field(default_factory=list)
    erro: str | None = None


@dataclass
class ResultadoGatilho:
    """Resultado de um caso de gatilho."""

    caso: CasoGatilho
    acionou: bool
    acertou: bool
    escolhida: str | None
    execucao: Execucao

    @property
    def inconclusivo(self) -> bool:
        """A execução falhou antes de decidir: não é acerto nem falha da skill."""
        return self.execucao.erro is not None


@dataclass
class ResultadoTarefa:
    """Resultado de um caso de tarefa."""

    caso: CasoTarefa
    versao: str  # "atual" | "proposta" | "sem-skill"
    faltou: list[str]
    sobrou: list[str]
    execucao: Execucao

    @property
    def passou(self) -> bool:
        """Passou se nada faltou, nada proibido apareceu e não houve erro."""
        return not self.faltou and not self.sobrou and self.execucao.erro is None

    @property
    def nota(self) -> float:
        """Fração das asserções atendidas (0 a 1)."""
        total = len(self.caso.deve_conter) + len(self.caso.nao_deve_conter)
        if self.execucao.erro or total == 0:
            return 0.0
        return 1 - (len(self.faltou) + len(self.sobrou)) / total


def arquivo_casos(pasta_skills: Path, skill: str) -> Path:
    """Onde ficam os casos de uma skill."""
    return pasta_skills / skill / ARQUIVO_CASOS


def carregar_casos(pasta_skills: Path, skill: str) -> tuple[list[CasoGatilho], list[CasoTarefa]]:
    """Lê os casos de uma skill (listas vazias se ela não tem arquivo de casos)."""
    arquivo = arquivo_casos(pasta_skills, skill)
    if not arquivo.exists():
        return [], []
    dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    gatilhos = [CasoGatilho(skill, g["pedido"], bool(g["espera"])) for g in dados.get("gatilho", [])]
    tarefas = [
        CasoTarefa(
            skill,
            t["id"],
            t["pedido"],
            list(t["deve_conter"]),
            list(t.get("nao_deve_conter", [])),
        )
        for t in dados.get("tarefa", [])
    ]
    return gatilhos, tarefas


def _comando(
    executavel: str, *, modelo: str, ferramentas: str, orcamento: float, arquivo_sistema: Path | None
) -> list[str]:
    """Linha de comando sem textos livres: o pedido vai por stdin e o prompt de sistema por arquivo.

    No Windows o ``claude`` do npm é um ``claude.cmd``: o ``cmd.exe`` corta a linha em 8191 caracteres,
    perde o que vem depois de uma quebra de linha e interpreta ``%``, ``&`` e afins.
    """
    cmd = [
        executavel,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--no-session-persistence",
        "--model",
        modelo,
        "--tools",
        ferramentas,
        "--max-budget-usd",
        f"{orcamento:.2f}",
    ]
    if arquivo_sistema:
        cmd += ["--append-system-prompt-file", str(arquivo_sistema)]
    return cmd


def _matar(proc: subprocess.Popen[str]) -> None:
    """Encerra o processo; no Windows, a árvore toda (um ``.cmd`` deixa o node vivo segurando o pipe)."""
    if sys.platform == "win32":
        # Caminho completo: por nome, um ``taskkill.exe`` no diretório atual seria executado.
        taskkill = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe")
        subprocess.run([taskkill, "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    proc.kill()


def _cauda(arquivo: Path) -> str:
    """Final do ``stderr`` guardado em disco."""
    with arquivo.open("rb") as f:
        f.seek(max(0, f.seek(0, os.SEEK_END) - CAUDA_STDERR))
        return f.read().decode("utf-8", errors="replace").strip()


def rodar_claude(
    pedido: str,
    *,
    root: Path,
    modelo: str,
    ferramentas: str = FERRAMENTAS_LEITURA,
    orcamento: float = 0.6,
    sistema: str | None = None,
    parar: Callable[[Execucao], bool] | None = None,
    timeout_s: int = 600,
) -> Execucao:
    """Roda ``claude -p`` lendo o ``stream-json``; ``parar`` encerra cedo quando devolve ``True``.

    ``Execucao.erro`` fica preenchido se a execução falhou; encerrar cedo por ``parar`` não é falha.
    """
    ex = Execucao()
    inicio = time.monotonic()
    claude = estatico.executavel("claude")
    if claude is None:
        ex.erro = NAO_ENCONTRADO
        return ex
    # Entrada e stderr em arquivos: não há pipe para encher e travar o processo.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        entrada = Path(pasta) / "pedido.txt"
        saida_erro = Path(pasta) / "stderr.log"
        entrada.write_text(pedido, encoding="utf-8", newline="")
        arquivo_sistema = None
        if sistema:
            arquivo_sistema = Path(pasta) / "sistema.md"
            arquivo_sistema.write_text(sistema, encoding="utf-8", newline="")
        cmd = _comando(
            claude,
            modelo=modelo,
            ferramentas=ferramentas,
            orcamento=orcamento,
            arquivo_sistema=arquivo_sistema,
        )
        with entrada.open("rb") as stdin, saida_erro.open("wb") as stderr:
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=root,
                    env=estatico.ambiente(),
                    stdin=stdin,
                    stdout=subprocess.PIPE,
                    stderr=stderr,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except FileNotFoundError:
                ex.erro = NAO_ENCONTRADO
                return ex
            _ler_eventos(proc, ex, parar=parar, timeout_s=timeout_s)
        if ex.erro and (cauda := _cauda(saida_erro)):
            ex.erro += f"; stderr: {cauda}"
    ex.duracao_s = round(time.monotonic() - inicio, 1)
    return ex


def _ler_eventos(
    proc: subprocess.Popen[str],
    ex: Execucao,
    *,
    parar: Callable[[Execucao], bool] | None,
    timeout_s: int,
) -> None:
    """Preenche ``ex`` com os eventos do processo até ele terminar, ``parar`` ou o tempo esgotar."""
    assert proc.stdout is not None
    textos: list[str] = []
    encerrado_cedo = terminou = False
    esgotado = threading.Event()

    def esgotar() -> None:
        esgotado.set()
        _matar(proc)

    # Um timer, e não uma checagem por linha: o processo pode travar sem escrever nada.
    relogio = threading.Timer(timeout_s, esgotar)
    relogio.start()
    try:
        for linha in proc.stdout:
            try:
                evento: dict[str, Any] = json.loads(linha)
            except json.JSONDecodeError:
                continue
            tipo = evento.get("type")
            if tipo == "assistant":
                mensagem = evento.get("message", {})
                for bloco in mensagem.get("content", []):
                    if bloco.get("type") == "text":
                        textos.append(bloco.get("text", ""))
                    elif bloco.get("type") == "tool_use":
                        nome = bloco.get("name", "")
                        ex.ferramentas.append(nome)
                        if nome == "Skill":
                            ex.skills_acionadas.append(str(bloco.get("input", {}).get("skill", "")))
                ex.tokens_saida += int(mensagem.get("usage", {}).get("output_tokens", 0) or 0)
                if parar and parar(ex):
                    encerrado_cedo = True
                    _matar(proc)
                    break
            elif tipo == "result":
                terminou = True
                ex.custo_usd = float(evento.get("total_cost_usd") or 0.0)
                ex.turnos = int(evento.get("num_turns") or 0)
                if evento.get("result"):
                    textos = [str(evento["result"])]
                subtipo = str(evento.get("subtype") or "success")
                # Falha de autenticação vem como ``is_error`` com subtipo ``success``.
                if evento.get("is_error") or subtipo != "success":
                    detalhe = str(evento.get("result") or "erro")[:500]
                    ex.erro = detalhe if subtipo == "success" else subtipo
        proc.wait()
    finally:
        relogio.cancel()
        if proc.poll() is None:
            _matar(proc)
        proc.stdout.close()
    ex.texto = "\n".join(textos).strip()
    if encerrado_cedo or terminou:
        if terminou and proc.returncode != 0 and not ex.erro and not ex.texto:
            ex.erro = f"claude saiu com {proc.returncode}"
    elif esgotado.is_set():
        ex.erro = f"tempo esgotado ({timeout_s}s)"
    elif proc.returncode != 0:
        ex.erro = f"claude saiu com {proc.returncode}"
    else:
        ex.erro = "claude terminou sem resultado"


def _nome_curto(skill: str) -> str:
    return skill.split(":")[-1]


def avaliar_gatilho(caso: CasoGatilho, *, root: Path, modelo: str) -> ResultadoGatilho:
    """Roda o pedido no Claude Code e vê se a skill foi a escolhida."""

    def decidiu(ex: Execucao) -> bool:
        return bool(ex.skills_acionadas) or len(ex.ferramentas) >= MAX_FERRAMENTAS_ANTES_DA_SKILL

    ex = rodar_claude(
        caso.pedido,
        root=root,
        modelo=modelo,
        ferramentas=FERRAMENTAS_LEITURA + ",Skill",
        orcamento=0.4,
        parar=decidiu,
        timeout_s=240,
    )
    if decidiu(ex):
        ex.erro = None  # orçamento ou tempo estourado depois da decisão não a invalida
    escolhida = _nome_curto(ex.skills_acionadas[0]) if ex.skills_acionadas else None
    acionou = escolhida == caso.skill
    acertou = ex.erro is None and acionou == caso.espera
    return ResultadoGatilho(caso, acionou, acertou, escolhida, ex)


def corrigir(caso: CasoTarefa, texto: str) -> tuple[list[str], list[str]]:
    """Devolve (padrões que faltaram, padrões proibidos que apareceram)."""
    faltou = [p for p in caso.deve_conter if not re.search(p, texto, re.I | re.S)]
    sobrou = [p for p in caso.nao_deve_conter if re.search(p, texto, re.I | re.S)]
    return faltou, sobrou


def avaliar_tarefa(
    caso: CasoTarefa,
    *,
    root: Path,
    modelo: str,
    texto_skill: str | None,
    versao: str,
) -> ResultadoTarefa:
    """Roda o pedido com o texto da skill no prompt de sistema (ou sem skill) e corrige."""
    if texto_skill is None:
        pedido = caso.pedido + INSTRUCAO_TAREFA.split(" seguindo")[0] + "."
        sistema = None
    else:
        pedido = caso.pedido + INSTRUCAO_TAREFA.format(nome=caso.skill)
        sistema = f"# Skill `{caso.skill}` (siga este procedimento)\n\n{texto_skill}"
    ex = rodar_claude(pedido, root=root, modelo=modelo, sistema=sistema)
    faltou, sobrou = corrigir(caso, ex.texto)
    return ResultadoTarefa(caso, versao, faltou, sobrou, ex)


def em_paralelo(funcoes: list[Callable[[], Any]], paralelo: int) -> list[Any]:
    """Roda as funções em paralelo e devolve os resultados na mesma ordem."""
    with ThreadPoolExecutor(max_workers=max(1, paralelo)) as pool:
        futuros = [pool.submit(f) for f in funcoes]
        return [f.result() for f in futuros]


PROMPT_PROPOSTA = """\
Você revisa uma skill do Claude Code deste repositório. Objetivo: deixá-la mais **assertiva** (o agente
acerta a rotina na primeira vez), mais **simples** (menos texto, sem repetir o que já está no `CLAUDE.md` e
nas regras do projeto, que o agente já recebe) e mais **eficiente** (menos turnos e tokens). Escreva no
mesmo idioma da skill atual.

Regras:
- Mantenha o frontmatter (`name` igual, `description` com o que faz e "Use quando ...", até 1024 caracteres).
- Não invente caminhos, símbolos nem comandos: confira no repositório (Read/Grep/Glob) antes de citar.
- Corrija cada achado e cada falha abaixo; se uma falha vem do caso e não da skill, diga isso na justificativa.
- Prefira passos numerados, imperativos, com o arquivo exato; corte prosa e exemplos redundantes.
- Se a skill já está boa, devolva-a igual e diga isso.

Responda exatamente neste formato:
<justificativa>
- tópicos curtos: o que mudou e por quê (ligado aos achados/falhas)
</justificativa>
<skill_md>
(o SKILL.md completo, com frontmatter)
</skill_md>

## SKILL.md atual (`{caminho}`)

{texto}

## Achados da análise estática

{achados}

## Casos que falharam

{falhas}

## Métricas atuais

{metricas}
"""

RE_JUSTIFICATIVA = re.compile(r"<justificativa>\s*(.*?)\s*</justificativa>", re.S)
RE_SKILL_MD = re.compile(r"<skill_md>\s*(.*?)\s*</skill_md>", re.S)


@dataclass
class Proposta:
    """Uma nova versão proposta para uma skill."""

    skill: str
    texto: str
    justificativa: str
    execucao: Execucao


def propor(
    skill: str,
    texto: str,
    *,
    achados: list[str],
    falhas: list[str],
    metricas: str,
    root: Path,
    modelo: str,
    caminho: str = "SKILL.md",
) -> Proposta | None:
    """Pede ao modelo uma versão melhor da skill; ``None`` se a resposta veio fora do formato."""
    prompt = PROMPT_PROPOSTA.format(
        caminho=caminho,
        texto=texto,
        achados="\n".join(f"- {a}" for a in achados) or "- nenhum",
        falhas="\n".join(falhas) or "- nenhuma",
        metricas=metricas,
    )
    ex = rodar_claude(prompt, root=root, modelo=modelo, orcamento=1.5, timeout_s=900)
    corpo = RE_SKILL_MD.search(ex.texto)
    if not corpo:
        return None
    md = corpo.group(1).strip()
    md = re.sub(r"\A```(?:markdown|md)?\n(.*)\n```\Z", r"\1", md, flags=re.S)
    just = RE_JUSTIFICATIVA.search(ex.texto)
    return Proposta(skill, md + "\n", just.group(1).strip() if just else "", ex)


PROMPT_CASOS = """\
Escreva casos de avaliação para a skill do Claude Code abaixo, deste repositório. Leia o código que ela
cita (Read/Grep/Glob) para que as asserções usem nomes reais de arquivos, comandos e funções.

Formato TOML, exatamente assim, no idioma da skill:

[[gatilho]]   # 2 pedidos realistas que DEVEM acionar a skill (sem citar o nome dela)
pedido = "..."
espera = true

[[gatilho]]   # 1 pedido parecido que é de OUTRA skill ou de nenhuma
pedido = "..."
espera = false

[[tarefa]]    # 1 ou 2 tarefas típicas da skill
id = "kebab-case"
pedido = "..."
deve_conter = ['regex', '...']   # 4 a 8 marcas do procedimento certo (arquivos, comandos, nomes)
nao_deve_conter = ['regex']      # o erro típico que a skill existe para evitar

Use aspas simples nas regex. Responda só com o TOML dentro de <evals_toml>...</evals_toml>.

Outras skills do projeto (para os gatilhos negativos): {outras}

## {caminho}

{texto}
"""

RE_EVALS = re.compile(r"<evals_toml>\s*(.*?)\s*</evals_toml>", re.S)


def gerar_casos(
    skill: str, texto: str, *, outras: list[str], root: Path, modelo: str, caminho: str
) -> tuple[str | None, Execucao]:
    """Pede ao modelo um ``evals.toml`` inicial; ``None`` se veio fora do formato ou inválido."""
    prompt = PROMPT_CASOS.format(outras=", ".join(outras) or "nenhuma", caminho=caminho, texto=texto)
    ex = rodar_claude(prompt, root=root, modelo=modelo, orcamento=1.0, timeout_s=600)
    m = RE_EVALS.search(ex.texto)
    if not m:
        return None, ex
    toml = re.sub(r"\A```(?:toml)?\n(.*)\n```\Z", r"\1", m.group(1).strip(), flags=re.S) + "\n"
    try:
        dados = tomllib.loads(toml)
        for t in dados.get("tarefa", []):
            for padrao in t["deve_conter"] + t.get("nao_deve_conter", []):
                re.compile(padrao)
    except (tomllib.TOMLDecodeError, KeyError, re.error):
        return None, ex
    return toml, ex
