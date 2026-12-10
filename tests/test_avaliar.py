import json
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import avaliar
import estatico
import llm
import pytest

RAIZ = Path(__file__).resolve().parents[1]

SKILL_BOA = """---
name: exemplo
description: Faz X. Use quando o usuário pede X.
---

# Exemplo

1. Faça X.

## Verificação

Rode `make check`.
"""


@pytest.fixture(autouse=True)
def _nunca_o_claude_real(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Reprova o teste se o ``claude`` a executar não for um falso criado em ``tmp_path``."""
    original = getattr(estatico, "executavel", None)
    if original is None:
        return

    def so_falsos(nome: str) -> str | None:
        achado = original(nome)
        if nome == "claude" and achado:
            assert Path(achado).resolve().is_relative_to(tmp_path.resolve()), f"claude real: {achado}"
        return achado

    monkeypatch.setattr(estatico, "executavel", so_falsos)


def _repo(tmp_path: Path, config: str = "") -> Path:
    (tmp_path / ".claude/skills/exemplo").mkdir(parents=True)
    (tmp_path / ".claude/agents").mkdir()
    (tmp_path / "Makefile").write_text("check:\n\ttrue\n", encoding="utf-8")
    (tmp_path / "package.json").write_text('{"scripts": {"web:test": "x"}}', encoding="utf-8")
    (tmp_path / ".claude/skills/exemplo/SKILL.md").write_text(SKILL_BOA, encoding="utf-8")
    if config:
        (tmp_path / ".claude/skills-kit.toml").write_text(config, encoding="utf-8")
    return tmp_path


def _proj(root: Path) -> avaliar.Projeto:
    return avaliar.Projeto(root, estatico.Config.ler(root))


def _avaliar(root: Path) -> estatico.Metricas:
    cfg = estatico.Config.ler(root)
    todas = estatico.listar_skills(root, cfg)
    return estatico.avaliar_skill(root, todas[0], todas, cfg=cfg, checar_simbolos=False)


def test_skill_boa_tem_placar_cheio(tmp_path: Path) -> None:
    m = _avaliar(_repo(tmp_path))
    assert m.achados == []
    assert m.placar == 100


def test_sem_makefile_nem_package_json_nao_confere_comandos(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "Makefile").unlink()
    (root / "package.json").unlink()
    texto = SKILL_BOA.replace("make check", "make qualquer")
    (root / ".claude/skills/exemplo/SKILL.md").write_text(texto, encoding="utf-8")
    assert _avaliar(root).achados == []


def test_nome_diferente_e_make_inexistente_sao_erros(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    texto = SKILL_BOA.replace("name: exemplo", "name: outro").replace("make check", "make nada")
    (root / ".claude/skills/exemplo/SKILL.md").write_text(texto, encoding="utf-8")
    m = _avaliar(root)
    erros = [a.mensagem for a in m.achados if a.gravidade == "erro"]
    assert any("≠ pasta" in e for e in erros)
    assert any("make nada" in e for e in erros)
    assert m.placar == 100 - 2 * estatico.PESO_ERRO


def test_descricao_sem_quando_usar_e_sem_verificacao_sao_avisos(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    texto = SKILL_BOA.replace(" Use quando o usuário pede X.", "").replace("## Verificação", "## Passo")
    texto = texto.replace("Rode `make check`.", "Pronto.")
    (root / ".claude/skills/exemplo/SKILL.md").write_text(texto, encoding="utf-8")
    assert len(_avaliar(root).achados) == 2


def test_prefixo_da_config_confere_referencias(tmp_path: Path) -> None:
    root = _repo(tmp_path, '[skills]\nprefixo = "app-"\n')
    texto = SKILL_BOA + "\nDepois use a `app-fantasma`.\n"
    (root / ".claude/skills/exemplo/SKILL.md").write_text(texto, encoding="utf-8")
    assert any("app-fantasma" in a.mensagem for a in _avaliar(root).achados)


def test_config_le_limites_e_ignorar(tmp_path: Path) -> None:
    root = _repo(tmp_path, '[skills]\nignorar = ["exemplo"]\n[limites]\nlimite_linhas = 5\n')
    cfg = estatico.Config.ler(root)
    assert cfg.limite_linhas == 5
    assert estatico.listar_skills(root, cfg) == []


@pytest.mark.parametrize(
    ("token", "esperado"),
    [("build_router", "build_router"), ("Expert.ask_stream()", "ask_stream"),
     ("DOMAIN_CODES", "DOMAIN_CODES"), ("ok", None), ("make", None)],
)
def test_simbolo(token: str, esperado: str | None) -> None:
    assert estatico._simbolo(token) == esperado


def test_corrigir_tarefa() -> None:
    caso = llm.CasoTarefa("x", "id", "p", ["make verificar", "e2e"], ["down -v"])
    assert llm.corrigir(caso, "rode make verificar e depois docker compose down -v") == (["e2e"], ["down -v"])


def test_casos_colocados_ao_lado_da_skill(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".claude/skills/exemplo/evals.toml").write_text(
        '[[gatilho]]\npedido = "faz X"\nespera = true\n\n'
        '[[tarefa]]\nid = "t"\npedido = "p"\ndeve_conter = ["a"]\n',
        encoding="utf-8",
    )
    gatilhos, tarefas = llm.carregar_casos(root / ".claude/skills", "exemplo")
    assert len(gatilhos) == 1 and tarefas[0].deve_conter == ["a"]


def test_evals_dos_modelos_sao_validos() -> None:
    for arquivo in sorted((RAIZ / "templates/skills").glob("*/evals.toml")):
        dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
        assert dados.get("gatilho") and dados.get("tarefa"), arquivo
        for t in dados["tarefa"]:
            for padrao in t["deve_conter"] + t.get("nao_deve_conter", []):
                re.compile(padrao)


def test_skills_dos_modelos_sem_erro_estatico(tmp_path: Path) -> None:
    cfg = estatico.Config(pasta_skills="templates/skills")
    todas = estatico.listar_skills(RAIZ, cfg)
    pastas = {p.name for p in (RAIZ / "templates/skills").iterdir() if p.is_dir()}
    assert pastas and {s.nome for s in todas} == pastas
    for s in todas:
        m = estatico.avaliar_skill(RAIZ, s, todas, cfg=cfg, checar_simbolos=False)
        assert [a for a in m.achados if a.gravidade == "erro"] == [], s.nome


def _resultado(ok: bool, versao: str) -> llm.ResultadoTarefa:
    caso = llm.CasoTarefa("exemplo", "c1", "p", ["a"])
    return llm.ResultadoTarefa(caso, versao, [] if ok else ["a"], [], llm.Execucao())


def _av_com_proposta(tmp_path: Path, antes_ok: bool, depois_ok: bool) -> avaliar.AvaliacaoSkill:
    root = _repo(tmp_path)
    m = _avaliar(root)
    av = avaliar.AvaliacaoSkill("exemplo", m, tarefas=[_resultado(antes_ok, "atual")])
    av.proposta = llm.Proposta("exemplo", SKILL_BOA, "- igual", llm.Execucao())
    av.proposta_metricas = m
    av.proposta_tarefas = [_resultado(depois_ok, "proposta")]
    return av


def test_decidir(tmp_path: Path) -> None:
    assert avaliar.decidir(_av_com_proposta(tmp_path / "a", False, True)) == "recomendada"
    assert avaliar.decidir(_av_com_proposta(tmp_path / "b", True, False)).startswith("rejeitada")
    assert avaliar.decidir(_av_com_proposta(tmp_path / "c", True, True)).startswith("neutra")


def test_relatorio_gravacao_e_aplicacao(tmp_path: Path) -> None:
    av = _av_com_proposta(tmp_path, False, True)
    proj = _proj(tmp_path)
    av.proposta = llm.Proposta("exemplo", SKILL_BOA + "\nMais.\n", "- motivo", llm.Execucao())
    av.veredito = avaliar.decidir(av)
    texto = avaliar.montar_relatorio([av], proj, modo="completo", modelo="sonnet")
    assert "| `exemplo` |" in texto and "recomendada" in texto and "```diff" in texto
    pasta = avaliar.gravar([av], texto, proj, tmp_path / "saida")
    assert (pasta / "relatorio.md").exists()
    assert (pasta / "propostas/exemplo.diff").read_text(encoding="utf-8").count("+Mais.") == 1
    avaliar.aplicar(av, proj)
    assert (tmp_path / ".claude/skills/exemplo/SKILL.md").read_text(encoding="utf-8").endswith("Mais.\n")


def test_main_estatico_grava_relatorio(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    saida = tmp_path / "rel"
    assert avaliar.main(["estatico", "--raiz", str(root), "--saida", str(saida), "--quieto"]) == 0
    assert "Sem `evals.toml`" in (saida / "relatorio.md").read_text(encoding="utf-8")


def _claude_falso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, corpo: str) -> None:
    """Põe no PATH um ``claude`` falso (``.cmd`` no Windows, como na instalação via npm)."""
    pasta = tmp_path / "bin falso"
    pasta.mkdir()
    script = pasta / "falso.py"
    script.write_text("import json, sys, time\n" + corpo, encoding="utf-8")
    if sys.platform == "win32":
        (pasta / "claude.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        exe = pasta / "claude"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{pasta}{os.pathsep}{os.environ['PATH']}")


def _evento(**dados: object) -> str:
    return f"print({json.dumps(dados)!r}, flush=True)\n"


def test_claude_cmd_recebe_prompt_e_sistema_multilinha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corpo = (
        "arg = sys.argv[sys.argv.index('--append-system-prompt-file') + 1]\n"
        "tudo = sys.stdin.buffer.read().decode() + '#' + open(arg, encoding='utf-8').read()\n"
        "print(json.dumps({'type': 'result', 'subtype': 'success', 'result': tudo}))\n"
    )
    _claude_falso(tmp_path, monkeypatch, corpo)
    pedido = 'ação "x" & 100% %PATH%\n' + "p" * 20000
    sistema = "linha 1\nlinha <2> | ^fim\n" + "s" * 20000
    ex = llm.rodar_claude(pedido, root=tmp_path, modelo="m", sistema=sistema)
    assert ex.erro is None
    assert ex.texto == f"{pedido}#{sistema}"


def test_claude_ausente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert "não encontrado" in (llm.rodar_claude("p", root=tmp_path, modelo="m").erro or "")


def test_timeout_mata_processo_mudo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _claude_falso(tmp_path, monkeypatch, "time.sleep(30)\n")
    inicio = time.monotonic()
    ex = llm.rodar_claude("p", root=tmp_path, modelo="m", timeout_s=1)
    assert time.monotonic() - inicio < 15
    assert "tempo esgotado" in (ex.erro or "")


def test_stderr_vai_para_o_erro_sem_travar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _claude_falso(
        tmp_path, monkeypatch, "sys.stderr.write('x' * 2_000_000 + ' sem login')\nsys.exit(3)\n"
    )
    ex = llm.rodar_claude("p", root=tmp_path, modelo="m", timeout_s=60)
    assert "saiu com 3" in (ex.erro or "") and (ex.erro or "").endswith("sem login")
    assert len(ex.erro or "") < 3000


@pytest.mark.parametrize(
    "corpo",
    [
        _evento(type="result", subtype="success", is_error=True, result="Invalid API key"),
        _evento(type="result", subtype="error_max_budget_usd", is_error=True),
        "sys.exit(1)\n",
        "pass\n",
    ],
)
def test_erro_de_execucao_no_gatilho_e_inconclusivo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, corpo: str
) -> None:
    _claude_falso(tmp_path, monkeypatch, corpo)
    r = llm.avaliar_gatilho(llm.CasoGatilho("exemplo", "p", False), root=tmp_path, modelo="m")
    assert r.execucao.erro and r.inconclusivo and not r.acertou


def test_encerrar_cedo_nao_e_erro(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uso = {"type": "tool_use", "name": "Skill", "input": {"skill": "exemplo"}}
    corpo = _evento(type="assistant", message={"content": [uso]}) + "time.sleep(30)\n"
    _claude_falso(tmp_path, monkeypatch, corpo)
    r = llm.avaliar_gatilho(llm.CasoGatilho("exemplo", "p", True), root=tmp_path, modelo="m")
    assert r.acertou and not r.inconclusivo and r.execucao.erro is None


def test_orcamento_estourado_depois_de_decidir_nao_e_erro(monkeypatch: pytest.MonkeyPatch) -> None:
    ex = llm.Execucao(skills_acionadas=["outra"], erro="error_max_budget_usd")
    monkeypatch.setattr(llm, "rodar_claude", lambda *a, **k: ex)
    r = llm.avaliar_gatilho(llm.CasoGatilho("exemplo", "p", False), root=Path(), modelo="m")
    assert r.acertou and not r.inconclusivo


def _gatilho(
    acertou: bool, erro: str | None = None, pedido: str = "faz X"
) -> llm.ResultadoGatilho:
    caso = llm.CasoGatilho("exemplo", pedido, True)
    return llm.ResultadoGatilho(caso, acertou, acertou, None, llm.Execucao(erro=erro))


def test_inconclusivo_aparece_como_erro_e_nao_dispara_proposta(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    av = avaliar.AvaliacaoSkill("exemplo", _avaliar(root), gatilhos=[_gatilho(False, "sem login")])
    assert av.acerto_gatilho is None
    assert not av.precisa_de_proposta(90)
    assert avaliar._falhas_em_texto(av) == []
    texto = avaliar.montar_relatorio([av], _proj(root), modo="completo", modelo="m")
    assert "Erros de execução" in texto and "sem login" in texto
    assert "Sem achados nem falhas" not in texto


@pytest.mark.parametrize("marca", [">", "|", ">-", "|-", ">+", ">2-"])
def test_descricao_em_bloco_yaml(marca: str) -> None:
    texto = f"---\nname: x\ndescription: {marca}\n  Faz X.\n  Use quando pede X.\n\n  Fim.\nmodel: m\n---\ncorpo\n"
    meta, corpo = estatico._separar(texto)
    separador = "\n" if marca.startswith("|") else " "
    assert meta["description"].startswith(f"Faz X.{separador}Use quando pede X.")
    assert meta["description"].endswith("Fim.")
    assert meta["name"] == "x" and meta["model"] == "m" and corpo == "corpo\n"


def _propor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, proposta: str, config: str = ""
) -> tuple[avaliar.AvaliacaoSkill, avaliar.Projeto, list[Path]]:
    """Roda ``propor_e_validar`` com um modelo falso: só aciona se a descrição citar "X"."""
    root = _repo(tmp_path / "proj", config)
    proj = _proj(root)
    skill_md = proj.skill_md("exemplo")
    if not skill_md.exists():
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text(SKILL_BOA, encoding="utf-8")
    (skill_md.parent / "evals.toml").write_text(
        '[[gatilho]]\npedido = "faz X"\nespera = true\n', encoding="utf-8"
    )
    raizes: list[Path] = []

    def gatilho(caso: llm.CasoGatilho, *, root: Path, modelo: str) -> llm.ResultadoGatilho:
        raizes.append(root)
        instalada = root / ".claude/skills/exemplo/SKILL.md"
        acionou = "pede X" in instalada.read_text(encoding="utf-8")
        assert (root / "Makefile").exists()
        return llm.ResultadoGatilho(caso, acionou, acionou, None, llm.Execucao())

    monkeypatch.setattr(llm, "avaliar_gatilho", gatilho)
    monkeypatch.setattr(llm, "propor", lambda *a, **k: llm.Proposta("exemplo", proposta, "-", llm.Execucao()))
    av = avaliar.AvaliacaoSkill("exemplo", _avaliar(root), gatilhos=[_gatilho(True)])
    av.metricas.placar = 50
    avaliar.propor_e_validar(av, proj, modelo="m", modelo_proposta="m", paralelo=1)
    avaliar.aplicar(av, proj)
    return av, proj, raizes


def test_proposta_que_perde_o_gatilho_e_rejeitada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nova = SKILL_BOA.replace("pede X", "pede Y")
    av, proj, raizes = _propor(tmp_path, monkeypatch, nova)
    assert av.veredito.startswith("rejeitada") and "gatilho" in av.veredito
    assert proj.skill_md("exemplo").read_text(encoding="utf-8") == SKILL_BOA
    assert raizes and raizes[0] != proj.raiz and not raizes[0].exists()
    assert "Acerto de gatilho | 100% | 0% |" in avaliar.montar_relatorio([av], proj, modo="completo", modelo="m")


def test_descricao_nova_que_mantem_o_gatilho_e_aplicada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nova = SKILL_BOA.replace("Faz X.", "Faz X rápido.")
    av, proj, _ = _propor(tmp_path, monkeypatch, nova)
    assert av.veredito == "recomendada" and av.aplicada


def test_descricao_igual_nao_repete_gatilhos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    av, _, raizes = _propor(tmp_path, monkeypatch, SKILL_BOA + "\nMais.\n")
    assert raizes == [] and av.veredito == "recomendada"


def test_skill_fora_do_claude_nao_e_medida_e_fica_para_revisao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nova = SKILL_BOA.replace("Faz X.", "Faz X rápido.")
    av, proj, raizes = _propor(tmp_path, monkeypatch, nova, '[skills]\npasta_skills = "outras"\n')
    assert raizes == [] and av.veredito.startswith("revisão manual") and not av.aplicada


def test_erro_na_medicao_nao_recomenda(tmp_path: Path) -> None:
    av = _av_com_proposta(tmp_path / "a", False, True)
    av.tarefas[0].execucao.erro = "sem login"
    assert avaliar.decidir(av).startswith("inconclusiva")


def test_sem_casos_nao_recomenda_so_por_encolher(tmp_path: Path) -> None:
    av = _av_com_proposta(tmp_path, True, True)
    av.tarefas, av.proposta_tarefas = [], []
    av.proposta_metricas = estatico.Metricas(tokens_estimados=1, placar=av.metricas.placar)
    assert avaliar.decidir(av) != "recomendada"


SO_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="busca no diretório atual é do Windows")


@pytest.fixture
def _busca_no_diretorio_atual(monkeypatch: pytest.MonkeyPatch) -> None:
    """Estado padrão do Windows, mesmo que o ambiente de quem testa já desligue a busca."""
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)


def _cmd(pasta: Path, nome: str, corpo: str) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{nome}.cmd"
    arquivo.write_text(f"@{corpo}\n", encoding="utf-8")
    return arquivo


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
@pytest.mark.parametrize("entrada", [None, ".", "bin"])
def test_nao_executa_o_que_esta_no_diretorio_atual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entrada: str | None
) -> None:
    """Nem pela busca implícita do Windows, nem por entrada relativa no PATH."""
    repo = tmp_path / "repo"
    for pasta in (repo, repo / "bin"):
        _cmd(pasta, "claude", f'echo plantado> "{tmp_path / "plantado"}"')
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PATH", entrada or str(tmp_path / "vazia"))
    ex = llm.rodar_claude("p", root=repo, modelo="m")
    assert not (tmp_path / "plantado").exists()
    assert "não encontrado" in (ex.erro or "")


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
def test_arquivo_plantado_nao_esconde_o_do_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    _cmd(repo, "claude", f'echo plantado> "{tmp_path / "plantado"}"')
    monkeypatch.chdir(repo)
    _claude_falso(tmp_path, monkeypatch, _evento(type="result", subtype="success", result="do PATH"))
    assert llm.rodar_claude("p", root=repo, modelo="m").texto == "do PATH"
    assert not (tmp_path / "plantado").exists()


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
def test_pasta_do_projeto_posta_no_path_vale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Um venv dentro do projeto, que o usuário pôs no PATH com caminho absoluto, é escolha dele."""
    ferramenta = _cmd(tmp_path / "repo/.venv/Scripts", "ferramenta", "echo ok")
    monkeypatch.chdir(tmp_path / "repo")
    monkeypatch.setenv("PATH", str(ferramenta.parent))
    assert os.path.normcase(estatico.executavel("ferramenta") or "") == os.path.normcase(ferramenta)


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
def test_wrapper_cmd_nao_busca_comandos_no_repositorio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O ``claude.cmd`` do npm chama ``node`` por nome, e o ``cmd.exe`` olharia primeiro o repositório."""
    repo = tmp_path / "repo"
    _cmd(repo, "ajudante", f'echo plantado> "{tmp_path / "plantado"}"')
    bin_falso = tmp_path / "bin"
    _cmd(bin_falso, "claude", "call ajudante")
    _cmd(bin_falso, "ajudante", f'echo legitimo> "{tmp_path / "legitimo"}"')
    monkeypatch.setenv("PATH", f"{bin_falso}{os.pathsep}{os.environ['PATH']}")
    llm.rodar_claude("p", root=repo, modelo="m")
    assert (tmp_path / "legitimo").exists() and not (tmp_path / "plantado").exists()


def test_git_e_chamado_por_caminho_absoluto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Por nome, o ``CreateProcess`` acharia um ``git.exe`` no diretório atual."""
    chamados: list[str] = []

    def run_falso(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        chamados.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 128, "", "")

    monkeypatch.setattr(subprocess, "run", run_falso)
    root = _repo(tmp_path / "repo")
    estatico.simbolo_existe(root, "x_y")
    avaliar.raiz_do_repositorio(root)
    avaliar._copiar_projeto(_proj(root), tmp_path / "copia")
    assert len(chamados) == 3 and all(os.path.isabs(c) for c in chamados)


def test_sem_git_nada_e_chamado_por_nome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(estatico, "executavel", lambda _: None, raising=False)
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: pytest.fail("chamou sem ter o executável"))
    root = _repo(tmp_path / "repo")
    assert estatico.simbolo_existe(root, "x_y")
    assert avaliar.raiz_do_repositorio(root) == root
    avaliar._copiar_projeto(_proj(root), tmp_path / "copia")
    assert (tmp_path / "copia/Makefile").exists()
