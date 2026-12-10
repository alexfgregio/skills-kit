import { spawnSync } from "node:child_process";
import { ambienteSemProjeto, montarComando, resolverExecutavel } from "./executavel.js";

/** Roda um comando e devolve o código de saída (``null`` se não deu para iniciar). */
export type Spawn = (cmd: string, args: string[], opts: { cwd: string; inherit: boolean }) => number | null;

export function criarSpawn(env: NodeJS.ProcessEnv): Spawn {
  return (cmd, args, { cwd, inherit }) => {
    const arquivo = resolverExecutavel(cmd, { cwd, env });
    if (!arquivo) return null;
    const lote = /\.(cmd|bat)$/i.test(arquivo);
    const comando = montarComando(arquivo, args, lote ? ambienteSemProjeto({ cwd, env }) : env);
    if (!comando) {
      console.error(`Não executei ${arquivo}: um argumento tem ", %, ! ou quebra de linha, que o cmd.exe`);
      console.error("interpretaria. Retire o caractere ou use um executável .exe (veja SKILLS_KIT_PYTHON).");
      return null;
    }
    // Argumentos em lista, ou escapados por montarComando para .cmd/.bat; `cmd` vem da lista fixa de candidatos
    // ou do SKILLS_KIT_PYTHON do próprio usuário, e é resolvido fora do repositório analisado.
    // nosemgrep: javascript.lang.security.detect-child-process.detect-child-process
    const r = spawnSync(comando.arquivo, comando.args, {
      cwd,
      env: comando.env,
      stdio: inherit ? "inherit" : "ignore",
      windowsHide: true,
      windowsVerbatimArguments: comando.verbatim,
    });
    return r.error ? null : r.status;
  };
}

export const realSpawn: Spawn = (cmd, args, opts) => criarSpawn(process.env)(cmd, args, opts);

const VERSAO_MINIMA = "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)";

/**
 * Candidatos a interpretador Python 3.11+, na ordem de preferência: ``SKILLS_KIT_PYTHON``, o ``uv`` (baixa um
 * Python se faltar), ``python3``, ``python`` e o ``py -3`` do Windows.
 */
export function candidatos(env: NodeJS.ProcessEnv = process.env): string[][] {
  const lista: string[][] = [];
  if (env.SKILLS_KIT_PYTHON) lista.push(env.SKILLS_KIT_PYTHON.split(" ").filter(Boolean));
  lista.push(["uv", "run", "--no-project", "--python", ">=3.11", "python"]);
  lista.push(["python3"], ["python"], ["py", "-3"]);
  return lista;
}

/** O primeiro interpretador que roda e é 3.11+, ou ``null``. */
export function acharPython(cwd: string, spawn: Spawn = realSpawn, env = process.env): string[] | null {
  for (const cand of candidatos(env)) {
    const [cmd, ...args] = cand;
    if (cmd && spawn(cmd, [...args, "-c", VERSAO_MINIMA], { cwd, inherit: false }) === 0) return cand;
  }
  return null;
}

/** Roda um script Python repassando os argumentos; devolve o código de saída. */
export function rodarScript(
  script: string,
  args: string[],
  cwd: string,
  spawn: Spawn = realSpawn,
  env = process.env,
): number {
  const py = acharPython(cwd, spawn, env);
  if (!py) {
    console.error("Python 3.11+ não encontrado. Instale o uv (https://docs.astral.sh/uv/) ou o Python 3.11+, ou");
    console.error("aponte SKILLS_KIT_PYTHON para o interpretador.");
    return 127;
  }
  const [cmd, ...pre] = py;
  return spawn(cmd as string, [...pre, script, ...args], { cwd, inherit: true }) ?? 1;
}
