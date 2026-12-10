/**
 * Resolve executáveis pelo PATH sem nunca procurar no diretório atual nem no projeto, e monta a chamada de
 * ``.cmd``/``.bat`` no Windows. Sem isto, o libuv procura no cwd e não acha o ``claude.cmd`` do npm.
 */
import { accessSync, constants, existsSync, lstatSync, realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, extname, isAbsolute, join, relative, resolve, sep, win32 } from "node:path";

export interface OpcoesResolver {
  cwd: string;
  env: NodeJS.ProcessEnv;
  home?: string;
}

export interface Comando {
  arquivo: string;
  args: string[];
  env: NodeJS.ProcessEnv;
  /** Linha de comando já escapada (``cmd.exe``). */
  verbatim?: boolean;
}

const WINDOWS = process.platform === "win32";

function caminhoReal(caminho: string): string {
  try {
    return realpathSync.native(caminho);
  } catch {
    return resolve(caminho);
  }
}

/** ``filho`` é a própria pasta ``pai`` ou está dentro dela. */
function dentro(pai: string, filho: string): boolean {
  const r = relative(pai, filho);
  return r !== ".." && !r.startsWith(`..${sep}`) && !isAbsolute(r);
}

export function mesmaPasta(a: string, b: string): boolean {
  return relative(caminhoReal(a), caminhoReal(b)) === "";
}

/** Variável de ambiente; no Windows o nome não distingue maiúsculas (``Path``). */
function variavel(env: NodeJS.ProcessEnv, nome: string, plataforma: NodeJS.Platform): string | undefined {
  if (plataforma !== "win32") return env[nome];
  const chave = Object.keys(env).find((k) => k.toUpperCase() === nome.toUpperCase());
  return chave === undefined ? undefined : env[chave];
}

/**
 * As entradas do PATH em que se pode procurar: só absolutas, nunca o diretório atual nem o projeto (pasta
 * acima dele com ``.git`` ou ``package.json``). Um "projeto" que contém a home não conta, senão as ferramentas
 * do usuário ficariam de fora.
 */
function pastasDoPath({ cwd, env, home = homedir() }: OpcoesResolver): string[] {
  const atual = caminhoReal(cwd);
  const casa = caminhoReal(home);
  const projetos: string[] = [];
  for (let dir = atual; ; dir = dirname(dir)) {
    const projeto = dir === atual || [".git", "package.json"].some((m) => existsSync(join(dir, m)));
    if (projeto && !dentro(dir, casa)) projetos.push(dir);
    if (dirname(dir) === dir) break;
  }
  return (variavel(env, "PATH", process.platform) ?? "")
    .split(WINDOWS ? ";" : ":")
    .map((p) => p.replaceAll('"', ""))
    .filter((p) => {
      if (!isAbsolute(p)) return false;
      const real = caminhoReal(p);
      return relative(atual, real) !== "" && !projetos.some((raiz) => dentro(raiz, real));
    });
}

function executavel(arquivo: string): boolean {
  try {
    if (!WINDOWS) accessSync(arquivo, constants.X_OK);
    return statSync(arquivo).isFile();
  } catch (e) {
    // Atalhos da Microsoft Store (``py.exe`` em WindowsApps): o stat dá EACCES, mas executam.
    return WINDOWS && (e as NodeJS.ErrnoException).code === "EACCES" && lstatSync(arquivo).isSymbolicLink();
  }
}

/** Nomes a tentar: no Windows, as extensões do PATHEXT que dá para executar. */
function variantes(cmd: string, env: NodeJS.ProcessEnv): string[] {
  if (!WINDOWS) return [cmd];
  const aceitas = [".com", ".exe", ".bat", ".cmd"];
  if (aceitas.includes(extname(cmd).toLowerCase())) return [cmd];
  return (variavel(env, "PATHEXT", "win32") ?? ".COM;.EXE;.BAT;.CMD")
    .split(";")
    .filter((ext) => aceitas.includes(ext.toLowerCase()))
    .map((ext) => cmd + ext);
}

/**
 * Caminho completo do executável, ou ``null``. Um ``cmd`` com separador é uma escolha explícita do usuário
 * (``SKILLS_KIT_PYTHON``) e não passa pelo PATH.
 */
export function resolverExecutavel(cmd: string, opts: OpcoesResolver): string | null {
  const explicito = cmd.includes("/") || (WINDOWS && cmd.includes("\\"));
  const bases = explicito ? [resolve(opts.cwd, cmd)] : pastasDoPath(opts).map((p) => join(p, cmd));
  for (const base of bases) {
    const achado = variantes(base, opts.env).find(executavel);
    if (achado) return achado;
  }
  return null;
}

/** O ambiente para o ``cmd.exe``: o atalho do npm chama ``node`` pelo nome, então o PATH também é filtrado. */
export function ambienteSemProjeto(opts: OpcoesResolver): NodeJS.ProcessEnv {
  const env = Object.fromEntries(Object.entries(opts.env).filter(([k]) => k.toUpperCase() !== "PATH"));
  return { ...env, PATH: pastasDoPath(opts).join(WINDOWS ? ";" : ":") };
}

/**
 * Como executar ``arquivo``. ``.cmd``/``.bat`` precisam do ``cmd.exe``: tudo vai entre aspas, e o que ele
 * interpreta mesmo assim (``"``, ``%``, ``!``, quebra de linha) é recusado (``null``).
 */
export function montarComando(
  arquivo: string,
  args: string[],
  env: NodeJS.ProcessEnv,
  plataforma: NodeJS.Platform = process.platform,
): Comando | null {
  if (plataforma !== "win32" || !/\.(cmd|bat)$/i.test(arquivo)) return { arquivo, args, env };
  const sistema = variavel(env, "SystemRoot", plataforma);
  if (!sistema || [arquivo, ...args].some((a) => /["%!\r\n\0]/.test(a))) return null;
  // A barra invertida final é dobrada para não escapar a aspa no programa que recebe o argumento.
  const linha = [arquivo, ...args].map((a) => `"${a.replace(/\\+$/, "$&$&")}"`).join(" ");
  return {
    arquivo: win32.join(sistema, "System32", "cmd.exe"),
    args: ["/d", "/v:off", "/s", "/c", `"${linha}"`],
    // Impede o cmd.exe de procurar programas no diretório atual.
    env: { ...env, NoDefaultCurrentDirectoryInExePath: "1" },
    verbatim: true,
  };
}
