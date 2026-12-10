import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "templates/skills/revisar-harness/scripts/inventario.py"


def _carregar() -> ModuleType:
    spec = importlib.util.spec_from_file_location("inventario", SCRIPT)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["inventario"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


inventario = _carregar()

# Montados em partes para não dispararem os scanners deste repositório.
SEGREDO_MD = "sk-ant-" + "api03QwErTy1234567890zzzz"
SEGREDO_ENV = "valorsemformato" + "-muito-secreto"
SEGREDO_HEADER = "Zx9" + "qLmNoPqRsTuVwXy"
SEGREDO_URL = "senhaDaUrl" + "987654"
SEGREDO_ARG = "argumento" + "Sigiloso42"
SEGREDO_REGRA = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123"
SEGREDO_HOOK = "hookToken" + "123456789"
SEGREDO_MEMORIA = "AKIA" + "QRSTUVWXYZ234567"
VALOR_ENV_COMUM = "ambiente-interno-do-cliente"
SEGREDOS = (
    SEGREDO_MD,
    SEGREDO_ENV,
    SEGREDO_HEADER,
    SEGREDO_URL,
    SEGREDO_ARG,
    SEGREDO_REGRA,
    SEGREDO_HOOK,
    SEGREDO_MEMORIA,
    VALOR_ENV_COMUM,
)


def _gravar(base: Path, rel: str, conteudo: Any) -> Path:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    texto = conteudo if isinstance(conteudo, str) else json.dumps(conteudo, indent=2)
    p.write_text(texto, encoding="utf-8")
    return p


def _skill(base: Path, nome: str, descricao: str, corpo: str = "# Corpo\n") -> None:
    _gravar(base, f"{nome}/SKILL.md", f"---\nname: {nome}\ndescription: {descricao}\n---\n\n{corpo}")


@pytest.fixture
def cenario(tmp_path: Path) -> tuple[Path, Path]:
    home, raiz = tmp_path / "home", tmp_path / "meu-projeto"
    outro = tmp_path / "outro-repositorio"
    for p in (home, raiz, outro):
        p.mkdir()
    repetida = "Sempre rode a verificação completa do projeto antes de considerar a tarefa pronta."
    _gravar(home, ".claude/CLAUDE.md", f"# Global\n\n{repetida}\n")
    _gravar(raiz, "CLAUDE.md", f"# Projeto\n\n{repetida}\n\nChave: {SEGREDO_MD}\n\nVeja @docs/guia.md e @sumido.md\n")
    _gravar(raiz, "docs/guia.md", "# Guia\n")
    _gravar(
        home,
        ".claude/settings.json",
        {
            "permissions": {"defaultMode": "auto"},
            "env": {"AMBIENTE": VALOR_ENV_COMUM},
            "autoMode": {"environment": [f"Repositório confiável em {outro.as_posix()}"], "soft_deny": []},
        },
    )
    _gravar(
        raiz,
        ".claude/settings.local.json",
        {
            "permissions": {"allow": ["Bash(*)", f"Bash(curl -H 'x: {SEGREDO_REGRA}' x)", f"Bash(echo {VALOR_ENV_COMUM})"]},
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": f"/opt/x/guarda.sh --token {SEGREDO_HOOK}"}]}
                ]
            },
        },
    )
    _gravar(
        home,
        ".claude.json",
        {
            "oauthAccount": {"accessToken": "nao-deve-ser-lido-123456"},
            "mcpServers": {
                "global-um": {
                    "command": f"C:\\Program Files\\nodejs\\npx.cmd --api-key={SEGREDO_ARG}",
                    "args": ["--token", SEGREDO_ARG],
                    "env": {"API_TOKEN": SEGREDO_ENV},
                },
                "remoto": {
                    "type": "http",
                    "url": f"https://u:{SEGREDO_URL}@exemplo.invalid/mcp",
                    "headers": {"Authorization": f"Bearer {SEGREDO_HEADER}"},
                },
            },
            "projects": {outro.as_posix(): {}, raiz.as_posix(): {"mcpServers": {"so-local": {"command": "uvx"}}}},
        },
    )
    _gravar(raiz, ".mcp.json", {"mcpServers": {"do-repo": {"command": "node", "env": {"X_SECRET": "${X_SECRET}"}}}})
    skills_home, skills_proj = home / ".claude/skills", raiz / ".claude/skills"
    _skill(skills_home, "repetida", 'Faz algo. Use quando "fazer o deploy".', "# A\n")
    _skill(skills_proj, "repetida", "Faz algo diferente.", "# B\n")
    _skill(skills_proj, "publicar", 'Publica. Use quando "Fazer o Deploy".')
    _gravar(raiz, ".claude/agents/revisor.md", "---\nname: revisor\n---\n")
    _gravar(raiz, ".claude/commands/subir.md", "Sobe a versão.\n")
    slug = inventario.slug_projeto(raiz)
    memoria = f".claude/projects/{slug}/memory"
    _gravar(home, f"{memoria}/MEMORY.md", "- [Um](um.md)\n- [Fantasma](fantasma.md)\n")
    _gravar(home, f"{memoria}/um.md", f"chave {SEGREDO_MEMORIA}\n")
    _gravar(home, f"{memoria}/orfa.md", "sem índice\n")
    _gravar(home, ".claude/skills-kit.toml", "[skills]\n")
    _gravar(home, ".gitignore", "\n# Relatórios do skills-kit\n.skills-kit/\n")
    return home, raiz


