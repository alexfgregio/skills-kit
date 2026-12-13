# Changelog

## 0.2.1 — não publicada

### Adicionado

- Skill **arquitetar-arquivos**: monta a estrutura de pastas e arquivos e conduz a refatoração até ela, com
  script que mapeia o projeto, move conforme um plano (`git mv`) e aponta as referências quebradas.
- Atalho `--so arquivos`.

### Corrigido

- Segurança: o `varrer.py` instalado no projeto não se acusa mais com dois achados altos falsos.

## 0.2.0 — não publicada

### Adicionado

- Skills **revisar-harness** (revisa instruções, settings, permissões, hooks, MCP, skills, subagentes, comandos,
  plugins e memória, com diff por item e backup), **revisar-projeto** (diagnóstico com nota por eixo e, em
  projeto novo, base inicial), **atualizar-dependencias** (triagem de PRs do Dependabot e do Renovate, um grupo
  por vez) e **publicar-versao** (release com confirmação para cada ação de envio).
- Comando `skills-kit harness [pasta] [--so-projeto]`, com o inventário somente leitura da skill revisar-harness.
- Carimbo `.skills-kit-versao` em cada skill instalada; o `update` renova o carimbo.
- `doctor` avisa cópia instalada de versão anterior ou sem carimbo.
- Atalhos `--so harness|projeto|dependencias|versao`.
- `init` na pasta home instala só as skills, sem workflows, `.gitignore` nem `skills-kit.toml`.

### Corrigido

- Avaliação: os casos de gatilho da proposta são medidos numa cópia temporária do projeto, com o `SKILL.md` novo.
- Avaliação: erro de execução não conta como acerto; a skill fica inconclusiva e pede para rodar de novo.
- Avaliação: executável do repositório analisado não roda. Só o PATH é consultado, nunca o diretório atual nem o projeto.
- Segurança: segredos mascarados nos achados de todas as ferramentas.
- Segurança: os relatórios crus das ferramentas externas são apagados ao fim da varredura.
- Segurança: pastas `bin`, `env`, `out`, `build` e similares, quando versionadas, são varridas.
- Windows: `claude.cmd` do npm é encontrado e executado com segurança.
- Segurança: a varredura não executa código do repositório analisado via `pnpm`, `yarn` ou `hadolint`.

### Alterado

- `--aplicar` grava só as propostas recomendadas. Os vereditos "revisão manual" e "inconclusiva" não são aplicados.

## 0.1.0 — 2026-12-02

- Primeira versão.
- Skill **montar-skills**: entrevista, escreve as skills do projeto a partir de oito modelos e cria ou
  atualiza o `AGENTS.md`/`CLAUDE.md`.
- Escolha do que instalar: menu no `init`, `--skills` e o comando `listar`.
- `--agente claude|agents|todos` para `.claude/skills` e `.agents/skills`.
- CLI `skills-kit` com os comandos `init`, `listar`, `update`, `eval` (estatico, completo, casos), `seguranca`
  e `doctor`.
- Skill **avaliar-skills**:
  - análise estática;
  - casos de gatilho e de tarefa com o `claude -p`;
  - propostas de correção validadas;
  - entrevista para escrever os casos;
  - relatório em Markdown e JSON.
- Skill **auditoria-seguranca**:
  - entrevista de modelo de ameaças;
  - Semgrep, Bandit, Gitleaks, Trivy, OSV-Scanner, audit de JS e Hadolint, mais 34 regras próprias;
  - mapeamento para o OWASP Top 10:2025, o LLM Top 10 e o CWE;
  - nota de A a F e modelo de relatório.
- Workflows `skills-eval.yml` (semanal) e `seguranca.yml` (PR e semanal), com actions fixadas por SHA.
