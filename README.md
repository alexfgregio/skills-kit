# skills-kit

**Monta as skills do seu projeto, avalia se funcionam e audita a segurança (OWASP), em qualquer projeto, com um comando.**

[![ci](https://github.com/alexfgregio/skills-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/alexfgregio/skills-kit/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/@alexfgregio/skills-kit)](https://www.npmjs.com/package/@alexfgregio/skills-kit)
[![licença](https://img.shields.io/badge/licen%C3%A7a-Apache--2.0-blue)](LICENSE)

```bash
npx @alexfgregio/skills-kit init
```

O `init` pergunta o que instalar e para qual agente, e copia as skills para o seu repositório. Elas ficam
autocontidas, sem dependência em tempo de execução além do Python 3.11+.

| Skill | O que faz | Peça ao seu agente |
|---|---|---|
| **montar-skills** | Lê o projeto, faz uma entrevista crítica (uma pergunta por vez) e escreve as skills próprias dele a partir dos modelos escolhidos. Cria ou atualiza o `AGENTS.md`/`CLAUDE.md` com a lista. Nada é gravado sem aprovação. | "monte as skills deste projeto" |
| **avaliar-skills** | Mede cada skill do projeto: estrutura, referências quebradas, se o gatilho certo dispara, se a tarefa sai correta, tamanho e custo. Gera relatório e **propõe correções validadas** com os mesmos casos. | "avalie as skills", "a skill X não está sendo usada" |
| **auditoria-seguranca** | Entrevista sobre o modelo de ameaças e roda os scanners de mercado (Semgrep, Bandit, Gitleaks, Trivy, OSV-Scanner, npm/pnpm audit, Hadolint) mais 34 regras próprias. Faz a triagem dos falsos positivos, revisa à mão o que ferramenta não pega e entrega **nota A–F, lista de vulnerabilidades e correção proposta** para cada uma. | "auditoria de segurança", "o projeto está seguro?" |

O `init` também cria dois workflows do GitHub Actions: avaliação semanal das skills e varredura de
segurança em todo PR. Cria ainda a configuração `.claude/skills-kit.toml` e põe `.skills-kit/` no `.gitignore`.

Também dá para instalar como dependência de desenvolvimento: `npm i -D @alexfgregio/skills-kit` e depois
`npx skills-kit init`.

## Escolher o que instalar

No terminal, o `init` mostra o menu. Fora dele (CI, scripts), instala tudo ou o que vier em `--skills`:

```bash
skills-kit listar
skills-kit init --skills grill-me,git,devops          # montar-skills com só esses modelos
skills-kit init --skills auditoria-seguranca          # só a auditoria
skills-kit init --skills todas --agente todos         # Claude Code e Codex
```

Os modelos disponíveis são `grill-me`, `business-rules`, `architect`, `tech-specialist`, `frontend-design`,
`refactor`, `devops` e `git`. Para acrescentar um depois, rode o `init --skills <nome>` de novo; o `update`
renova só o que já está instalado.

`--agente claude` (padrão) usa `.claude/skills/`; `agents` usa `.agents/skills/`, lida pelo Codex e outros;
`todos` usa as duas. A avaliação com o modelo (`eval completo` e `casos`) depende do `claude` e das skills em
`.claude/skills/`; em `.agents/skills/` vale a análise estática.

## Requisitos

- Node.js 20+ (só para a CLI) e **Python 3.11+**. Com o [uv](https://docs.astral.sh/uv/) instalado, o Python
  é baixado automaticamente.
- `git`.
- [Claude Code](https://docs.claude.com/claude-code) (`claude`) para a avaliação com o modelo. A análise
  estática e a varredura de segurança não precisam dele.
- Opcional, para mais cobertura de segurança: `semgrep`, `gitleaks`, `trivy`, `osv-scanner`, `hadolint`.
  O `skills-kit doctor` mostra o que falta.

## Comandos

```bash
skills-kit init [pasta] [--skills a,b | --so montar|eval|seguranca] [--agente claude|agents|todos]
                [--sem-ci] [--forcar]
skills-kit listar                       # skills e modelos disponíveis
skills-kit update                       # atualiza scripts e referências (mantém SKILL.md e evals.toml)
skills-kit doctor                       # Python, claude, git e scanners

skills-kit eval                         # análise estática das skills (grátis, rápida; use no CI)
skills-kit eval casos                   # escreve evals.toml para as skills sem casos (usa o claude)
skills-kit eval completo --propor       # casos com o modelo + propostas de correção validadas
skills-kit eval completo --aplicar      # grava no SKILL.md só as propostas recomendadas

skills-kit seguranca                    # varredura OWASP com o que estiver instalado
skills-kit seguranca --falhar-em alta   # para o CI: sai com 1 se houver achado alto/crítico
```

Sem instalação global: `npx @alexfgregio/skills-kit <comando>`.

## Como a avaliação das skills funciona

1. **Estático** (sem custo): frontmatter válido; skills, subagentes, alvos do `make` e scripts do
   `package.json` citados existem; símbolos de código citados ainda existem; descrição diz "use quando";
   há passo de verificação; tamanho; frases copiadas do `CLAUDE.md`/regras; gatilhos disputados entre
   skills. Placar = 100 − 25×erro − 6×aviso.
2. **Casos** (`evals.toml` ao lado de cada `SKILL.md`): `[[gatilho]]` testa se o Claude Code escolhe a skill
   certa para um pedido real, e `[[tarefa]]` confere com regex se a resposta segue o procedimento.
   A skill entrevista você para escrever os casos, ou o `eval casos` gera um rascunho.
3. **Propostas**: para cada skill fora do alvo, um modelo reescreve o `SKILL.md`, que é medido de novo
   com os mesmos casos. A proposta só é **recomendada** se nenhum caso piorou e o placar, a nota ou o
   tamanho melhorou.
4. **Relatório** em `.skills-kit/relatorios/<data>/`: `relatorio.md` (resumo, prioridades, diffs),
   `resultados.json` e `propostas/`.

```toml
# .claude/skills/minha-skill/evals.toml
[[gatilho]]
pedido = "Sobe a versão nova para produção."
espera = true

[[gatilho]]
pedido = "Roda os testes."
espera = false

[[tarefa]]
id = "deploy-padrao"
pedido = "Como faço o deploy da API?"
deve_conter = ['make deploy', 'migra', 'healthcheck']
nao_deve_conter = ['--force']
```

## Como a auditoria de segurança funciona

1. **Entrevista**: exposição, usuários e papéis, dados sensíveis, autenticação, integrações, LLM e
   conformidade. São perguntas uma a uma, cada uma com resposta sugerida a partir do código.
2. **Varredura** com os scanners presentes, mais regras próprias para segredos, SQL/shell/eval,
   desserialização, TLS, hash fraco, JWT, CORS, debug, cookies, SSRF, path traversal, Docker, GitHub
   Actions e LLM (injeção de prompt, saída executada). Cada achado é mapeado para o **OWASP Top 10:2025**,
   o **OWASP LLM Top 10** e o CWE.
3. **Triagem** dos falsos positivos e **revisão manual** de A01, A06, A07, A09 e A10, onde ferramentas
   são fracas.
4. **Relatório** com nota, modelo de ameaças, cobertura, vulnerabilidades (`SEG-NN`) com correção e teste,
   e plano de ação.

Para silenciar um achado já triado, ponha na linha `# nosec`, `# nosemgrep`, `# noqa: S…` ou
`seguranca:ignorar`, com o motivo.

## Configuração (`.claude/skills-kit.toml`)

| Chave | Padrão | Para quê |
|---|---|---|
| `pasta_skills` | `.claude/skills` | onde ficam as skills |
| `prefixo` | detectado | citações `prefixo-*` precisam existir |
| `ignorar` | `[]` | skills fora da avaliação (ex.: de terceiros) |
| `regras` | `CLAUDE.md`, `AGENTS.md`, `.claude/rules/*.md` | texto que o agente já recebe (não repetir) |
| `limite_linhas` / `limite_palavras` | 80 / 900 | alvo de tamanho |
| `alvo_placar` | 90 | abaixo disso, a skill recebe proposta |
| `modelo` / `modelo_proposta` | `sonnet` / `opus` | modelos do `claude -p` |
| `pasta_relatorios` | `.skills-kit/relatorios` | saída |

## Custo

A análise estática e a varredura são locais e gratuitas. A avaliação com o modelo usa o seu Claude Code:
numa base de 11 skills, a primeira rodada completa com propostas custou cerca de **US$ 3**. Cada chamada tem
teto de orçamento (`--max-budget-usd`) e só usa ferramentas de leitura.

## Segurança e privacidade

- O kit **não envia nada** a servidores próprios. Os scanners rodam localmente, e a avaliação com o modelo
  usa o seu `claude` com as suas credenciais.
- As chamadas ao modelo só têm ferramentas de leitura (`Read`, `Grep`, `Glob`) e nunca editam arquivos.
  Só o `--aplicar` grava, e só as propostas recomendadas.
- Os segredos encontrados aparecem mascarados nos relatórios.
- O pacote é publicado com [proveniência do npm](https://docs.npmjs.com/generating-provenance-statements),
  e as actions dos workflows são fixadas por SHA.
- Para reportar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Contribuir

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Licença [Apache-2.0](LICENSE).
