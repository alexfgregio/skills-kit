import json
from pathlib import Path
from typing import Any

import pytest
from conftest import carregar_varrer

varrer = carregar_varrer()


def _write(root: Path, rel: str, texto: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(texto, encoding="utf-8")


def _regras(root: Path) -> dict[str, list[Any]]:
    achados = varrer.regras_proprias(root, varrer.listar_arquivos(root))
    por_regra: dict[str, list[Any]] = {}
    for a in achados:
        por_regra.setdefault(a.regra, []).append(a)
    return por_regra


@pytest.mark.parametrize(
    ("codigo", "regra"),
    [
        ('cursor.execute(f"SELECT * FROM t WHERE id = {uid}")\n', "sql-concatenado"),
        ("subprocess.run(cmd, shell=True)\n", "shell-injecao"),
        ("data = pickle.loads(blob)\n", "desserializacao"),
        ("requests.get(url, verify=False)\n", "tls-desligado"),
        ('API_KEY = "a8f9c2d1e7b64f30"\n', "segredo-generico"),
        ("key = '" + "AKIA" + "ABCDEFGHIJKLMNOP'\n", "segredo-aws"),  # montada: não dispara scanners
        ('app.add_middleware(CORSMiddleware, allow_origins=["*"])\n', "cors-aberto"),
        ("try:\n    x()\nexcept Exception:\n    pass\n", "excecao-engolida"),
        ("eval(resposta_do_usuario)\n", "eval-dinamico"),
    ],
)
def test_regra_detecta(tmp_path: Path, codigo: str, regra: str) -> None:
    _write(tmp_path, "app/mod.py", codigo)
    assert regra in _regras(tmp_path)


def test_placeholder_e_supressao_nao_viram_achado(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "app/mod.py",
        'PASSWORD = "changeme-example"\n'
        'token = os.environ["TOKEN"]\n'
        'cursor.execute(f"DELETE FROM {TABELA}")  # noqa: S608\n',
    )
    assert _regras(tmp_path) == {}


def test_achado_em_teste_vira_baixa_e_nao_conta_na_nota(tmp_path: Path) -> None:
    _write(tmp_path, "tests/test_x.py", "subprocess.run(cmd, shell=True)\n")
    [achado] = _regras(tmp_path)["shell-injecao"]
    assert achado.em_teste and achado.severidade == "baixa"
    assert varrer.nota([achado]) == (100, "A")


def test_env_versionado(tmp_path: Path) -> None:
    _write(tmp_path, ".env", "X=1\n")
    _write(tmp_path, ".env.example", "X=\n")
    assert [a.arquivo for a in _regras(tmp_path)["env-versionado"]] == [".env"]


def test_nota_limita_repeticao_e_critico(tmp_path: Path) -> None:
    def a(sev: str, regra: str = "r") -> Any:
        return varrer.Achado("t", regra, sev, "A05", "m", "f.py", 1)

    assert varrer.nota([a("media")] * 10)[0] == 100 - 3 * 3
    assert varrer.nota([a("critica")])[1] == "D"


def test_mapeamento_owasp() -> None:
    assert varrer.owasp_de(cwe=89) == "A05"
    assert varrer.owasp_de("A01:2021 - Broken Access Control") == "A01"
    assert varrer.owasp_de("A06:2021 - Vulnerable and Outdated Components") == "A03"
    assert varrer.severidade_de("moderate") == "media"


def test_varredura_completa_sem_ferramentas(tmp_path: Path) -> None:
    _write(tmp_path, "src/app.py", "requests.get(u, verify=False)\n")
    _write(tmp_path, "Dockerfile", "FROM python\n")
    saida = tmp_path / "saida"
    assert varrer.main([str(tmp_path), "--sem-ferramentas", "--saida", str(saida)]) == 0
    dados = json.loads((saida / "achados.json").read_text(encoding="utf-8"))
    assert {"python", "docker"} <= set(dados["stack"])
    assert {a["regra"] for a in dados["achados"]} >= {"tls-desligado", "docker-latest"}
    assert "Cobertura das ferramentas" in (saida / "achados.md").read_text(encoding="utf-8")
    assert varrer.main([str(tmp_path), "--sem-ferramentas", "--saida", str(saida),
                        "--falhar-em", "alta"]) == 1
