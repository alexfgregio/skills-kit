import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { CATALOGO, DESCRICOES, MODELOS, SKILLS, interpretarSelecao } from "./catalogo.js";
import { HELP, run, type Deps } from "./cli.js";
import { completarInit } from "./perguntas.js";
import { TEMPLATES, detectarPrefixo, instalar, script } from "./instalar.js";
import { acharPython, candidatos, type Spawn } from "./python.js";

let dir: string;
let saida: string[];

function deps(extra: Partial<Deps> = {}): Deps {
  return { cwd: dir, out: (m) => saida.push(m), err: (m) => saida.push(m), versao: () => "9.9.9", home: join(dir, "outra-casa"), ...extra };
}

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "skills-kit-"));
  mkdirSync(join(dir, ".git"));
  saida = [];
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

describe("init", () => {
  it("instala as skills, a configuração, os workflows e o .gitignore", () => {
    mkdirSync(join(dir, ".claude/skills/app-um"), { recursive: true });
    mkdirSync(join(dir, ".claude/skills/app-dois"), { recursive: true });
    writeFileSync(join(dir, ".claude/skills/app-um/SKILL.md"), "x");
    writeFileSync(join(dir, ".claude/skills/app-dois/SKILL.md"), "x");

    expect(run(["init"], deps())).toBe(0);

    for (const f of [
      ".claude/skills/avaliar-skills/SKILL.md",
      ".claude/skills/avaliar-skills/scripts/avaliar.py",
      ".claude/skills/avaliar-skills/references/entrevista.md",
      ".claude/skills/auditoria-seguranca/scripts/varrer.py",
      ".claude/skills/auditoria-seguranca/references/owasp-top10-2025.md",
      ".github/workflows/skills-eval.yml",
      ".github/workflows/seguranca.yml",
    ]) {
      expect(existsSync(join(dir, f)), f).toBe(true);
    }
    expect(readFileSync(join(dir, ".claude/skills-kit.toml"), "utf8")).toContain('prefixo = "app-"');
    expect(readFileSync(join(dir, ".gitignore"), "utf8")).toContain(".skills-kit/");
    expect(saida.join("\n")).toContain("Próximos passos");
  });

  it("não sobrescreve nada e roda de novo sem duplicar o .gitignore", () => {
    const skill = join(dir, ".claude/skills/avaliar-skills/SKILL.md");
    mkdirSync(join(dir, ".claude/skills/avaliar-skills"), { recursive: true });
    writeFileSync(skill, "minha versão");
    run(["init"], deps());
    run(["init"], deps());
    expect(readFileSync(skill, "utf8")).toBe("minha versão");
    expect(readFileSync(join(dir, ".gitignore"), "utf8").match(/\.skills-kit\//g)).toHaveLength(1);
  });

  it("--so seguranca --sem-ci instala só a auditoria", () => {
    expect(run(["init", "--so", "seguranca", "--sem-ci"], deps())).toBe(0);
    expect(existsSync(join(dir, ".claude/skills/auditoria-seguranca/SKILL.md"))).toBe(true);
    expect(existsSync(join(dir, ".claude/skills/avaliar-skills"))).toBe(false);
    expect(existsSync(join(dir, ".github"))).toBe(false);
    expect(existsSync(join(dir, ".claude/skills-kit.toml"))).toBe(false);
  });

  it("--so inválido falha", () => {
    expect(run(["init", "--so", "tudo"], deps())).toBe(2);
  });
});

const MODELOS_DIR = ".claude/skills/montar-skills/references/modelos";
const modelosEm = (pasta = MODELOS_DIR) => readdirSync(join(dir, pasta)).sort();

describe("escolha de skills", () => {
  it("sem opção, instala todas as skills e todos os modelos", () => {
    expect(run(["init", "--sem-ci"], deps())).toBe(0);
    for (const skill of SKILLS) expect(existsSync(join(dir, ".claude/skills", skill, "SKILL.md")), skill).toBe(true);
    expect(modelosEm()).toEqual(MODELOS.map((m) => `${m}.md`).sort());
  });

  it("--skills com modelos inclui o montar-skills e copia só os escolhidos", () => {
    expect(run(["init", "--skills", "git,grill-me"], deps())).toBe(0);
    expect(modelosEm()).toEqual(["git.md", "grill-me.md"]);
    expect(existsSync(join(dir, ".claude/skills/avaliar-skills"))).toBe(false);
    expect(existsSync(join(dir, ".github"))).toBe(false);

    run(["update"], deps());
    expect(modelosEm()).toEqual(["git.md", "grill-me.md"]);
    expect(existsSync(join(dir, ".claude/skills/auditoria-seguranca"))).toBe(false);

    run(["init", "--skills", "devops"], deps());
    expect(modelosEm()).toEqual(["devops.md", "git.md", "grill-me.md"]);
  });

  it("recusa nome desconhecido, --so junto de --skills e agente inválido", () => {
    expect(run(["init", "--skills", "nada"], deps())).toBe(2);
    expect(run(["init", "--skills", "git", "--so", "eval"], deps())).toBe(2);
    expect(run(["init", "--agente", "outro"], deps())).toBe(2);
    expect(existsSync(join(dir, ".claude"))).toBe(false);
  });

  it("--agente agents instala em .agents/skills, com os comandos apontando para lá", () => {
    expect(run(["init", "--agente", "agents", "--sem-ci"], deps())).toBe(0);
    const md = readFileSync(join(dir, ".agents/skills/avaliar-skills/SKILL.md"), "utf8");
    expect(md).toContain(".agents/skills/avaliar-skills/scripts/avaliar.py");
    expect(md).not.toContain(".claude/skills/");
    expect(existsSync(join(dir, ".claude/skills"))).toBe(false);
    expect(readFileSync(join(dir, ".claude/skills-kit.toml"), "utf8")).toContain('pasta_skills = ".agents/skills"');
  });

  it("--agente todos instala nas duas pastas e o update renova as duas", () => {
    run(["init", "--skills", "git", "--agente", "todos"], deps());
    const alvos = [".claude", ".agents"].map((p) =>
      join(dir, p, "skills/montar-skills/references/entrevista.md"),
    );
    for (const f of alvos) writeFileSync(f, "velho");
    run(["update"], deps());
    for (const f of alvos) expect(readFileSync(f, "utf8")).not.toBe("velho");
  });

  it("interpreta números, nomes e listar", () => {
    expect(interpretarSelecao("3 16")).toEqual({
      skills: ["montar-skills", "auditoria-seguranca"],
      modelos: ["git"],
    });
    expect(interpretarSelecao("4 7")).toEqual({ skills: ["revisar-harness", "publicar-versao"] });
    expect(interpretarSelecao("todas")).toEqual({ skills: [...SKILLS] });
    expect(interpretarSelecao("")).toBeTypeOf("string");
    expect(run(["listar"], deps())).toBe(0);
    expect(saida).toHaveLength(CATALOGO.length);
    const linhas = saida.join("\n").split("\n").filter((l) => /^ +\d+\. /.test(l));
    expect(linhas.map((l) => Number.parseInt(l, 10))).toEqual(CATALOGO.map((_, i) => i + 1));
    // As descrições começam na mesma coluna.
    expect(new Set(linhas.map((l) => l.indexOf(DESCRICOES[CATALOGO[linhas.indexOf(l)]!]))).size).toBe(1);
  });

  it("no terminal, o init pergunta e repete em resposta inválida", async () => {
    const respostas = ["xyz", "git devops", "9", "2"];
    const args = await completarInit(["init"], async () => respostas.shift() ?? "", (m) => saida.push(m));
    expect(args).toEqual(["init", "--skills", "git devops", "--agente", "agents"]);
    expect(await completarInit(["init", "--skills", "git"], async () => "x", () => {})).toEqual([
      "init",
      "--skills",
      "git",
    ]);
    expect(await completarInit(["init"], async () => "", () => {})).toEqual(["init", "--skills", "todas"]);
  });
});

describe("update", () => {
  it("renova os scripts e mantém o SKILL.md e o evals.toml do usuário", () => {
    instalar({ raiz: dir, skills: ["avaliar-skills"], ci: false, forcar: false, versao: "9.9.9", modo: "init" });
    const md = join(dir, ".claude/skills/avaliar-skills/SKILL.md");
    const py = join(dir, ".claude/skills/avaliar-skills/scripts/avaliar.py");
    writeFileSync(md, "editado");
    writeFileSync(py, "velho");
    const res = instalar({ raiz: dir, skills: ["avaliar-skills"], ci: false, forcar: false, versao: "9.9.9", modo: "update" });
    expect(readFileSync(md, "utf8")).toBe("editado");
    expect(readFileSync(py, "utf8")).not.toBe("velho");
    expect(res.atualizados).toContain(".claude/skills/avaliar-skills/scripts/avaliar.py");
  });
});

describe("catálogo", () => {
  it("SKILLS bate com as pastas de templates/skills", () => {
    expect(readdirSync(join(TEMPLATES, "skills")).sort()).toEqual([...SKILLS].sort());
  });

  it.each([
    ["montar", "montar-skills"],
    ["eval", "avaliar-skills"],
    ["seguranca", "auditoria-seguranca"],
    ["harness", "revisar-harness"],
    ["projeto", "revisar-projeto"],
    ["dependencias", "atualizar-dependencias"],
    ["versao", "publicar-versao"],
    ["arquivos", "arquitetar-arquivos"],
  ])("--so %s instala só a %s, e o update e o doctor a reconhecem", (atalho, skill) => {
    const carimbo = join(dir, ".claude/skills", skill, ".skills-kit-versao");
    expect(run(["init", "--so", atalho, "--sem-ci"], deps({ versao: () => "1.0.0" }))).toBe(0);
    expect(readdirSync(join(dir, ".claude/skills"))).toEqual([skill]);
    expect(readFileSync(carimbo, "utf8").trim()).toBe("1.0.0");
    saida = [];
    run(["doctor"], deps({ versao: () => "2.0.0", spawn: () => 0 }));
    expect(saida.join("\n")).toContain(`/${skill}: versão 1.0.0`);
    expect(run(["update"], deps({ versao: () => "2.0.0" }))).toBe(0);
    expect(readdirSync(join(dir, ".claude/skills"))).toEqual([skill]);
    expect(readFileSync(carimbo, "utf8").trim()).toBe("2.0.0");
  });

  it("os próximos passos do init citam as skills instaladas", () => {
    expect(run(["init", "--sem-ci"], deps())).toBe(0);
    const texto = saida.join("\n");
    for (const trecho of ["skills-kit harness", "revisar o projeto", "atualizar dependências", "preparar release", "organizar as pastas"]) {
      expect(texto).toContain(trecho);
    }
    expect(HELP).toContain("harness [pasta]");
  });
});

describe("harness", () => {
  const chamar = (args: string[], cwd = dir) => {
    const chamadas: { args: string[]; cwd: string }[] = [];
    const spawn: Spawn = (cmd, a, o) => {
      chamadas.push({ args: [cmd, ...a], cwd: o.cwd });
      return 0;
    };
    expect(run(["harness", ...args], deps({ spawn, cwd }))).toBe(0);
    const ultima = chamadas.at(-1)!;
    const i = ultima.args.findIndex((x) => x.endsWith("inventario.py"));
    return { script: ultima.args[i]!, args: ultima.args.slice(i + 1), cwd: ultima.cwd };
  };

  it("sem a skill instalada, roda o script do pacote sobre o topo do git", () => {
    const sub = join(dir, "a", "b");
    mkdirSync(sub, { recursive: true });
    const r = chamar(["--so-projeto", "--saida", "rel"], sub);
    expect(r.script).toBe(join(TEMPLATES, "skills/revisar-harness/scripts/inventario.py"));
    expect(r.args).toEqual([dir, "--so-projeto", "--saida", "rel"]);
    expect(r.cwd).toBe(sub);
  });

  it("usa o script instalado e respeita a pasta informada", () => {
    run(["init", "--so", "harness"], deps());
    const r = chamar(["--falhar-em", "alta", "outra", "--so-projeto"]);
    expect(r.script).toBe(join(dir, ".claude/skills/revisar-harness/scripts/inventario.py"));
    expect(r.args).toEqual(["--falhar-em", "alta", "outra", "--so-projeto"]);
  });
});

describe("eval e seguranca", () => {
  it("rodam o script instalado repassando os argumentos", () => {
    instalar({ raiz: dir, skills: ["avaliar-skills"], ci: false, forcar: false, versao: "9.9.9", modo: "init" });
    const chamadas: string[][] = [];
    const spawn: Spawn = (cmd, args) => {
      chamadas.push([cmd, ...args]);
      return 0;
    };
    expect(run(["eval", "estatico", "--quieto"], deps({ spawn }))).toBe(0);
    const ultima = chamadas.at(-1) ?? [];
    expect(ultima.join(" ")).toContain(join(".claude", "skills", "avaliar-skills", "scripts", "avaliar.py"));
    expect(ultima).toContain("--quieto");
    expect(ultima).toContain("--raiz");
  });

  it("sem instalar, usa o script do pacote", () => {
    expect(script(dir, "auditoria-seguranca", "varrer.py")).toContain("templates");
  });

  it("sem Python 3.11+ devolve 127", () => {
    const spawn: Spawn = () => 1;
    expect(run(["seguranca"], deps({ spawn }))).toBe(127);
  });
});

describe("python", () => {
  it("prefere SKILLS_KIT_PYTHON e depois o uv", () => {
    const lista = candidatos({ SKILLS_KIT_PYTHON: "/opt/py -X utf8" });
    expect(lista[0]).toEqual(["/opt/py", "-X", "utf8"]);
    expect(lista[1]?.[0]).toBe("uv");
  });

  it("acha o primeiro candidato que passa na checagem de versão", () => {
    const spawn: Spawn = (cmd) => (cmd === "python" ? 0 : 1);
    expect(acharPython(dir, spawn, {})).toEqual(["python"]);
  });
});

describe("diversos", () => {
  it("detecta o prefixo mais comum", () => {
    expect(detectarPrefixo(["app-a", "app-b", "outra", "x-c"])).toBe("app-");
    expect(detectarPrefixo(["a", "b-c"])).toBe("");
  });

  it("help, versão e comando desconhecido", () => {
    expect(run([], deps())).toBe(0);
    expect(saida[0]).toBe(HELP);
    expect(run(["--version"], deps())).toBe(0);
    expect(saida.at(-1)).toBe("9.9.9");
    expect(run(["xyz"], deps())).toBe(2);
  });

  it("doctor informa o que falta", () => {
    const spawn: Spawn = (cmd) => (cmd === "git" ? 0 : 1);
    expect(run(["doctor"], deps({ spawn }))).toBe(1);
    const texto = saida.join("\n");
    expect(texto).toContain("✓ git");
    expect(texto).toContain("✗ Python 3.11+");
  });
});

describe("versão instalada", () => {
  const carimbo = (pasta = ".claude/skills") => join(dir, pasta, "auditoria-seguranca/.skills-kit-versao");
  const versao = (v: string) => deps({ versao: () => v, spawn: () => 0 });
  const doctor = (v: string) => {
    saida = [];
    run(["doctor"], versao(v));
    return saida.join("\n");
  };

  it("init carimba cada skill e o update renova o carimbo", () => {
    run(["init", "--so", "seguranca", "--agente", "todos"], versao("1.0.0"));
    for (const pasta of [".claude/skills", ".agents/skills"]) {
      expect(readFileSync(carimbo(pasta), "utf8").trim()).toBe("1.0.0");
    }
    run(["update"], versao("1.1.0"));
    for (const pasta of [".claude/skills", ".agents/skills"]) {
      expect(readFileSync(carimbo(pasta), "utf8").trim()).toBe("1.1.0");
    }
  });

  it("init não carimba a versão nova em cima de uma cópia antiga que ele manteve", () => {
    run(["init", "--so", "seguranca"], versao("1.0.0"));
    writeFileSync(join(dir, ".claude/skills/auditoria-seguranca/scripts/varrer.py"), "antigo");
    run(["init", "--so", "seguranca"], versao("2.0.0"));
    expect(readFileSync(carimbo(), "utf8").trim()).toBe("1.0.0");
  });

  it("doctor avisa cópia antiga ou sem carimbo, e cala quando está em dia", () => {
    run(["init", "--so", "seguranca"], versao("1.9.0"));
    expect(doctor("1.9.0")).not.toContain("skills-kit update");
    expect(doctor("1.8.0")).not.toContain("skills-kit update");
    expect(doctor("1.10.0")).toMatch(/auditoria-seguranca.*1\.9\.0.*1\.10\.0.*skills-kit update/);
    expect(doctor("1.9.0-beta.1")).not.toContain("skills-kit update");
    rmSync(carimbo());
    expect(doctor("1.9.0")).toMatch(/auditoria-seguranca.*sem carimbo.*skills-kit update/);
  });
});

describe("pasta home", () => {
  it.each(["init", "update"])("%s na home instala só as skills e avisa em uma linha", (comando) => {
    mkdirSync(join(dir, ".claude/skills/auditoria-seguranca"), { recursive: true });
    writeFileSync(join(dir, ".claude/skills/auditoria-seguranca/SKILL.md"), "x");
    expect(run([comando], deps({ home: dir }))).toBe(0);
    expect(existsSync(join(dir, ".claude/skills/auditoria-seguranca/scripts/varrer.py"))).toBe(true);
    for (const f of [".gitignore", ".github", ".claude/skills-kit.toml"]) {
      expect(existsSync(join(dir, f)), f).toBe(false);
    }
    expect(saida.filter((l) => l.includes("pasta home"))).toHaveLength(1);
    expect(saida.join("\n")).not.toContain("ANTHROPIC_API_KEY");
  });
});
