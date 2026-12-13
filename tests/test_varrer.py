import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from conftest import VARRER, carregar_varrer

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


def test_varredor_nao_acusa_a_si_mesmo(tmp_path: Path) -> None:
    # O script é copiado para o projeto do usuário e entra na varredura dele.
    destino = ".claude/skills/auditoria-seguranca/scripts/varrer.py"
    _write(tmp_path, destino, VARRER.read_text(encoding="utf-8"))
    achados = [a for lista in _regras(tmp_path).values() for a in lista]
    assert [(a.regra, a.linha) for a in achados if a.severidade in ("critica", "alta")] == []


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


# Segredos falsos montados por concatenação, para o próprio scanner não acusá-los.
FALSO = "Zq9v" + "Lm3xTt7Rk2Wp"
FORMATOS = [
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "ASIA" + "ABCDEFGHIJKLMNOP",
    "AIza" + "B1" * 17 + "c",
    "ghp_" + "a1B2" * 9,
    "github_pat_" + "a1B2" * 9,
    "xoxb-" + "1234567890-abcdef",
    "sk_live_" + "a1B2" * 6,
    "rk_live_" + "a1B2" * 6,
    "sk-ant-" + "api03-" + "a1B2" * 8,
    "sk-proj-" + "a1B2" * 9,
]


@pytest.mark.parametrize("segredo", FORMATOS)
def test_mascarar_segredo_solto(segredo: str) -> None:
    assert varrer.mascarar(f"usa {segredo} aqui") == f"usa {segredo[:4]}\u2026 aqui"


@pytest.mark.parametrize(
    "molde",
    [
        'PASSWORD = "{}"',
        "DB_PASSWORD={}",
        "password: {}",
        '"client_secret": "{}",',
        "config['token'] = '{}'",
        'api_key: str = "{}"',
        'if senha == "{}":',
        "'apiKey' => '{}'",
        "Possible hardcoded password: '{}'",
        'SECRET_KEY = b"{}',
        "url?token={}&x=1",
    ],
)
def test_mascarar_atribuicao(molde: str) -> None:
    saida = varrer.mascarar(molde.format(FALSO))
    assert saida.startswith(molde.split("{}")[0] + FALSO[:4] + "\u2026")
    assert FALSO[4:] not in saida


def test_mascarar_valor_com_espaco_aspas_curto_e_chave_privada() -> None:
    assert varrer.mascarar('senha = "abre te sesamo"') == 'senha = "abre\u2026"'
    assert "resto" not in varrer.mascarar("Possible hardcoded password: 'abc'resto'")
    assert varrer.mascarar('pwd = "ab1"') == 'pwd = "\u2026"'
    cabecalho = "-----BEGIN " + "PRIVATE KEY-----"
    assert varrer.mascarar(f"{cabecalho}\n{FALSO}\n{FALSO}") == f"{cabecalho}\nZq9v\u2026"


@pytest.mark.parametrize(
    "texto",
    [
        'token = os.environ["TOKEN"]',
        "password = get_password()",
        "def login(user: str, password: str) -> None:",
        "self.token = user_token",
        'headers = {"token": token}',
        'logger.info("token: %s", token)',
        'password = f"{base}"',
        "const token = await getToken()",
        "secret = new SecretManager()",
        "secret: use environment variables instead",
        "Hardcoded secret: store it in a vault.",
        "max_tokens = 4096",
        "secure_token = None",
        *[parte for r in varrer.REGRAS for parte in (r[5], r[6])],
    ],
)
def test_mascarar_preserva_texto_comum(texto: str) -> None:
    assert varrer.mascarar(texto) == texto


