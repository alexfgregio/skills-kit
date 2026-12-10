"""Avalia as skills do projeto, gera o relatório e propõe correções.

Modos:

- ``estatico`` (padrão, sem custo): análise de ``estatico.py`` em todas as skills; sai com 1 se houver erro
  (use na verificação/CI do projeto).
- ``completo`` (custa tokens, usa o ``claude -p``): estático + casos de gatilho + casos de tarefa; com
  ``--propor``, pede uma versão melhor das skills fora do alvo e a valida com os mesmos casos; com
  ``--aplicar``, grava no ``SKILL.md`` só a proposta que não piorou nenhum caso e melhorou algo. Se a
  proposta muda o frontmatter, os casos de gatilho são repetidos numa cópia temporária do projeto.
- ``casos`` (custa tokens): escreve um ``evals.toml`` inicial para as skills que ainda não têm.

Saída em ``<pasta_relatorios>/<data-hora>/``: ``relatorio.md``, ``resultados.json`` e, por skill proposta,
``propostas/<skill>.md`` (texto novo) e ``propostas/<skill>.diff``. Configuração: ``.claude/skills-kit.toml``.

Uso: ``python avaliar.py [estatico|completo|casos] [--raiz .] [opções]``.
"""

from __future__ import annotations

import argparse
import difflib
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import estatico
import llm

ALVO_NOTA = 1.0
# Fora da cópia temporária do projeto: pesado e sem efeito na escolha da skill.
FORA_DA_COPIA = (".git", "worktrees", "node_modules", ".venv", "__pycache__", ".skills-kit")


@dataclass
class Projeto:
    """Raiz do repositório e a configuração lida dele."""

    raiz: Path
    cfg: estatico.Config

    @property
    def pasta_skills(self) -> Path:
        """Onde ficam as skills."""
        return self.raiz / self.cfg.pasta_skills

    def skill_md(self, nome: str) -> Path:
        """Caminho do ``SKILL.md`` de uma skill."""
        return self.pasta_skills / nome / "SKILL.md"

    def rel(self, caminho: Path) -> str:
        """Caminho relativo à raiz, com barras."""
        return caminho.relative_to(self.raiz).as_posix()


@dataclass
class AvaliacaoSkill:
    """Tudo o que se mediu de uma skill numa rodada."""

    nome: str
    metricas: estatico.Metricas
    gatilhos: list[llm.ResultadoGatilho] = field(default_factory=list)
    tarefas: list[llm.ResultadoTarefa] = field(default_factory=list)
    proposta: llm.Proposta | None = None
    proposta_metricas: estatico.Metricas | None = None
    proposta_tarefas: list[llm.ResultadoTarefa] = field(default_factory=list)
    proposta_gatilhos: list[llm.ResultadoGatilho] = field(default_factory=list)
    mudou_gatilho: bool = False  # a proposta alterou o frontmatter (``description`` etc.)
    veredito: str = ""
    aplicada: bool = False
    tem_casos: bool = True

    @property
    def acerto_gatilho(self) -> float | None:
        """Fração dos casos de gatilho acertados (``None`` sem casos conclusivos)."""
        return _acerto(self.gatilhos)

    @property
    def nota_tarefa(self) -> float | None:
        """Média das notas dos casos de tarefa (``None`` sem casos)."""
        return _media([t.nota for t in self.tarefas])

    @property
    def custo_usd(self) -> float:
        """Custo somado de todas as chamadas ao modelo desta skill."""
        execucoes = [g.execucao for g in self.gatilhos] + [t.execucao for t in self.tarefas]
        execucoes += [t.execucao for t in self.proposta_tarefas]
        execucoes += [g.execucao for g in self.proposta_gatilhos]
        if self.proposta:
            execucoes.append(self.proposta.execucao)
        return sum(e.custo_usd for e in execucoes)

    def precisa_de_proposta(self, alvo_placar: int) -> bool:
        """Abaixo do alvo em algum eixo medido."""
        nota = self.nota_tarefa
        gatilho = self.acerto_gatilho
        return (
            self.metricas.placar < alvo_placar
            or (nota is not None and nota < ALVO_NOTA)
            or (gatilho is not None and gatilho < 1.0)
        )


def _media(valores: list[float]) -> float | None:
    return sum(valores) / len(valores) if valores else None


