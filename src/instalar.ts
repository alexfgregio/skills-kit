import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { type NomeModelo, type NomeSkill } from "./catalogo.js";

/** Pasta dos modelos que vão no pacote (a mesma a partir de ``src/`` e de ``dist/``). */
export const TEMPLATES = join(dirname(fileURLToPath(import.meta.url)), "..", "templates");

export const WORKFLOWS: Partial<Record<NomeSkill, string>> = {
  "avaliar-skills": "skills-eval.yml",
  "auditoria-seguranca": "seguranca.yml",
};
const PASTA_CLAUDE = ".claude/skills";
/** Lida pelo Codex e outros agentes. */
const PASTA_AGENTS = ".agents/skills";
export const PASTAS_AGENTE = {
  claude: [PASTA_CLAUDE],
  agents: [PASTA_AGENTS],
  todos: [PASTA_CLAUDE, PASTA_AGENTS],
};
export type Agente = keyof typeof PASTAS_AGENTE;
/** Arquivos que o usuário costuma ajustar: o ``update`` só os troca com ``--forcar``. */
const DO_USUARIO = new Set(["SKILL.md", "evals.toml"]);
export const ARQUIVO_CONFIG = join(".claude", "skills-kit.toml");
export const PASTA_RELATORIOS = ".skills-kit/";
/** Dentro de cada skill instalada: a versão do kit de que vieram os arquivos. */
export const ARQUIVO_VERSAO = ".skills-kit-versao";

export interface OpcoesInstalar {
  raiz: string;
  skills: NomeSkill[];
  ci: boolean;
  forcar: boolean;
  /** Versão do kit, gravada em cada skill cujos arquivos ficam iguais aos do pacote. */
  versao: string;
  /** A raiz não é um projeto (pasta home): sem configuração, workflows nem ``.gitignore``. */
  soSkills?: boolean;
  /** ``init`` não toca no que existe; ``update`` renova os scripts e referências. */
  modo: "init" | "update";
  /** Modelos do ``montar-skills``; sem isto, todos no ``init`` e só os já instalados no ``update``. */
  modelos?: NomeModelo[];
  /** Sem isto, usa a pasta da configuração (e, no ``update``, onde a skill já está). */
  agente?: Agente;
}

export interface Resultado {
  criados: string[];
  atualizados: string[];
  mantidos: string[];
}

function arquivos(pasta: string): string[] {
  return readdirSync(pasta).flatMap((nome) => {
    const caminho = join(pasta, nome);
    if (nome === "__pycache__") return [];
    return statSync(caminho).isDirectory() ? arquivos(caminho) : [caminho];
  });
}

/** Pasta das skills do projeto: a da configuração ou ``.claude/skills``. */
export function pastaSkills(raiz: string): string {
  const cfg = join(raiz, ARQUIVO_CONFIG);
  if (existsSync(cfg)) {
    const m = /^\s*pasta_skills\s*=\s*"([^"]+)"/m.exec(readFileSync(cfg, "utf8"));
    if (m?.[1]) return m[1];
  }
  return PASTA_CLAUDE;
}

/** Pastas em que a skill já está instalada. */
export function instaladaEm(raiz: string, skill: NomeSkill): string[] {
  const pastas = new Set([pastaSkills(raiz), PASTA_AGENTS]);
  return [...pastas].filter((p) => existsSync(join(raiz, p, skill, "SKILL.md")));
}

/** A versão carimbada na skill instalada, ou ``null``. */
export function versaoInstalada(raiz: string, pasta: string, skill: NomeSkill): string | null {
  const carimbo = join(raiz, pasta, skill, ARQUIVO_VERSAO);
  const texto = existsSync(carimbo) ? readFileSync(carimbo, "utf8").trim() : "";
  return /^\d+\.\d+\.\d+/.test(texto) ? texto : null;
}

/** Compara ``x.y.z``; a pré-versão (``-beta``) vem antes da final. */
export function maisAntiga(versao: string, que: string): boolean {
  const opts = { numeric: true };
  const [a, preA] = versao.split(/-(.*)/);
  const [b, preB] = que.split(/-(.*)/);
  const base = (a as string).localeCompare(b as string, "en", opts);
  if (base !== 0) return base < 0;
  if (!preA || !preB) return Boolean(preA) && !preB;
  return preA.localeCompare(preB, "en", opts) < 0;
}

/** Prefixo comum (``app-``) de pelo menos duas skills, ou vazio. */
export function detectarPrefixo(nomes: string[]): string {
  const contagem = new Map<string, number>();
  for (const nome of nomes) {
    const i = nome.indexOf("-");
    if (i > 0) contagem.set(nome.slice(0, i + 1), (contagem.get(nome.slice(0, i + 1)) ?? 0) + 1);
  }
  const [melhor] = [...contagem.entries()].sort((a, b) => b[1] - a[1]);
  return melhor && melhor[1] >= 2 ? melhor[0] : "";
}

