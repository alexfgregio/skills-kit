---
name: atualizar-dependencias
description: Faz a triagem dos PRs de atualização de dependências (Dependabot, Renovate) e das atualizações manuais de qualquer projeto. Lista os PRs abertos, agrupa por risco (patch, minor, major e segurança), lê changelog e conflitos de peer dependency, atualiza um grupo por vez com os testes do projeto, reverte o que quebra e relata. Nunca faz merge nem push sem pedido. Use quando o usuário pede "triar os PRs do Dependabot", "atualizar dependências", "atualizar o typescript", "revisar os PRs do Renovate" ou "tem alerta de vulnerabilidade em pacote?".
---

# Atualizar dependências

Triagem e atualização segura de dependências, com o gerenciador que o projeto usa (npm, pnpm, yarn, pip, uv,
cargo, go, Maven, Gradle etc.) e os comandos que o próprio repositório define (README, CLAUDE.md, scripts do
manifesto).

**Regras fixas:** nunca faz `merge`, `push`, fecha PR ou comenta em PR sem pedido explícito. Nunca usa
`--force`, `--legacy-peer-deps` ou flag equivalente para esconder conflito de versão: conflito se resolve
ou se adia, não se força.

## 1. Listar

```bash
gh pr list --state open --json number,title,author,headRefName
```

Filtre os autores `dependabot` e `renovate`; inclua as atualizações manuais em branches locais (`git branch`)
e o relatório de desatualizados do gerenciador (ex.: `npm outdated`, `pip list --outdated`). Sem `gh`,
peça ao usuário a lista ou use só o que está no repositório local.

## 2. Agrupar por risco

| Grupo | Critério | Como tratar |
|---|---|---|
| Segurança | Alerta do `npm audit`, `pip-audit`, `osv-scanner` ou PR marcado como segurança | Primeiro, mesmo que seja major |
| Patch | `1.2.3` → `1.2.4` | Agrupe por ecossistema (ex.: todos os linters) |
| Minor | `1.2.x` → `1.3.0` | Agrupe por família de pacotes |
| Major | `1.x` → `2.0.0` | Um por vez, com leitura de migração |

Pacote de runtime pesa mais que pacote só de desenvolvimento. Ferramenta de build com major nova sempre
passa pela leitura do changelog.

## 3. Ler antes de atualizar

Para cada grupo, leia as notas de versão (releases do GitHub ou `CHANGELOG.md` do pacote) e procure
breaking changes e o intervalo de peer dependency aceito.

**Exemplo real:** um TypeScript major novo fica fora do intervalo que o `typescript-eslint` aceita, e a
instalação falha com erro de peer dependency. A saída certa é atualizar os dois juntos ou adiar o
TypeScript, não forçar a instalação. Confira o intervalo com o comando do gerenciador (ex.:
`npm view typescript-eslint peerDependencies`).

## 4. Atualizar um grupo por vez

Antes de começar, confira com `git status` que a árvore está limpa: reverter um grupo descarta mudanças não
commitadas nesses arquivos. Se não estiver, pare e pergunte.

Para cada grupo, nesta ordem:

1. Crie uma branch local por grupo (ex.: `deps/lint-patch`).
2. Atualize pelo gerenciador, sem flags de força.
3. Rode lint, typecheck, testes e build que o projeto define.
4. Se algo quebrar, reverta só os arquivos desse grupo (`git restore` no manifesto e no lockfile), anote o
   motivo e siga para o próximo grupo.
5. Se passar, faça commit local com a mensagem no padrão do histórico. Não envie nada.

## 5. Relatar

Entregue uma tabela por grupo: pacotes, risco, resultado (aceito ou revertido), motivo e PR relacionado.
Liste as majors pendentes com o que precisa de migração. Depois pergunte o que fazer com cada PR (fechar,
pedir rebase, aprovar, fazer merge). Essa decisão é do usuário.

## 6. Verificação

Antes de dar a triagem por concluída, confira:

- `git status` mostra só os arquivos de dependência e de lockfile esperados;
- os testes do projeto passam no último grupo aceito;
- nenhum comando com `--force` ou `--legacy-peer-deps` foi usado (revise o que você executou);
- nada foi enviado nem fundido. Diga o que não foi verificado, por exemplo quando o CI do PR não roda local.
