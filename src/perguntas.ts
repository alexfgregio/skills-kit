import { interpretarSelecao, listagem } from "./catalogo.js";

export type Perguntar = (pergunta: string) => Promise<string>;

const AGENTES: Record<string, string> = { "": "claude", "1": "claude", "2": "agents", "3": "todos" };

const temOpcao = (args: string[], nome: string) => args.some((a) => a === nome || a.startsWith(`${nome}=`));

/**
 * No ``init`` sem ``--skills``/``--so``, pergunta o que instalar e para qual agente, e devolve os argumentos
 * completados. Os demais comandos passam sem mudança.
 */
export async function completarInit(
  args: string[],
  perguntar: Perguntar,
  out: (m: string) => void,
): Promise<string[]> {
  if (args[0] !== "init" || temOpcao(args, "--skills") || temOpcao(args, "--so")) return args;
  const completos = [...args];

  for (const linha of listagem()) out(linha);
  for (;;) {
    const resposta = (await perguntar("\nQuais instalar? Números ou nomes (Enter = todas): ")).trim();
    const escolha = resposta || "todas";
    const selecao = interpretarSelecao(escolha);
    if (typeof selecao !== "string") {
      completos.push("--skills", escolha);
      break;
    }
    out(selecao);
  }

  if (!temOpcao(args, "--agente")) {
    out("\nAgente: 1) Claude Code  2) Codex e outros (.agents/skills)  3) os dois");
    for (;;) {
      const agente = AGENTES[(await perguntar("Qual? (Enter = 1): ")).trim()];
      if (agente) {
        // "claude" é o padrão e respeita a pasta já configurada.
        if (agente !== "claude") completos.push("--agente", agente);
        break;
      }
      out("Responda 1, 2 ou 3.");
    }
  }
  return completos;
}