def _acerto(gatilhos: list[llm.ResultadoGatilho]) -> float | None:
    return _media([float(g.acertou) for g in gatilhos if not g.inconclusivo])


def _pct(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:.0%}"


# ---------------------------------------------------------------- medição


def medir_estatico(proj: Projeto, nomes: list[str] | None) -> list[AvaliacaoSkill]:
    """Roda a análise estática nas skills pedidas (todas, sem filtro)."""
    todas = estatico.listar_skills(proj.raiz, proj.cfg)
    escolhidas = [s for s in todas if not nomes or s.nome in nomes]
    return [
        AvaliacaoSkill(
            s.nome,
            estatico.avaliar_skill(proj.raiz, s, todas, cfg=proj.cfg),
            tem_casos=llm.arquivo_casos(proj.pasta_skills, s.nome).exists(),
        )
        for s in escolhidas
    ]


def medir_llm(avaliacoes: list[AvaliacaoSkill], proj: Projeto, *, modelo: str, paralelo: int) -> None:
    """Roda os casos de gatilho e de tarefa (versão atual) de cada skill."""
    funcoes: list[Callable[[], Any]] = []
    destinos: list[tuple[AvaliacaoSkill, str]] = []

    def gatilho(caso: llm.CasoGatilho) -> Callable[[], llm.ResultadoGatilho]:
        return lambda: llm.avaliar_gatilho(caso, root=proj.raiz, modelo=modelo)

    def tarefa(caso: llm.CasoTarefa, texto: str) -> Callable[[], llm.ResultadoTarefa]:
        return lambda: llm.avaliar_tarefa(
            caso, root=proj.raiz, modelo=modelo, texto_skill=texto, versao="atual"
        )

    for av in avaliacoes:
        gatilhos, tarefas = llm.carregar_casos(proj.pasta_skills, av.nome)
        texto = proj.skill_md(av.nome).read_text(encoding="utf-8")
        for g in gatilhos:
            funcoes.append(gatilho(g))
            destinos.append((av, "gatilho"))
        for t in tarefas:
            funcoes.append(tarefa(t, texto))
            destinos.append((av, "tarefa"))
    for (av, tipo), resultado in zip(destinos, llm.em_paralelo(funcoes, paralelo), strict=True):
        (av.gatilhos if tipo == "gatilho" else av.tarefas).append(resultado)


def _falhas_em_texto(av: AvaliacaoSkill) -> list[str]:
    linhas: list[str] = []
    for g in av.gatilhos:
        if not g.acertou and not g.inconclusivo:
            esperado = "acionar" if g.caso.espera else "NÃO acionar"
            linhas.append(
                f"- gatilho: \"{g.caso.pedido}\" deveria {esperado}; escolhida: {g.escolhida or 'nenhuma'}"
            )
    for t in av.tarefas:
        if not t.passou:
            detalhe = t.execucao.erro or f"faltou {t.faltou}; não devia ter {t.sobrou}"
            linhas.append(f"- tarefa `{t.caso.id}` (\"{t.caso.pedido}\"): {detalhe}")
    return linhas


def _erros_em_texto(av: AvaliacaoSkill) -> list[str]:
    """Casos de gatilho sem resultado por erro de execução (versão atual e proposta)."""
    return [
        f"- gatilho ({versao}): \"{g.caso.pedido}\": {' '.join(str(g.execucao.erro).split())}"
        for versao, gatilhos in (("atual", av.gatilhos), ("proposta", av.proposta_gatilhos))
        for g in gatilhos
        if g.inconclusivo
    ]


def _metricas_em_texto(av: AvaliacaoSkill) -> str:
    m = av.metricas
    turnos = _media([float(t.execucao.turnos) for t in av.tarefas]) or 0
    return (
        f"placar estático {m.placar}/100; {m.linhas} linhas, ~{m.tokens_estimados} tokens; "
        f"acerto de gatilho {_pct(av.acerto_gatilho)}; nota das tarefas {_pct(av.nota_tarefa)}; "
        f"turnos médios {turnos:.1f}"
    )