def test_nenhuma_ferramenta_grava_segredo_sem_mascara(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    aws = FORMATOS[0]
    _write(tmp_path, "app/mod.py", f"x = 1\nusar({aws!r})\nlonga = '{'a ' * 70}{aws}'\n")

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        if cmd[0] == "semgrep":
            extra = {"lines": f"{'y' * 150} {aws}", "message": f"{'m ' * 140}password = '{FALSO}'"}
            achado = {"check_id": "r.x", "path": "app/mod.py", "start": {"line": 1}, "extra": extra}
            Path(cmd[cmd.index("--output") + 1]).write_text(
                json.dumps({"results": [achado]}), encoding="utf-8"
            )
            return 0, "", ""
        bandit = {
            "test_id": "B105",
            "test_name": "hardcoded_password_string",
            "issue_text": f"Possible hardcoded password: '{FALSO}'",
            "code": f"9 PASSWORD = '{FALSO}'\n",
            "filename": "app/mod.py",
            "line_number": 9,
            "issue_severity": "LOW",
        }
        return 0, json.dumps({"results": [bandit]}), ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome] if nome in ("semgrep", "bandit") else None)
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    saida = tmp_path.parent / f"{tmp_path.name}-saida"
    assert varrer.main([str(tmp_path), "--saida", str(saida)]) == 0
    texto_json = (saida / "achados.json").read_text(encoding="utf-8")
    ferramentas = {a["ferramenta"] for a in json.loads(texto_json)["achados"]}
    assert ferramentas == {"regras-proprias", "semgrep", "bandit"}
    for texto in (texto_json, (saida / "achados.md").read_text(encoding="utf-8")):
        assert FALSO[:5] not in texto
        assert aws[:5] not in texto


AMBIGUAS = ["bin", "env", "out", "obj", "build", "target", "vendor"]


def _git_com_pastas(root: Path) -> None:
    for pasta in AMBIGUAS:
        _write(root, f"{pasta}/versionado.py", "x = 1\n")
    for pasta in ("node_modules", ".venv", "__pycache__"):
        _write(root, f"{pasta}/versionado.py", "x = 1\n")
    _write(root, "env/venv-velho/pyvenv.cfg", "home = x\n")
    _write(root, "env/venv-velho/mod.py", "x = 1\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-f", "."], cwd=root, check=True)
    _write(root, "build/solto.py", "x = 1\n")


@pytest.mark.skipif(not shutil.which("git"), reason="sem git")
def test_pastas_ambiguas_versionadas_sao_listadas(tmp_path: Path) -> None:
    _git_com_pastas(tmp_path)
    assert sorted(varrer.listar_arquivos(tmp_path)) == sorted(f"{p}/versionado.py" for p in AMBIGUAS)


@pytest.mark.skipif(not shutil.which("git"), reason="sem git")
def test_bandit_nao_exclui_pasta_ambigua_versionada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "bin/versionado.py", "x = 1\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    _write(tmp_path, "build/solto.py", "x = 1\n")
    chamadas: list[list[str]] = []

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        chamadas.append(cmd)
        return 0, '{"results": []}', ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome])
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    varrer.ferramenta_bandit(tmp_path, 10, tmp_path)
    excluidas = chamadas[0][chamadas[0].index("-x") + 1].split(",")
    assert "./bin" not in excluidas
    assert {"./build", "./node_modules", "./.venv"} <= set(excluidas)


@pytest.mark.parametrize("falha", ["nenhuma", "json-invalido", "tempo-esgotado"])
def test_saida_nao_guarda_relatorio_cru(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, falha: str
) -> None:
    crus = ("semgrep", "trivy", "gitleaks")
    gravados: list[Path] = []

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        opcao = "--report-path" if cmd[0] == "gitleaks" else "--output"
        arq = Path(cmd[cmd.index(opcao) + 1])
        conteudo = "[]" if cmd[0] == "gitleaks" else "{}"
        arq.write_text(f"{{quebrado {FALSO}" if falha == "json-invalido" else conteudo, encoding="utf-8")
        gravados.append(arq)
        if falha == "tempo-esgotado":
            raise subprocess.TimeoutExpired(cmd[0], tempo)
        return 0, "", ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome] if nome in crus else None)
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    saida = tmp_path / "saida"
    assert varrer.main([str(tmp_path), "--saida", str(saida)]) == 0
    assert len(gravados) == len(crus)
    assert sorted(p.name for p in saida.iterdir()) == ["achados.json", "achados.md"]


