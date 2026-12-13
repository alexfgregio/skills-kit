import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "templates/skills/arquitetar-arquivos/scripts/estrutura.py"


def _carregar() -> ModuleType:
    spec = importlib.util.spec_from_file_location("estrutura", SCRIPT)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["estrutura"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


estrutura = _carregar()


def _gravar(raiz: Path, rel: str, texto: str = "") -> None:
    p = raiz / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(texto, encoding="utf-8")


def _git(raiz: Path, *args: str) -> str:
    base = ["git", "-C", str(raiz), "-c", "user.name=t", "-c", "user.email=t@t"]
    return subprocess.run([*base, *args], check=True, capture_output=True, text=True).stdout


def _commit(raiz: Path) -> None:
    _git(raiz, "init", "-q")
    _git(raiz, "add", "-A")
    _git(raiz, "commit", "-qm", "x")


@pytest.fixture
def projeto(tmp_path: Path) -> Path:
    raiz = tmp_path / "projeto"
    _gravar(raiz, "src/utils.ts", 'import { x } from "./outro.js";\nexport const u = x;\n')
    _gravar(raiz, "src/outro.ts", "export const x = 1;\n")
    _gravar(raiz, "src/app.ts", 'import { u } from "./utils.js";\n')
    _gravar(raiz, "pacote/__init__.py")
    _gravar(raiz, "pacote/antigo.py", "VALOR = 1\n")
    _gravar(raiz, "pacote/uso.py", "from pacote.antigo import VALOR\nfrom . import antigo\n")
    _gravar(raiz, "README.md", "Veja [utils](src/utils.ts) e rode `python -m pacote`.\n")
    return raiz


def _plano(tmp_path: Path, *pares: tuple[str, str]) -> Path:
    p = tmp_path / "plano.toml"
    p.write_text("".join(f'[[mover]]\nde = "{de}"\npara = "{para}"\n' for de, para in pares), encoding="utf-8")
    return p


PARES = (("src/utils.ts", "src/texto/formatar.ts"), ("pacote/antigo.py", "pacote/nucleo/novo.py"))


def test_conferir_aponta_quem_cita_e_os_imports_do_proprio_arquivo(projeto: Path) -> None:
    achadas = {(a, t) for a, _, t, _ in estrutura.quebradas(projeto, list(PARES))}

    assert achadas == {
        ("README.md", "src/utils.ts"),
        ("src/app.ts", "./utils.js"),
        ("src/texto/formatar.ts", "./outro.js"),
        ("pacote/uso.py", "pacote.antigo"),
        ("pacote/uso.py", ".antigo"),
    }


@pytest.mark.parametrize("com_git", [True, False])
def test_mover_simula_aplica_e_conferir_zera_depois_das_correcoes(
    projeto: Path, tmp_path: Path, com_git: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    if com_git:
        _commit(projeto)
    plano = str(_plano(tmp_path, *PARES))

    assert estrutura.main(["mover", plano, str(projeto)]) == 0
    assert (projeto / "src/utils.ts").exists()
    assert estrutura.main(["mover", plano, str(projeto), "--aplicar"]) == 0
    assert not (projeto / "src/utils.ts").exists()
    assert (projeto / "src/texto/formatar.ts").exists()
    if com_git:
        assert "R  src/utils.ts -> src/texto/formatar.ts" in _git(projeto, "status", "--porcelain")
    assert estrutura.main(["conferir", plano, str(projeto)]) == 1

    _gravar(projeto, "README.md", "Veja [utils](src/texto/formatar.ts).\n")
    _gravar(projeto, "src/app.ts", 'import { u } from "./texto/formatar.js";\n')
    _gravar(projeto, "src/texto/formatar.ts", 'import { x } from "../outro.js";\n')
    _gravar(projeto, "pacote/uso.py", "from pacote.nucleo.novo import VALOR\nfrom .nucleo import novo\n")
    capsys.readouterr()

    assert estrutura.main(["conferir", plano, str(projeto)]) == 0, capsys.readouterr().out
    assert estrutura.main(["mover", plano, str(projeto), "--aplicar"]) == 0


def test_mover_pasta_inteira(projeto: Path, tmp_path: Path) -> None:
    _gravar(projeto, "ci.yml", "run: ls src\nrun: cat src/outro.ts\n")
    plano = _plano(tmp_path, ("src", "codigo"))

    achadas = {(a, t) for a, _, t, _ in estrutura.quebradas(projeto, estrutura.ler_plano(plano))}

    # Imports relativos entre arquivos que se movem juntos continuam valendo.
    assert achadas == {("README.md", "src/utils.ts"), ("ci.yml", "src/outro.ts")}
    assert estrutura.main(["mover", str(plano), str(projeto), "--aplicar"]) == 0
    assert (projeto / "codigo/app.ts").exists()
    assert not (projeto / "src").exists()


def test_mover_recusa_arvore_suja(projeto: Path, tmp_path: Path) -> None:
    _commit(projeto)
    _gravar(projeto, "src/outro.ts", "export const x = 2;\n")

    assert estrutura.main(["mover", str(_plano(tmp_path, *PARES)), str(projeto), "--aplicar"]) == 2
    assert (projeto / "src/utils.ts").exists()


@pytest.mark.parametrize(
    "pares",
    [
        [("src/utils.ts", "../fora.ts")],
        [("src/utils.ts", "/etc/x"), ("src/app.ts", "C:/x")],
        [("src/utils.ts", ".git/hooks/x")],
        [("src/utils.ts", "src/app.ts")],
        [("src/nada.ts", "src/x.ts")],
        [("src", "src/dentro")],
        [("src/utils.ts", "a.ts"), ("src/app.ts", "a.ts")],
        [("src", "lib"), ("src/app.ts", "app.ts")],
        [],
    ],
)
def test_plano_invalido_nao_move_nada(projeto: Path, tmp_path: Path, pares: list[tuple[str, str]]) -> None:
    antes = estrutura.listar(projeto)

    assert estrutura.main(["mover", str(_plano(tmp_path, *pares)), str(projeto), "--aplicar"]) == 2
    assert estrutura.listar(projeto) == antes


def test_mapear_mostra_sinais_e_dependencias(projeto: Path) -> None:
    _gravar(projeto, "src/minha-coisa.ts", "x\n" * 401)
    _gravar(projeto, "src/outraCoisa.ts")
    _gravar(projeto, "lib/a.ts", 'import "../src/app.js";\n')
    _gravar(projeto, "node_modules/x/index.js")

    mapa = estrutura.mapear(projeto)

    assert "nome vago: `src/utils.ts`" in mapa
    assert "`src/minha-coisa.ts` tem 401 linhas" in mapa
    assert "`src` mistura camelCase, kebab-case" in mapa
    assert "`lib` -> `src`: 1" in mapa
    assert "node_modules" not in mapa
