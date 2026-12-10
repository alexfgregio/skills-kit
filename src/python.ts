import { spawnSync } from "node:child_process";

/** Roda um comando e devolve o código de saída (``null`` se não deu para iniciar). */
export type Spawn = (cmd: string, args: string[], opts: { cwd: string; inherit: boolean }) => number | null;

export const realSpawn: Spawn = (cmd, args, { cwd, inherit }) => {
  // Sem shell e com argumentos em lista; `cmd` vem da lista fixa de candidatos ou do SKILLS_KIT_PYTHON do
  // próprio usuário, nunca do repositório analisado.
  // nosemgrep: javascript.lang.security.detect-child-process.detect-child-process
  const r = spawnSync(cmd, args, { cwd, stdio: inherit ? "inherit" : "ignore", windowsHide: true });
  return r.error ? null : r.status;
};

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
