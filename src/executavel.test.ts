import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { montarComando, resolverExecutavel } from "./executavel.js";
import { criarSpawn } from "./python.js";

/** Imita o atalho da Microsoft Store, que o teste não tem como criar: ``stat`` dá EACCES e é um link. */
vi.mock("node:fs", async (original) => {
  const fs = await original<typeof import("node:fs")>();
  const atalho = (p: unknown) => String(p).toLowerCase().endsWith("atalho-da-loja.exe");
  return {
    ...fs,
    statSync: (p: string) => {
      if (atalho(p)) throw Object.assign(new Error("EACCES"), { code: "EACCES" });
      return fs.statSync(p);
    },
    lstatSync: (p: string) => (atalho(p) ? { isSymbolicLink: () => true } : fs.lstatSync(p)),
  };
});

const WINDOWS = process.platform === "win32";
let base: string;
let projeto: string;
let ferramentas: string;

/** Cria um executável de mentira (``.cmd`` no Windows) que anota os argumentos e sai com ``codigo``. */
function plantar(pasta: string, nome: string, codigo = 0): string {
  mkdirSync(pasta, { recursive: true });
  const arquivo = join(pasta, WINDOWS ? `${nome}.cmd` : nome);
  const corpo = WINDOWS
    ? `@echo off\r\necho %*> "%~dp0${nome}.args"\r\nexit /b ${codigo}\r\n`
    : `#!/bin/sh\necho "$@" > "$(dirname "$0")/${nome}.args"\nexit ${codigo}\n`;
  writeFileSync(arquivo, corpo);
  chmodSync(arquivo, 0o755);
  return arquivo;
}

const ambiente = (...pastas: string[]): NodeJS.ProcessEnv => ({
  PATH: pastas.join(delimiter),
  PATHEXT: ".COM;.EXE;.BAT;.CMD",
  SystemRoot: process.env.SystemRoot,
  ComSpec: process.env.ComSpec,
});
const resolver = (cmd: string, env: NodeJS.ProcessEnv, cwd = projeto) => resolverExecutavel(cmd, { cwd, env });
/** O Windows não distingue maiúsculas e a extensão vem como está no PATHEXT. */
const igual = (a: string | null, b: string) => expect(WINDOWS ? a?.toLowerCase() : a).toBe(WINDOWS ? b.toLowerCase() : b);

beforeEach(() => {
  base = mkdtempSync(join(tmpdir(), "skills-kit-exe-"));
  projeto = join(base, "projeto");
  ferramentas = join(base, "ferramentas");
  mkdirSync(join(projeto, ".git"), { recursive: true });
});
afterEach(() => {
  vi.restoreAllMocks();
  rmSync(base, { recursive: true, force: true });
});

describe("resolverExecutavel", () => {
  it("acha pelo PATH", () => {
    const alvo = plantar(ferramentas, "ferramenta");
    igual(resolver("ferramenta", ambiente(ferramentas)), alvo);
    expect(resolver("inexistente", ambiente(ferramentas))).toBeNull();
  });

  it("nunca usa o diretório atual nem o projeto, mesmo que estejam no PATH", () => {
    const sub = join(projeto, "sub");
    const bin = join(projeto, "node_modules", ".bin");
    for (const pasta of [projeto, sub, bin]) plantar(pasta, "ferramenta");
    const env = ambiente("", ".", "node_modules/.bin", projeto, sub, bin);
    expect(resolver("ferramenta", env, sub)).toBeNull();
    const alvo = plantar(ferramentas, "ferramenta");
    igual(resolver("ferramenta", ambiente(projeto, bin, ferramentas), sub), alvo);
  });

  it("com o projeto na home (ou acima), só a pasta atual fica de fora", () => {
    const alvo = plantar(join(projeto, "casa", "npm"), "ferramenta");
    const env = ambiente(join(projeto, "casa", "npm"));
    igual(resolverExecutavel("ferramenta", { cwd: projeto, env, home: join(projeto, "casa") }), alvo);
  });

  it.runIf(WINDOWS)("acha o atalho da Microsoft Store, que o stat não segue", () => {
    mkdirSync(ferramentas);
    igual(resolver("atalho-da-loja", ambiente(ferramentas)), join(ferramentas, "atalho-da-loja.exe"));
  });

  it("caminho informado pelo usuário é usado sem procurar no PATH", () => {
    const alvo = plantar(ferramentas, "ferramenta");
    igual(resolver(alvo, ambiente()), alvo);
  });
});

describe("montarComando", () => {
  const env = { SystemRoot: "C:\\Windows", PATH: "C:\\bin" };

  it(".exe roda direto, sem shell", () => {
    expect(montarComando("C:\\bin\\py.exe", ["a&b", '"%x'], env, "win32")).toMatchObject({
      arquivo: "C:\\bin\\py.exe",
      args: ["a&b", '"%x'],
    });
  });

  it(".cmd passa pelo cmd.exe com tudo entre aspas e sem buscar no diretório atual", () => {
    const c = montarComando("C:\\npm dir\\claude.cmd", ["--version", "a&b", "C:\\x\\"], env, "win32");
    expect(c?.arquivo.toLowerCase()).toBe("c:\\windows\\system32\\cmd.exe");
    expect(c?.args.at(-1)).toBe('""C:\\npm dir\\claude.cmd" "--version" "a&b" "C:\\x\\\\""');
    expect(c?.env?.NoDefaultCurrentDirectoryInExePath).toBe("1");
  });

  it.each(['a" & calc', "%PATH%", "a!b!", "a\nb"])("recusa argumento que o cmd.exe interpretaria: %j", (arg) => {
    expect(montarComando("C:\\bin\\x.cmd", [arg], env, "win32")).toBeNull();
  });
});

describe("spawn real", () => {
  it("roda o executável do PATH e ignora o plantado no projeto", () => {
    plantar(projeto, "ferramenta", 9);
    plantar(ferramentas, "ferramenta", 7);
    const spawn = criarSpawn(ambiente(ferramentas));
    expect(spawn("ferramenta", ["--version", "a&b"], { cwd: projeto, inherit: false })).toBe(7);
    expect(readFileSync(join(ferramentas, "ferramenta.args"), "utf8")).toContain("a&b");
    expect(existsSync(join(projeto, "ferramenta.args"))).toBe(false);
  });

  it("sem executável no PATH, não roda o do diretório atual", () => {
    plantar(projeto, "ferramenta");
    const spawn = criarSpawn(ambiente(ferramentas));
    expect(spawn("ferramenta", [], { cwd: projeto, inherit: false })).toBeNull();
    expect(existsSync(join(projeto, "ferramenta.args"))).toBe(false);
  });

  it.runIf(WINDOWS)("argumento perigoso para .cmd não executa e explica o motivo", () => {
    plantar(ferramentas, "ferramenta");
    const erro = vi.spyOn(console, "error").mockImplementation(() => {});
    const spawn = criarSpawn(ambiente(ferramentas));
    expect(spawn("ferramenta", ["%PATH%"], { cwd: projeto, inherit: false })).toBeNull();
    expect(erro).toHaveBeenCalledWith(expect.stringContaining(".exe"));
    expect(existsSync(join(ferramentas, "ferramenta.args"))).toBe(false);
  });
});
