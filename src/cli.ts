import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { type NomeSkill, type Selecao, SKILLS, interpretarSelecao, listagem } from "./catalogo.js";
import { mesmaPasta } from "./executavel.js";
import { type Agente, PASTAS_AGENTE, instaladaEm, instalar, maisAntiga, script, versaoInstalada } from "./instalar.js";
import { type Spawn, acharPython, realSpawn, rodarScript } from "./python.js";

export const HELP = `skills-kit: avaliação das skills do Claude Code e auditoria de segurança para qualquer projeto.

Uso: skills-kit <comando> [opções]

Comandos:
  init [pasta]         Instala as skills escolhidas, a configuração, os workflows do GitHub e o .gitignore.
                       Em terminal, pergunta o que instalar. Não sobrescreve nada. Na pasta home, instala só
                       as skills.
  listar               Mostra as skills e os modelos que dá para escolher
  update [pasta]       Atualiza os scripts e referências das skills instaladas (mantém SKILL.md e evals.toml;
                       --forcar troca tudo)
  eval [modo] [...]    Avalia as skills: estatico (grátis), completo (claude -p; --propor, --aplicar) ou casos
                       (escreve evals.toml). Opções repassadas ao avaliar.py (--skills, --modelo, --saida...)
  seguranca [pasta]    Varredura de segurança OWASP (scanners instalados + regras próprias). Opções repassadas
                       ao varrer.py (--saida, --sem-ferramentas, --falhar-em alta)
  harness [pasta]      Inventário somente leitura do harness do Claude Code; sem pasta, o topo do git. Opções
                       repassadas ao inventario.py (--so-projeto, --saida, --falhar-em alta)
  doctor               Confere Python, claude, git, os scanners de segurança e a versão das skills instaladas

Opções do init/update:
  --skills a,b         Escolhe skills e modelos (veja "listar"); "todas" é o padrão fora do terminal
  --so montar|eval|seguranca|harness|projeto|dependencias|versao|arquivos
                       Atalho para uma só skill do kit
  --agente claude|agents|todos
                       .claude/skills (padrão), .agents/skills (Codex e outros) ou os dois
  --sem-ci             Não cria os workflows em .github/workflows
  --forcar             Sobrescreve arquivos existentes

Depois do init, peça ao seu agente "monte as skills deste projeto". "skills-kit eval casos" escreve os casos de
teste e "skills-kit eval completo --propor" mede e propõe correções.`;

export interface Deps {
  cwd: string;
  out(m: string): void;
  err(m: string): void;
  versao(): string;
  spawn?: Spawn;
  /** Pasta home; sem isto, a do sistema. */
  home?: string;
}

function raizGit(inicio: string): string {
  let dir = resolve(inicio);
  for (;;) {
    if (existsSync(join(dir, ".git"))) return dir;
    const pai = dirname(dir);
    if (pai === dir) return resolve(inicio);
    dir = pai;
  }
}

const ATALHOS: Record<string, NomeSkill> = {
  montar: "montar-skills",
  eval: "avaliar-skills",
  seguranca: "auditoria-seguranca",
  harness: "revisar-harness",
  projeto: "revisar-projeto",
  dependencias: "atualizar-dependencias",
  versao: "publicar-versao",
  arquivos: "arquitetar-arquivos",
};

/** O que instalar, ou o texto do erro. Sem opção: tudo no ``init``, o que já existe no ``update``. */
function selecionar(
  raiz: string,
  modo: "init" | "update",
  so: string | undefined,
  skills: string | undefined,
): Selecao | string {
  if (so !== undefined && skills !== undefined) return "use --so ou --skills, não os dois.";
  if (skills !== undefined) return interpretarSelecao(skills);
  if (so !== undefined) {
    const skill = ATALHOS[so];
    if (skill) return { skills: [skill] };
    return `--so aceita ${Object.keys(ATALHOS).join(", ")} (veio "${so}").`;
  }
  if (modo === "init") return { skills: [...SKILLS] };
  return { skills: SKILLS.filter((s) => instaladaEm(raiz, s).length > 0) };
}