def propor_e_validar(
    av: AvaliacaoSkill, proj: Projeto, *, modelo: str, modelo_proposta: str, paralelo: int
) -> None:
    """Pede uma proposta, mede-a (estático + mesmos casos) e decide o veredito."""
    caminho = proj.skill_md(av.nome)
    texto = caminho.read_text(encoding="utf-8")
    av.proposta = llm.propor(
        av.nome,
        texto,
        achados=[f"[{a.gravidade}/{a.eixo}] {a.mensagem}" for a in av.metricas.achados],
        falhas=_falhas_em_texto(av),
        metricas=_metricas_em_texto(av),
        root=proj.raiz,
        modelo=modelo_proposta,
        caminho=proj.rel(caminho),
    )
    if av.proposta is None:
        av.veredito = "o modelo não devolveu uma proposta no formato pedido"
        return
    if av.proposta.texto.strip() == texto.strip():
        av.veredito = "o modelo considerou a skill boa como está"
        return
    todas = estatico.listar_skills(proj.raiz, proj.cfg)
    av.proposta_metricas = estatico.avaliar_texto(
        proj.raiz, av.nome, av.proposta.texto, todas, proj.cfg
    )
    _, casos = llm.carregar_casos(proj.pasta_skills, av.nome)
    proposta_texto = av.proposta.texto

    def medir(caso: llm.CasoTarefa) -> Callable[[], llm.ResultadoTarefa]:
        return lambda: llm.avaliar_tarefa(
            caso, root=proj.raiz, modelo=modelo, texto_skill=proposta_texto, versao="proposta"
        )

    av.proposta_tarefas = llm.em_paralelo([medir(c) for c in casos], paralelo)
    av.mudou_gatilho = _frontmatter(proposta_texto) != _frontmatter(texto)
    if av.mudou_gatilho and av.gatilhos:
        av.proposta_gatilhos = medir_gatilhos_da_proposta(av, proj, modelo=modelo, paralelo=paralelo)
    av.veredito = decidir(av)


def _frontmatter(texto: str) -> str:
    m = estatico.RE_FRONTMATTER.match(texto.replace("\r\n", "\n"))
    return m.group(1).strip() if m else ""


def _carregada_pelo_claude(proj: Projeto, nome: str) -> bool:
    """O ``claude`` rodando no projeto carrega este ``SKILL.md`` (e não outro, ou nenhum)?"""
    do_projeto = proj.raiz / ".claude/skills" / nome / "SKILL.md"
    if not do_projeto.is_file() or not do_projeto.samefile(proj.skill_md(nome)):
        return False
    pessoal = Path.home() / ".claude/skills" / nome / "SKILL.md"  # tem precedência sobre a do projeto
    return not pessoal.is_file() or pessoal.samefile(do_projeto)