def _rodar(home: Path, raiz: Path, saida: Path, *extra: str) -> tuple[int, dict[str, Any], str]:
    codigo = inventario.main([str(raiz), "--home", str(home), "--saida", str(saida), *extra])
    dados = json.loads((saida / "harness.json").read_text(encoding="utf-8"))
    return codigo, dados, (saida / "harness.md").read_text(encoding="utf-8")


def _por_regra(dados: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    achados: dict[str, list[dict[str, Any]]] = {}
    for a in dados["achados"]:
        achados.setdefault(a["regra"], []).append(a)
    return achados


def _foto(*pastas: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for base in pastas for p in base.rglob("*") if p.is_file()}


def test_nenhum_segredo_nem_valor_de_env_nas_saidas(
    cenario: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home, raiz = cenario
    _, dados, md = _rodar(home, raiz, tmp_path / "saida")
    terminal = capsys.readouterr()
    tudo = md + json.dumps(dados, ensure_ascii=False) + terminal.out + terminal.err
    for segredo in SEGREDOS:
        assert segredo not in tudo
        assert segredo[:12] not in tudo
    assert "nao-deve-ser-lido" not in tudo
    assert "exemplo.invalid" not in tudo
    locais = {a["arquivo"].split(":")[0] for a in _por_regra(dados)["segredo"]}
    assert {"CLAUDE.md", ".claude/settings.local.json", "~/.claude.json"} <= locais
    assert any(arquivo.endswith("um.md") for arquivo in locais)


def test_inventario(cenario: tuple[Path, Path], tmp_path: Path) -> None:
    home, raiz = cenario
    _, dados, _ = _rodar(home, raiz, tmp_path / "saida")
    inv = dados["inventario"]
    mcp = {s["nome"]: s for s in inv["mcp"]}
    assert mcp["global-um"] == {"nome": "global-um", "escopo": "usuario", "tipo": "stdio", "comando": "npx.cmd"}
    assert mcp["remoto"]["comando"] == ""
    assert mcp["so-local"]["escopo"] == "local"
    assert mcp["do-repo"]["escopo"] == "projeto"
    instrucoes = {i["arquivo"] for i in inv["instrucoes"]}
    assert {"CLAUDE.md", "~/.claude/CLAUDE.md", "docs/guia.md"} <= instrucoes
    assert {(s["nome"], s["escopo"]) for s in inv["skills"]} >= {("repetida", "usuario"), ("repetida", "projeto")}
    assert [a["nome"] for a in inv["subagentes"]] == ["revisor"]
    assert [c["nome"] for c in inv["comandos"]] == ["subir"]
    assert inv["permissoes"]["defaultMode"] == "auto"
    assert inv["hooks"][0]["comando"] == "guarda.sh"
    assert sorted(inv["memoria"]["arquivos"]) == ["orfa.md", "um.md"]


def test_achados(cenario: tuple[Path, Path], tmp_path: Path) -> None:
    home, raiz = cenario
    _, dados, md = _rodar(home, raiz, tmp_path / "saida")
    achados = _por_regra(dados)
    assert achados["permissao-larga"][0]["severidade"] == "alta"
    assert achados["sem-deny"][0]["severidade"] == "alta"
    assert "outro-repositorio" in achados["global-especifico"][0]["explicacao"]
    assert achados["skill-duplicada"][0]["severidade"] == "media"
    assert "fazer o deploy" in achados["gatilho-disputado"][0]["explicacao"]
    assert "instrucao-repetida" in achados
    assert "fantasma.md" in achados["memoria-quebrada"][0]["explicacao"]
    assert "orfa.md" in achados["memoria-fora-do-indice"][0]["explicacao"]
    assert "sumido.md" in achados["import-quebrado"][0]["explicacao"]
    assert "global-um" in achados["mcp-usuario"][0]["explicacao"]
    assert {a["arquivo"] for a in achados["init-na-home"]} == {"~/.gitignore", "~/.claude/skills-kit.toml"}
    assert "sem-instrucoes" not in achados
    protegidos = {a["regra"] for a in dados["achados"] if a["protegido"]}
    assert {"permissao-larga", "sem-deny", "global-especifico"} <= protegidos
    for a in dados["achados"]:
        assert a["id"] and a["arquivo"] and a["explicacao"] and a["ajuste"]
        assert a["bloco"] in {"limpeza", "sanitizacao", "ajustes"}
        assert a["id"] in md


def test_deny_completo_nao_vira_achado(tmp_path: Path) -> None:
    deny = ["Read(**/.env)", "Read(**/.env.*)", "Read(**/*.pem)", "Read(**/*.key)", "Read(**/*.pfx)"]
    _gravar(tmp_path, "p/.claude/settings.json", {"permissions": {"deny": deny, "allow": ["Bash(git status:*)"]}})
    _, dados, _ = _rodar(tmp_path / "h", tmp_path / "p", tmp_path / "s")
    regras = _por_regra(dados)
    assert "sem-deny" not in regras and "permissao-larga" not in regras
    assert "sem-instrucoes" in regras


def test_instrucao_longa(tmp_path: Path) -> None:
    _gravar(tmp_path, "p/CLAUDE.md", "regra\n" * 300)
    _, dados, _ = _rodar(tmp_path / "h", tmp_path / "p", tmp_path / "s")
    assert "instrucao-longa" in _por_regra(dados)


def test_so_projeto_ignora_a_home(cenario: tuple[Path, Path], tmp_path: Path) -> None:
    home, raiz = cenario
    _, dados, md = _rodar(home, raiz, tmp_path / "saida", "--so-projeto")
    assert "~/" not in md and "~/" not in json.dumps(dados["inventario"])
    assert {s["escopo"] for s in dados["inventario"]["mcp"]} == {"projeto"}
    assert "init-na-home" not in _por_regra(dados)


def test_falhar_em_e_somente_leitura(cenario: tuple[Path, Path], tmp_path: Path) -> None:
    home, raiz = cenario
    antes = _foto(home, raiz)
    codigo, _, _ = _rodar(home, raiz, tmp_path / "saida", "--falhar-em", "alta")
    assert codigo == 1
    assert _foto(home, raiz) == antes
    vazio = tmp_path / "vazio"
    _gravar(vazio, "CLAUDE.md", "# ok\n")
    _gravar(vazio, ".claude/settings.json", {"permissions": {"deny": ["Read(**/.env*)", "Read(**/*.{pem,key,pfx})"]}})
    codigo, _, _ = _rodar(tmp_path / "sem-home", vazio, tmp_path / "s2", "--falhar-em", "alta")
    assert codigo == 0


def test_json_invalido_vira_achado(tmp_path: Path) -> None:
    _gravar(tmp_path, "p/.claude/settings.json", "{ quebrado")
    _, dados, _ = _rodar(tmp_path / "h", tmp_path / "p", tmp_path / "s")
    assert "arquivo-ilegivel" in _por_regra(dados)


def test_nomes_e_prosa_nao_viram_segredo(tmp_path: Path) -> None:
    mcp = {"mcpServers": {"a": {"command": "a", "env": {"TOKEN_SAVIOR_CLIENT": "claude-code"}}}}
    _gravar(tmp_path, "p/.mcp.json", mcp)
    _gravar(tmp_path, "p/CLAUDE.md", "Senhas: argon2/bcrypt/scrypt.\n")
    _, dados, _ = _rodar(tmp_path / "h", tmp_path / "p", tmp_path / "s")
    assert "segredo" not in _por_regra(dados)


def test_skill_do_kit_sem_carimbo_de_versao(tmp_path: Path) -> None:
    home, raiz = tmp_path / "h", tmp_path / "p"
    _skill(home / ".claude/skills", "avaliar-skills", "Avalia.")
    _skill(raiz / ".claude/skills", "montar-skills", "Monta.")
    _gravar(raiz, ".claude/skills/montar-skills/.skills-kit-versao", "0.2.0\n")
    _skill(raiz / ".claude/skills", "minha-skill", "Não é do kit.")
    _, dados, _ = _rodar(home, raiz, tmp_path / "s")
    achados = _por_regra(dados)
    assert [a["arquivo"] for a in achados["skill-sem-versao"]] == ["~/.claude/skills/avaliar-skills/SKILL.md"]
    assert "skills-kit update" in achados["skill-sem-versao"][0]["ajuste"]
    assert "skill-versoes-diferentes" not in achados
    versoes = {s["nome"]: s["versao"] for s in dados["inventario"]["skills"]}
    assert versoes == {"avaliar-skills": "", "montar-skills": "0.2.0", "minha-skill": ""}


def test_skill_do_kit_com_versoes_diferentes_entre_escopos(tmp_path: Path) -> None:
    home, raiz = tmp_path / "h", tmp_path / "p"
    for base, versao in ((home, "0.1.0"), (raiz, "0.2.0")):
        _skill(base / ".claude/skills", "revisar-projeto", "Revisa.")
        _gravar(base, ".claude/skills/revisar-projeto/.skills-kit-versao", f"{versao}\n")
    _, dados, _ = _rodar(home, raiz, tmp_path / "s")
    achados = _por_regra(dados)
    explicacao = achados["skill-versoes-diferentes"][0]["explicacao"]
    assert "0.1.0" in explicacao and "0.2.0" in explicacao
    # O carimbo não conta como diferença de conteúdo.
    assert achados["skill-duplicada"][0]["severidade"] == "baixa"
    assert "skill-sem-versao" not in achados