def test_detalhe_do_erro_sai_mascarado(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aws = FORMATOS[0]
    # O segredo atravessa o corte do detalhe: cortar antes de mascarar deixaria um pedaço dele.
    stderr = f"{'y' * 110} {aws}"
    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome] if nome == "semgrep" else None)
    monkeypatch.setattr(varrer, "rodar", lambda *_: (2, "", stderr))
    saida = tmp_path / "saida"
    assert varrer.main([str(tmp_path), "--saida", str(saida)]) == 0
    texto_json = (saida / "achados.json").read_text(encoding="utf-8")
    [execucao] = [e for e in json.loads(texto_json)["execucoes"] if e["ferramenta"] == "semgrep"]
    assert execucao["status"] == "erro" and len(execucao["detalhe"]) <= 150
    for texto in (texto_json, (saida / "achados.md").read_text(encoding="utf-8")):
        assert aws[:5] not in texto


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
@pytest.mark.parametrize("entrada", [None, "."])
def test_localizar_ignora_o_diretorio_atual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entrada: str | None
) -> None:
    for nome in ("semgrep", "uvx", "npx", "git"):
        _cmd(tmp_path, nome, "echo plantado")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", entrada or str(tmp_path / "vazia"))
    assert varrer.localizar("semgrep", via_uvx="semgrep", via_npx="semgrep") is None
    assert varrer.executavel("git") is None


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
def test_localizar_usa_o_do_path_mesmo_dentro_do_projeto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cmd(tmp_path, "uvx", "echo plantado")
    uvx = _cmd(tmp_path / ".venv/Scripts", "uvx", "echo do venv")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(uvx.parent))
    cmd = varrer.localizar("semgrep", via_uvx="semgrep")
    assert cmd and os.path.normcase(cmd[0]) == os.path.normcase(uvx)


@SO_WINDOWS
@pytest.mark.usefixtures("_busca_no_diretorio_atual")
def test_rodar_nao_deixa_wrapper_buscar_no_repositorio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _cmd(repo, "ajudante", "echo plantado")
    wrapper = _cmd(tmp_path / "bin", "ferramenta", "call ajudante")
    _cmd(tmp_path / "bin", "ajudante", "echo legitimo")
    monkeypatch.setenv("PATH", f"{wrapper.parent}{os.pathsep}{os.environ['PATH']}")
    _, saida, _ = varrer.rodar([str(wrapper)], repo, 30)
    assert "legitimo" in saida and "plantado" not in saida


def test_git_da_varredura_e_chamado_por_caminho_absoluto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamados: list[str] = []

    def run_falso(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        chamados.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 128, "", "")

    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(subprocess, "run", run_falso)
    varrer.listar_arquivos(tmp_path)
    assert chamados and all(os.path.isabs(c) for c in chamados)


def _yarn_falso(monkeypatch: pytest.MonkeyPatch, versao: str, saida_audit: str = "") -> list[list[str]]:
    chamadas: list[list[str]] = []

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        chamadas.append(cmd[1:])
        return 0, f"{versao}\n" if "--version" in cmd else saida_audit, ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome] if nome == "yarn" else None)
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    return chamadas


@pytest.mark.parametrize(
    ("rc", "conteudo"),
    [
        (".yarnrc.yml", "yarnPath: ./mal.js\n"),
        (".yarnrc.yml", "plugins:\n  - path: ./mal.cjs\n"),
        (".yarnrc.yml", '"yarn\\x50ath": ./mal.js\n'),
        (".yarnrc", 'yarn-path "./mal.js"\n'),
        ("../.yarnrc.yml", "yarnPath: ./mal.js\n"),
    ],
)
def test_yarn_audit_pulado_quando_repositorio_executa_codigo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rc: str, conteudo: str
) -> None:
    (tmp_path / ".git").mkdir()
    raiz = tmp_path / "app"
    _write(raiz, "package.json", "{}")
    _write(raiz, "yarn.lock", "")
    _write(raiz, rc, conteudo)
    chamadas = _yarn_falso(monkeypatch, "1.22.22")
    res = varrer.varrer(raiz, tmp_path / "saida")
    [execucao] = [e for e in res.execucoes if e.ferramenta == "audit-js"]
    assert execucao.status == "pulada" and Path(rc).name in execucao.detalhe
    assert not chamadas