function instalarCmd(args: string[], deps: Deps, modo: "init" | "update"): number {
  const { values, positionals } = parseArgs({
    args,
    allowPositionals: true,
    options: {
      so: { type: "string" },
      skills: { type: "string" },
      agente: { type: "string" },
      "sem-ci": { type: "boolean" },
      forcar: { type: "boolean" },
    },
  });
  const raiz = resolve(deps.cwd, positionals[0] ?? ".");
  const selecao = selecionar(raiz, modo, values.so, values.skills);
  if (typeof selecao === "string") {
    deps.err(selecao);
    return 2;
  }
  const agente = values.agente as Agente | undefined;
  if (agente !== undefined && !Object.hasOwn(PASTAS_AGENTE, agente)) {
    deps.err(`--agente aceita "claude", "agents" ou "todos" (veio "${agente}").`);
    return 2;
  }
  if (!selecao.skills.length) {
    deps.out('Nenhuma skill do kit instalada. Use "skills-kit init".');
    return 0;
  }
  const naHome = mesmaPasta(raiz, deps.home ?? homedir());
  const res = instalar({
    raiz,
    ...selecao,
    agente,
    ci: !values["sem-ci"],
    forcar: Boolean(values.forcar),
    modo,
    versao: deps.versao(),
    soSkills: naHome,
  });
  for (const f of res.criados) deps.out(`  + ${f}`);
  for (const f of res.atualizados) deps.out(`  ~ ${f}`);
  if (res.mantidos.length) deps.out(`  = ${res.mantidos.length} arquivo(s) já existiam e foram mantidos`);
  if (naHome) deps.out("Esta é a sua pasta home: só as skills, sem workflows, .gitignore nem skills-kit.toml.");
  if (modo === "init") {
    deps.out("");
    deps.out("Pronto. Próximos passos:");
    const tem = (s: NomeSkill) => selecao.skills.includes(s);
    const pedidos: [NomeSkill, string][] = [
      ["montar-skills", "monte as skills deste projeto"],
      ["revisar-projeto", "revisar o projeto"],
      ["atualizar-dependencias", "atualizar dependências"],
      ["publicar-versao", "preparar release"],
      ["arquitetar-arquivos", "organizar as pastas do projeto"],
    ];
    for (const [skill, pedido] of pedidos) {
      if (tem(skill)) deps.out(`  - No seu agente, peça: "${pedido}"`);
    }
    deps.out("  - skills-kit doctor                      # confere Python, claude e scanners");
    if (tem("avaliar-skills")) {
      deps.out("  - skills-kit eval                        # análise estática das skills (grátis)");
      deps.out("  - skills-kit eval casos                  # escreve evals.toml de cada skill (usa o claude)");
      deps.out("  - skills-kit eval completo --propor      # mede e propõe correções (usa o claude)");
      if (!naHome) deps.out("  No GitHub: crie o segredo ANTHROPIC_API_KEY para a avaliação semanal com o modelo.");
    }
    if (tem("auditoria-seguranca")) deps.out("  - skills-kit seguranca                   # varredura de segurança OWASP");
    if (tem("revisar-harness")) deps.out("  - skills-kit harness                     # inventário do harness (só lê)");
  }
  return 0;
}

/** Um aviso por cópia instalada que não tem carimbo ou é mais antiga que o pacote. */
function skillsDesatualizadas(raiz: string, versao: string): string[] {
  return SKILLS.flatMap((skill) =>
    instaladaEm(raiz, skill).flatMap((pasta) => {
      const instalada = versaoInstalada(raiz, pasta, skill);
      if (instalada && !maisAntiga(instalada, versao)) return [];
      const motivo = instalada ? `versão ${instalada}, o pacote é ${versao}` : "sem carimbo de versão";
      return [`! ${pasta}/${skill}: ${motivo}; rode "skills-kit update"`];
    }),
  );
}

/** Sem pasta nos argumentos, acrescenta o topo do git (no início, para não virar o valor de uma opção). */
function comRaiz(args: string[], raiz: string): string[] {
  const { positionals } = parseArgs({
    args,
    strict: false,
    allowPositionals: true,
    options: { home: { type: "string" }, saida: { type: "string" }, "falhar-em": { type: "string" } },
  });
  return positionals.length ? args : [raiz, ...args];
}

function doctor(deps: Deps): number {
  const spawn = deps.spawn ?? realSpawn;
  const py = acharPython(deps.cwd, spawn);
  const linhas: [string, boolean, string][] = [
    ["Python 3.11+", Boolean(py), py ? py.join(" ") : "instale o uv ou o Python 3.11+ (obrigatório)"],
  ];
  const ferramentas: [string, string[], string][] = [
    ["git", ["--version"], "obrigatório para conferir símbolos e segredos no histórico"],
    ["claude", ["--version"], "npm i -g @anthropic-ai/claude-code (eval completo e casos)"],
    ["semgrep", ["--version"], "pip install semgrep (ou via uvx, automático)"],
    ["gitleaks", ["version"], "https://github.com/gitleaks/gitleaks"],
    ["trivy", ["--version"], "https://trivy.dev"],
    ["osv-scanner", ["--version"], "https://github.com/google/osv-scanner"],
    ["hadolint", ["--version"], "https://github.com/hadolint/hadolint (só com Dockerfile)"],
  ];
  for (const [nome, args, dica] of ferramentas) {
    const ok = spawn(nome, args, { cwd: deps.cwd, inherit: false }) === 0;
    linhas.push([nome, ok, ok ? "ok" : dica]);
  }
  for (const [nome, ok, detalhe] of linhas) deps.out(`${ok ? "✓" : "✗"} ${nome.padEnd(13)} ${detalhe}`);
  for (const aviso of skillsDesatualizadas(raizGit(deps.cwd), deps.versao())) deps.out(aviso);
  return py ? 0 : 1;
}

export function run(argv: string[], deps: Deps): number {
  const [comando, ...resto] = argv;
  const spawn = deps.spawn ?? realSpawn;
  switch (comando) {
    case "init":
      return instalarCmd(resto, deps, "init");
    case "update":
      return instalarCmd(resto, deps, "update");
    case "listar":
      for (const linha of listagem()) deps.out(linha);
      return 0;
    case "eval": {
      const raiz = raizGit(deps.cwd);
      return rodarScript(script(raiz, "avaliar-skills", "avaliar.py"), [...resto, "--raiz", raiz], raiz, spawn);
    }
    case "seguranca": {
      const raiz = raizGit(deps.cwd);
      return rodarScript(script(raiz, "auditoria-seguranca", "varrer.py"), resto, deps.cwd, spawn);
    }
    case "harness": {
      const raiz = raizGit(deps.cwd);
      const inventario = script(raiz, "revisar-harness", "inventario.py");
      return rodarScript(inventario, comRaiz(resto, raiz), deps.cwd, spawn);
    }
    case "doctor":
      return doctor(deps);
    case "-v":
    case "--version":
      deps.out(deps.versao());
      return 0;
    case undefined:
    case "help":
    case "-h":
    case "--help":
      deps.out(HELP);
      return 0;
    default:
      deps.err(`Comando desconhecido: ${comando}\n\n${HELP}`);
      return 2;
  }
}