export function configPadrao(prefixo: string, pasta: string): string {
  return `# skills-kit: configuração da avaliação das skills (todas as chaves são opcionais).
[skills]
pasta_skills = "${pasta}"
pasta_agentes = ".claude/agents"
prefixo = "${prefixo}"        # citações \`${prefixo || "prefixo-"}*\` precisam ser skill ou subagente existente
ignorar = []                  # skills fora da avaliação (ex.: de terceiros)
regras = ["CLAUDE.md", "AGENTS.md", ".claude/rules/*.md"]  # texto que o agente já recebe (não repetir nas skills)
nao_simbolos = []             # palavras entre crases que não são símbolos do código

[limites]
limite_linhas = 80
limite_palavras = 900
alvo_placar = 90

[modelo]
modelo = "sonnet"             # roda os casos
modelo_proposta = "opus"      # escreve as propostas e os casos
paralelo = 4

[relatorios]
pasta_relatorios = ".skills-kit/relatorios"
`;
}

/** O arquivo do pacote, com os caminhos dos comandos apontando para a pasta em que será instalado. */
function conteudoPara(origem: string, pasta: string): Buffer {
  const bytes = readFileSync(origem);
  if (pasta === PASTA_CLAUDE || !origem.endsWith(".md")) return bytes;
  return Buffer.from(bytes.toString("utf8").replaceAll(`${PASTA_CLAUDE}/`, `${pasta}/`));
}

function copiar(conteudo: Buffer, destino: string, sobrescrever: boolean, raiz: string, res: Resultado): void {
  const rel = relative(raiz, destino).replaceAll("\\", "/");
  const existe = existsSync(destino);
  if (existe && (!sobrescrever || conteudo.equals(readFileSync(destino)))) {
    res.mantidos.push(rel);
    return;
  }
  mkdirSync(dirname(destino), { recursive: true });
  writeFileSync(destino, conteudo);
  (existe ? res.atualizados : res.criados).push(rel);
}

/** Um modelo só entra se foi escolhido; sem escolha, o ``update`` renova apenas os instalados. */
function querArquivo(rel: string, destino: string, opts: OpcoesInstalar): boolean {
  const modelo = /^references\/modelos\/(.+)\.md$/.exec(rel)?.[1];
  if (!modelo || existsSync(destino)) return true;
  if (opts.modelos) return (opts.modelos as string[]).includes(modelo);
  return opts.modo === "init";
}

/** Copia as skills, a configuração, os workflows e ajusta o ``.gitignore``. */
export function instalar(opts: OpcoesInstalar): Resultado {
  const { raiz, forcar, modo } = opts;
  const res: Resultado = { criados: [], atualizados: [], mantidos: [] };
  const pasta = opts.agente ? (PASTAS_AGENTE[opts.agente][0] as string) : pastaSkills(raiz);

  for (const skill of opts.skills) {
    const origem = join(TEMPLATES, "skills", skill);
    const jaEm = modo === "update" ? instaladaEm(raiz, skill) : [];
    const pastas = opts.agente ? PASTAS_AGENTE[opts.agente] : jaEm.length ? jaEm : [pasta];
    for (const alvo of pastas) {
      let emDia = true;
      for (const arquivo of arquivos(origem)) {
        const rel = relative(origem, arquivo).replaceAll("\\", "/");
        const destino = join(raiz, alvo, skill, rel);
        if (!querArquivo(rel, destino, opts)) continue;
        const sobrescrever = forcar || (modo === "update" && !DO_USUARIO.has(rel));
        const conteudo = conteudoPara(arquivo, alvo);
        copiar(conteudo, destino, sobrescrever, raiz, res);
        if (!DO_USUARIO.has(rel) && !conteudo.equals(readFileSync(destino))) emDia = false;
      }
      // Uma cópia antiga que o ``init`` manteve não ganha o carimbo da versão nova.
      if (emDia) copiar(Buffer.from(`${opts.versao}\n`), join(raiz, alvo, skill, ARQUIVO_VERSAO), true, raiz, res);
    }
    const wf = WORKFLOWS[skill];
    if (opts.ci && wf && !opts.soSkills) {
      const modelo = readFileSync(join(TEMPLATES, "workflows", wf));
      copiar(modelo, join(raiz, ".github", "workflows", wf), forcar, raiz, res);
    }
  }

  if (opts.soSkills) return res;

  const cfg = join(raiz, ARQUIVO_CONFIG);
  if (!existsSync(cfg) && opts.skills.includes("avaliar-skills")) {
    const dir = join(raiz, pasta);
    const nomes = existsSync(dir) ? readdirSync(dir).filter((n) => existsSync(join(dir, n, "SKILL.md"))) : [];
    mkdirSync(dirname(cfg), { recursive: true });
    writeFileSync(cfg, configPadrao(detectarPrefixo(nomes), pasta));
    res.criados.push(ARQUIVO_CONFIG.replaceAll("\\", "/"));
  }

  const gitignore = join(raiz, ".gitignore");
  const atual = existsSync(gitignore) ? readFileSync(gitignore, "utf8") : "";
  if (!atual.split(/\r?\n/).some((l) => l.trim() === PASTA_RELATORIOS || l.trim() === "/.skills-kit/")) {
    const sep = atual && !atual.endsWith("\n") ? "\n" : "";
    writeFileSync(gitignore, `${atual}${sep}\n# Relatórios do skills-kit\n${PASTA_RELATORIOS}\n`);
    res.atualizados.push(".gitignore");
  }
  return res;
}

/** Script de uma skill: o instalado no projeto ou, se não houver, o do pacote. */
export function script(raiz: string, skill: NomeSkill, nome: string): string {
  const local = join(raiz, pastaSkills(raiz), skill, "scripts", nome);
  return existsSync(local) ? local : join(TEMPLATES, "skills", skill, "scripts", nome);
}
