# Changelog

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