def _copiar_projeto(proj: Projeto, destino: Path) -> None:
    """Copia o que o ``claude`` enxerga: arquivos versionados ou não ignorados, ``.claude`` e instruções."""
    ignorar = shutil.ignore_patterns(*FORA_DA_COPIA)
    git = estatico.executavel("git")
    r = None
    if git:
        r = subprocess.run(
            [git, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=proj.raiz,
            capture_output=True,
        )
    if r and r.returncode == 0:
        soltos = ["CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json"]  # podem estar no .gitignore
        for rel in r.stdout.decode("utf-8", errors="surrogateescape").split("\0") + soltos:
            if rel and (proj.raiz / rel).is_file():
                (destino / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(proj.raiz / rel, destino / rel)
    else:
        shutil.copytree(proj.raiz, destino, ignore=ignorar, dirs_exist_ok=True)
    # Segue links: gravar a proposta na cópia nunca alcança o original.
    shutil.copytree(proj.raiz / ".claude", destino / ".claude", ignore=ignorar, dirs_exist_ok=True)


def medir_gatilhos_da_proposta(
    av: AvaliacaoSkill, proj: Projeto, *, modelo: str, paralelo: int
) -> list[llm.ResultadoGatilho]:
    """Roda os casos de gatilho numa cópia do projeto com a proposta instalada.

    Devolve lista vazia se não der para medir (o veredito fica para revisão manual).
    """
    if av.proposta is None or not _carregada_pelo_claude(proj, av.nome):
        return []
    casos, _ = llm.carregar_casos(proj.pasta_skills, av.nome)
    texto = av.proposta.texto

    def medir(caso: llm.CasoGatilho, raiz: Path) -> Callable[[], llm.ResultadoGatilho]:
        return lambda: llm.avaliar_gatilho(caso, root=raiz, modelo=modelo)

    try:
        with tempfile.TemporaryDirectory(prefix="skills-kit-", ignore_cleanup_errors=True) as pasta:
            copia = Path(pasta)
            _copiar_projeto(proj, copia)
            for rel in (proj.rel(proj.skill_md(av.nome)), f".claude/skills/{av.nome}/SKILL.md"):
                (copia / rel).write_text(texto, encoding="utf-8", newline="\n")
            return llm.em_paralelo([medir(c, copia) for c in casos], paralelo)
    except OSError as e:
        print(f"  ✗ {av.nome}: não deu para medir o gatilho da proposta ({e})", file=sys.stderr)
        return []


def decidir(av: AvaliacaoSkill) -> str:
    """Recomenda a proposta só se nenhum caso piorou e algo melhorou (placar, nota, gatilho ou tamanho)."""
    if av.proposta_metricas is None:
        return "sem proposta"
    antes, depois = av.metricas, av.proposta_metricas
    if any(a.gravidade == "erro" for a in depois.achados):
        return "rejeitada: a proposta tem erro estático"
    if any(t.execucao.erro for t in av.tarefas + av.proposta_tarefas):
        return "inconclusiva: erro de execução nas tarefas; rode de novo"
    piorou = [
        novo.caso.id
        for velho, novo in zip(av.tarefas, av.proposta_tarefas, strict=False)
        if novo.nota < velho.nota
    ]
    if piorou:
        return f"rejeitada: piorou {', '.join(piorou)}"
    gatilho_melhorou = False
    if av.mudou_gatilho and av.gatilhos:
        if not av.proposta_gatilhos:
            return "revisão manual: o frontmatter mudou e os casos de gatilho não foram repetidos"
        if any(g.inconclusivo for g in av.gatilhos + av.proposta_gatilhos):
            return "inconclusiva: erro de execução nos gatilhos; rode de novo"
        pares = list(zip(av.gatilhos, av.proposta_gatilhos, strict=True))
        perdidos = [f"\"{n.caso.pedido}\"" for v, n in pares if v.acertou and not n.acertou]
        if perdidos:
            return f"rejeitada: piorou o gatilho em {', '.join(perdidos)}"
        gatilho_melhorou = any(n.acertou and not v.acertou for v, n in pares)
    nota_antes = av.nota_tarefa or 0.0
    nota_depois = _media([t.nota for t in av.proposta_tarefas]) or 0.0
    melhorou = (
        depois.placar > antes.placar
        or nota_depois > nota_antes
        or gatilho_melhorou
        # Encolher só conta se há casos mostrando que a skill continua funcionando.
        or (bool(av.tarefas or av.gatilhos) and depois.tokens_estimados < antes.tokens_estimados * 0.9)
    )
    if not melhorou:
        return "neutra: não piorou, mas também não melhorou o suficiente"
    return "recomendada"


def aplicar(av: AvaliacaoSkill, proj: Projeto) -> None:
    """Grava a proposta recomendada no ``SKILL.md`` (revise com ``git diff``)."""
    if av.proposta and av.veredito == "recomendada":
        proj.skill_md(av.nome).write_text(av.proposta.texto, encoding="utf-8", newline="\n")
        av.aplicada = True


def gerar_casos(proj: Projeto, nomes: list[str] | None, *, modelo: str, forcar: bool) -> int:
    """Escreve ``evals.toml`` para as skills sem casos (ou todas, com ``forcar``)."""
    todas = estatico.listar_skills(proj.raiz, proj.cfg)
    escritos = 0
    for s in todas:
        if nomes and s.nome not in nomes:
            continue
        destino = llm.arquivo_casos(proj.pasta_skills, s.nome)
        if destino.exists() and not forcar:
            continue
        print(f"→ escrevendo casos para {s.nome}…", file=sys.stderr)
        toml, ex = llm.gerar_casos(
            s.nome,
            s.texto,
            outras=[o.nome for o in todas if o.nome != s.nome],
            root=proj.raiz,
            modelo=modelo,
            caminho=proj.rel(s.caminho),
        )
        if toml is None:
            print(f"  ✗ {s.nome}: resposta fora do formato ({ex.erro or 'TOML inválido'})", file=sys.stderr)
            continue
        destino.write_text(toml, encoding="utf-8", newline="\n")
        escritos += 1
        print(f"  ✓ {proj.rel(destino)} (${ex.custo_usd:.2f})", file=sys.stderr)
    return escritos


# ---------------------------------------------------------------- relatório


def _tabela_resumo(avaliacoes: list[AvaliacaoSkill], com_llm: bool) -> list[str]:
    cab = "| Skill | Placar | Linhas | ~Tokens | Erros | Avisos | Casos |"
    sep = "|---|---:|---:|---:|---:|---:|:---:|"
    if com_llm:
        cab += " Gatilho | Tarefas | Custo |"
        sep += "---:|---:|---:|"
    linhas = [cab, sep]
    for av in sorted(avaliacoes, key=lambda a: a.metricas.placar):
        m = av.metricas
        erros = sum(a.gravidade == "erro" for a in m.achados)
        linha = (
            f"| `{av.nome}` | {m.placar} | {m.linhas} | {m.tokens_estimados} | {erros} | "
            f"{len(m.achados) - erros} | {'sim' if av.tem_casos else '**não**'} |"
        )
        if com_llm:
            linha += f" {_pct(av.acerto_gatilho)} | {_pct(av.nota_tarefa)} | ${av.custo_usd:.2f} |"
        linhas.append(linha)
    return linhas


def _diff(rel: str, antes: str, depois: str) -> str:
    return "".join(
        difflib.unified_diff(
            antes.splitlines(keepends=True),
            depois.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    ).rstrip()


def _secao_skill(av: AvaliacaoSkill, proj: Projeto) -> list[str]:
    out = [f"### `{av.nome}`", ""]
    if av.metricas.achados:
        out += ["**Achados estáticos**", ""]
        out += [f"- **{a.gravidade}** ({a.eixo}): {a.mensagem}" for a in av.metricas.achados]
        out.append("")
    falhas = _falhas_em_texto(av)
    if falhas:
        out += ["**Casos que falharam**", "", *falhas, ""]
    erros = _erros_em_texto(av)
    if erros:
        out += ["**Erros de execução (inconclusivos)**", "", *erros, ""]
    if av.tarefas:
        turnos = _media([float(t.execucao.turnos) for t in av.tarefas]) or 0
        tokens = _media([float(t.execucao.tokens_saida) for t in av.tarefas]) or 0
        duracao = _media([t.execucao.duracao_s for t in av.tarefas]) or 0
        out += [
            f"Eficiência nas tarefas: {turnos:.1f} turnos, {tokens:.0f} tokens de saída e "
            f"{duracao:.0f}s em média.",
            "",
        ]
    if av.proposta:
        titulo = f"**Proposta de correção** — veredito: **{av.veredito}**"
        if av.aplicada:
            titulo += " (aplicada no `SKILL.md`; revise com `git diff`)"
        out += [titulo, ""]
        if av.proposta.justificativa:
            out += [av.proposta.justificativa, ""]
        if av.proposta_metricas:
            antes, depois = av.metricas, av.proposta_metricas
            nota_depois = _media([t.nota for t in av.proposta_tarefas])
            out += [
                "| | Atual | Proposta |",
                "|---|---:|---:|",
                f"| Placar estático | {antes.placar} | {depois.placar} |",
                f"| ~Tokens | {antes.tokens_estimados} | {depois.tokens_estimados} |",
                f"| Nota das tarefas | {_pct(av.nota_tarefa)} | {_pct(nota_depois)} |",
            ]
            if av.proposta_gatilhos:
                depois_gatilho = _pct(_acerto(av.proposta_gatilhos))
                out.append(f"| Acerto de gatilho | {_pct(av.acerto_gatilho)} | {depois_gatilho} |")
            out.append("")
        if not av.aplicada:
            caminho = proj.skill_md(av.nome)
            diff = _diff(proj.rel(caminho), caminho.read_text(encoding="utf-8"), av.proposta.texto)
            if diff:
                out += ["<details><summary>Diff proposto</summary>", "", "```diff", diff, "```",
                        "", "</details>", ""]
    elif av.veredito:
        out += [f"Proposta: {av.veredito}.", ""]
    if not av.tem_casos:
        out += ["Sem `evals.toml`: rode o modo `casos` para medir gatilho e tarefa.", ""]
    if not av.metricas.achados and not falhas and not erros and not av.proposta and av.tem_casos:
        out += ["Sem achados nem falhas.", ""]
    return out


def montar_relatorio(
    avaliacoes: list[AvaliacaoSkill], proj: Projeto, *, modo: str, modelo: str | None
) -> str:
    """Relatório em Markdown: resumo, prioridades e detalhe por skill."""
    com_llm = modo == "completo"
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    placar = _media([float(a.metricas.placar) for a in avaliacoes]) or 0
    out = [
        "# Avaliação das skills",
        "",
        f"Rodada de {agora}, modo **{modo}**" + (f", modelo `{modelo}`" if modelo else "") + ".",
        f"Placar estático médio: **{placar:.0f}/100** em {len(avaliacoes)} skills.",
    ]
    if com_llm:
        gat = _media([a.acerto_gatilho for a in avaliacoes if a.acerto_gatilho is not None])
        tar = _media([a.nota_tarefa for a in avaliacoes if a.nota_tarefa is not None])
        custo = sum(a.custo_usd for a in avaliacoes)
        out.append(
            f"Acerto de gatilho: **{_pct(gat)}**; nota das tarefas: **{_pct(tar)}**; "
            f"custo da rodada: **${custo:.2f}**."
        )
    out += ["", "## Resumo", "", *_tabela_resumo(avaliacoes, com_llm), ""]
    prioridades = [a for a in avaliacoes if a.precisa_de_proposta(proj.cfg.alvo_placar)]
    out += ["## Prioridades", ""]
    if prioridades:
        for av in sorted(prioridades, key=lambda a: a.metricas.placar):
            motivo = av.metricas.achados[0].mensagem if av.metricas.achados else "casos falharam"
            extra = f" — proposta {av.veredito}" if av.veredito else ""
            out.append(f"1. `{av.nome}` ({av.metricas.placar}/100): {motivo}{extra}")
    else:
        out.append("Todas as skills estão no alvo.")
    out += ["", "## Detalhe por skill", ""]
    for av in sorted(avaliacoes, key=lambda a: a.metricas.placar):
        out += _secao_skill(av, proj)
    out += [
        "## Como ler",
        "",
        f"- **Placar** (0–100): 100 − {estatico.PESO_ERRO}×erro − {estatico.PESO_AVISO}×aviso da "
        f"análise estática; alvo ≥ {proj.cfg.alvo_placar}.",
        "- **Gatilho**: o Claude Code escolheu (ou não) a skill certa para o pedido.",
        "- **Tarefas**: fração das asserções (`deve_conter`/`nao_deve_conter`) atendidas.",
        "- Proposta **recomendada** = nenhum caso piorou e o placar, a nota, o gatilho ou o tamanho melhorou.",
        "",
    ]
    return "\n".join(out)


def _serializar(av: AvaliacaoSkill) -> dict[str, Any]:
    def ex(e: llm.Execucao) -> dict[str, Any]:
        d = asdict(e)
        d["texto"] = d["texto"][:4000]
        return d

    return {
        "skill": av.nome,
        "placar": av.metricas.placar,
        "linhas": av.metricas.linhas,
        "tokens_estimados": av.metricas.tokens_estimados,
        "achados": [asdict(a) for a in av.metricas.achados],
        "tem_casos": av.tem_casos,
        "acerto_gatilho": av.acerto_gatilho,
        "nota_tarefa": av.nota_tarefa,
        "custo_usd": round(av.custo_usd, 4),
        "gatilhos": [
            {"pedido": g.caso.pedido, "versao": versao, "espera": g.caso.espera, "escolhida": g.escolhida,
             "acertou": g.acertou, "inconclusivo": g.inconclusivo, "execucao": ex(g.execucao)}
            for versao, gatilhos in (("atual", av.gatilhos), ("proposta", av.proposta_gatilhos))
            for g in gatilhos
        ],
        "tarefas": [
            {"id": t.caso.id, "versao": t.versao, "nota": t.nota, "faltou": t.faltou,
             "sobrou": t.sobrou, "execucao": ex(t.execucao)}
            for t in av.tarefas + av.proposta_tarefas
        ],
        "proposta": {
            "veredito": av.veredito,
            "aplicada": av.aplicada,
            "placar": av.proposta_metricas.placar if av.proposta_metricas else None,
        }
        if av.proposta
        else None,
    }


def gravar(avaliacoes: list[AvaliacaoSkill], relatorio: str, proj: Projeto, destino: Path) -> Path:
    """Grava ``relatorio.md``, ``resultados.json`` e as propostas; devolve a pasta."""
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "relatorio.md").write_text(relatorio, encoding="utf-8")
    (destino / "resultados.json").write_text(
        json.dumps([_serializar(a) for a in avaliacoes], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for av in avaliacoes:
        if av.proposta and av.proposta_metricas:
            pasta = destino / "propostas"
            pasta.mkdir(exist_ok=True)
            (pasta / f"{av.nome}.md").write_text(av.proposta.texto, encoding="utf-8")
            if not av.aplicada:
                caminho = proj.skill_md(av.nome)
                atual = caminho.read_text(encoding="utf-8")
                (pasta / f"{av.nome}.diff").write_text(
                    _diff(proj.rel(caminho), atual, av.proposta.texto) + "\n", encoding="utf-8"
                )
    return destino


# ---------------------------------------------------------------- CLI


def raiz_do_repositorio(inicio: Path) -> Path:
    """Topo do repositório git que contém ``inicio`` (ou o próprio ``inicio``)."""
    git = estatico.executavel("git")
    if git is None:
        return inicio
    r = subprocess.run([git, "rev-parse", "--show-toplevel"], cwd=inicio, capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else inicio


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("modo", nargs="?", choices=["estatico", "completo", "casos"], default="estatico")
    p.add_argument("--raiz", type=Path, help="raiz do projeto (padrão: topo do git do diretório atual)")
    p.add_argument("--skills", nargs="*", help="só estas skills (padrão: todas)")
    p.add_argument("--modelo", help="modelo dos casos (padrão: config ou sonnet)")
    p.add_argument("--modelo-proposta", help="modelo que escreve as propostas (padrão: config ou opus)")
    p.add_argument("--paralelo", type=int, help="chamadas simultâneas ao claude")
    p.add_argument("--propor", action="store_true", help="propõe correções às skills fora do alvo")
    p.add_argument("--aplicar", action="store_true", help="grava as propostas recomendadas")
    p.add_argument("--forcar", action="store_true", help="no modo casos, reescreve evals.toml existentes")
    p.add_argument("--saida", type=Path, help="pasta do relatório (padrão: <pasta_relatorios>/<data-hora>)")
    p.add_argument("--quieto", action="store_true", help="não imprime o relatório no terminal")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada; devolve 1 se houver erro estático."""
    args = _args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    raiz = (args.raiz or raiz_do_repositorio(Path.cwd())).resolve()
    proj = Projeto(raiz, estatico.Config.ler(raiz))
    modelo = args.modelo or proj.cfg.modelo
    paralelo = args.paralelo or proj.cfg.paralelo

    if args.modo == "casos":
        n = gerar_casos(proj, args.skills, modelo=args.modelo_proposta or proj.cfg.modelo, forcar=args.forcar)
        print(f"{n} arquivo(s) evals.toml escrito(s). Revise as asserções antes de confiar nelas.")
        return 0

    avaliacoes = medir_estatico(proj, args.skills)
    if not avaliacoes:
        print(f"Nenhuma skill em {proj.rel(proj.pasta_skills)}.", file=sys.stderr)
        return 1
    if args.modo == "completo":
        medir_llm(avaliacoes, proj, modelo=modelo, paralelo=paralelo)
        if args.propor or args.aplicar:
            for av in avaliacoes:
                if av.precisa_de_proposta(proj.cfg.alvo_placar):
                    print(f"→ propondo correção para {av.nome}…", file=sys.stderr)
                    propor_e_validar(
                        av,
                        proj,
                        modelo=modelo,
                        modelo_proposta=args.modelo_proposta or proj.cfg.modelo_proposta,
                        paralelo=paralelo,
                    )
                    if args.aplicar:
                        aplicar(av, proj)
    relatorio = montar_relatorio(
        avaliacoes, proj, modo=args.modo, modelo=modelo if args.modo == "completo" else None
    )
    destino = args.saida or raiz / proj.cfg.pasta_relatorios / datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta = gravar(avaliacoes, relatorio, proj, destino)
    if not args.quieto:
        print(relatorio)
    print(f"Relatório: {pasta / 'relatorio.md'}", file=sys.stderr)
    erros = [a for av in avaliacoes for a in av.metricas.achados if a.gravidade == "erro"]
    for a in erros:
        print(f"ERRO {a.skill}: {a.mensagem}", file=sys.stderr)
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
