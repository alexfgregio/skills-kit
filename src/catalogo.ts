/** O que o ``init`` sabe instalar: as skills do kit e os modelos que o ``montar-skills`` usa. */
export const SKILLS = [
  "montar-skills",
  "avaliar-skills",
  "auditoria-seguranca",
  "revisar-harness",
  "revisar-projeto",
  "atualizar-dependencias",
  "publicar-versao",
  "arquitetar-arquivos",
] as const;
export type NomeSkill = (typeof SKILLS)[number];

/** Um modelo por especialidade, em ``montar-skills/references/modelos/<nome>.md``. */
export const MODELOS = [
  "grill-me",
  "business-rules",
  "architect",
  "tech-specialist",
  "frontend-design",
  "refactor",
  "devops",
  "git",
] as const;
export type NomeModelo = (typeof MODELOS)[number];

export const DESCRICOES: Record<NomeSkill | NomeModelo, string> = {
  "montar-skills": "entrevista e monta as skills do projeto (AGENTS.md/CLAUDE.md)",
  "avaliar-skills": "mede as skills e propõe correções",
  "auditoria-seguranca": "auditoria de segurança OWASP",
  "revisar-harness": "limpa e ajusta a configuração do Claude Code",
  "revisar-projeto": "diagnóstico geral do repositório, com nota e plano",
  "atualizar-dependencias": "triagem de PRs e atualização de dependências",
  "publicar-versao": "prepara a release: versão, changelog e tag",
  "arquitetar-arquivos": "monta a estrutura de pastas e ajuda a refatorar até ela",
  "grill-me": "questiona requisitos e decisões, uma pergunta por vez",
  "business-rules": "regras de negócio, casos extremos e regressão",
  architect: "arquitetura, módulos e ADRs",
  "tech-specialist": "stack do projeto, documentação oficial e dependências",
  "frontend-design": "UI, design system e acessibilidade",
  refactor: "simplificação sem mudar comportamento",
  devops: "limpeza, CI/CD e automações",
  git: "commits, branches, PRs e releases",
};

/** Ordem de exibição e numeração do menu. */
export const CATALOGO: (NomeSkill | NomeModelo)[] = [...SKILLS, ...MODELOS];

export interface Selecao {
  skills: NomeSkill[];
  /** ``undefined``: todos os modelos (no ``update``, só os já instalados). */
  modelos?: NomeModelo[];
}

const ehSkill = (nome: string): nome is NomeSkill => (SKILLS as readonly string[]).includes(nome);
const ehModelo = (nome: string): nome is NomeModelo => (MODELOS as readonly string[]).includes(nome);

/**
 * Interpreta ``a,b c`` (nomes ou números do catálogo; ``todas`` = tudo). Escolher um modelo inclui o
 * ``montar-skills``. Devolve o texto do erro se houver item desconhecido ou a lista vier vazia.
 */
export function interpretarSelecao(texto: string): Selecao | string {
  const itens = texto.split(/[\s,]+/).filter(Boolean);
  const skills = new Set<NomeSkill>();
  const modelos = new Set<NomeModelo>();
  for (const item of itens) {
    if (item === "todas") return { skills: [...SKILLS] };
    const nome = /^\d+$/.test(item) ? (CATALOGO[Number(item) - 1] ?? item) : item;
    if (ehSkill(nome)) skills.add(nome);
    else if (ehModelo(nome)) modelos.add(nome);
    else return `skill desconhecida: "${item}" (veja "skills-kit listar").`;
  }
  if (modelos.size) skills.add("montar-skills");
  if (!skills.size) return "nenhuma skill escolhida.";
  return { skills: SKILLS.filter((s) => skills.has(s)), modelos: modelos.size ? [...modelos] : undefined };
}

export function listagem(): string[] {
  const largura = Math.max(...CATALOGO.map((nome) => nome.length));
  return CATALOGO.map((nome, i) => {
    const grupo = i === 0 ? "Skills do kit:\n" : i === SKILLS.length ? "Modelos para o montar-skills:\n" : "";
    return `${grupo}  ${String(i + 1).padStart(2)}. ${nome.padEnd(largura)} ${DESCRICOES[nome]}`;
  });
}
