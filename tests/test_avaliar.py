import re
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
    assert {s.nome for s in todas} == {"avaliar-skills", "auditoria-seguranca", "montar-skills"}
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