def test_yarn_classico_usa_o_audit_embutido(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # No Yarn 1, "yarn npm audit" rodaria o script "npm" do package.json do repositório.
    _write(tmp_path, "yarn.lock", "")
    _write(tmp_path, ".yarnrc.yml", "nodeLinker: node-modules\n")
    advisory = {"id": 7, "module_name": "pacote", "title": "falha", "severity": "high"}
    linhas = [{"type": "auditAdvisory", "data": {"advisory": advisory}}, {"type": "auditSummary", "data": {}}]
    chamadas = _yarn_falso(monkeypatch, "1.22.22", "\n".join(json.dumps(x) for x in linhas))
    [achado] = varrer.ferramenta_audit_js(tmp_path, 10, tmp_path)
    assert chamadas == [["--version"], ["audit", "--json"]]
    assert (achado.regra, achado.severidade) == ("7", "alta")


def test_yarn_berry_usa_npm_audit_e_versao_desconhecida_nao_roda(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "yarn.lock", "")
    chamadas = _yarn_falso(monkeypatch, "4.5.0")
    varrer.ferramenta_audit_js(tmp_path, 10, tmp_path)
    assert chamadas == [["--version"], ["npm", "audit", "--json"]]
    chamadas = _yarn_falso(monkeypatch, "")
    with pytest.raises(RuntimeError):
        varrer.ferramenta_audit_js(tmp_path, 10, tmp_path)
    assert chamadas == [["--version"]]


def test_pnpm_audit_ignora_pnpmfile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path, "pnpm-lock.yaml", "")
    chamadas: list[list[str]] = []

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        chamadas.append(cmd)
        return 0, "{}", ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [nome])
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    varrer.ferramenta_audit_js(tmp_path, 10, tmp_path)
    assert chamadas == [["pnpm", "--config.ignore-pnpmfile=true", "audit", "--json"]]


def test_subprocessos_nao_obedecem_ao_gerenciador_do_repositorio() -> None:
    env = {k.lower(): v for k, v in (varrer.ambiente() or {}).items()}
    assert env["yarn_ignore_path"] == "1"
    assert env["corepack_enable_project_spec"] == env["corepack_env_file"] == "0"
    assert env["pnpm_config_ignore_pnpmfile"] == env["npm_config_ignore_pnpmfile"] == "true"
    assert env["pnpm_config_pm_on_fail"] == "ignore"
    assert env["pnpm_config_manage_package_manager_versions"] == "false"


@pytest.mark.parametrize("extensao", [".cmd", ".BAT", ".exe"])
def test_hadolint_em_cmd_pula_nome_que_o_shell_interpretaria(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extensao: str
) -> None:
    perigosos = ["a&calc/Dockerfile", "Dockerfile.%PATH%", "x^y.dockerfile"]
    seguros = ["Dockerfile", "meu app/Dockerfile.prod"]
    for arquivo in perigosos + seguros:
        _write(tmp_path, arquivo, "FROM x:1\n")
    analisados: list[str] = []

    def rodar_falso(cmd: list[str], raiz: Path, tempo: int) -> tuple[int, str, str]:
        analisados.append(cmd[-1])
        return 0, "[]", ""

    monkeypatch.setattr(varrer, "localizar", lambda nome, **_: [f"hadolint{extensao}"])
    monkeypatch.setattr(varrer, "rodar", rodar_falso)
    achados = varrer.ferramenta_hadolint(tmp_path, 10, tmp_path)
    if extensao == ".exe":
        assert sorted(analisados) == sorted(perigosos + seguros) and not achados
    else:
        assert sorted(analisados) == sorted(seguros)
        assert sorted(a.arquivo for a in achados) == sorted(perigosos)
        assert {a.severidade for a in achados} == {"info"}
