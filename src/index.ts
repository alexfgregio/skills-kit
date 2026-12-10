#!/usr/bin/env node
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { createInterface } from "node:readline/promises";
import { fileURLToPath } from "node:url";
import { run } from "./cli.js";
import { completarInit } from "./perguntas.js";

const here = dirname(fileURLToPath(import.meta.url));
const out = (m: string) => console.log(m);

/** Em terminal interativo, o ``init`` pergunta o que instalar; ``null`` se o usuário desistir. */
async function argumentos(): Promise<string[] | null> {
  const args = process.argv.slice(2);
  if (args[0] !== "init" || !process.stdin.isTTY || !process.stdout.isTTY) return args;
  const rl = createInterface({ input: process.stdin, output: process.stdout });
  const fim = new AbortController();
  rl.once("close", () => fim.abort());
  try {
    return await completarInit(args, (p) => rl.question(p, { signal: fim.signal }), out);
  } catch (e) {
    if (fim.signal.aborted) return null;
    throw e;
  } finally {
    rl.close();
  }
}

const args = await argumentos();
process.exitCode = args
  ? run(args, {
      cwd: process.cwd(),
      out,
      err: (m) => console.error(m),
      versao: () =>
        (JSON.parse(readFileSync(join(here, "..", "package.json"), "utf8")) as { version: string }).version,
    })
  : 130;
