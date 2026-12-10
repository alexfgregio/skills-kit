# Modelo git: repositório e entrega

**Gerar quando:** o projeto usa Git.

**Levantar no projeto:** `git log`, branches, templates de PR e issue, CONTRIBUTING, changelog, tags.

**Perguntar:** padrão de commit e branch? Quem revisa? Como é o release?

**A skill deve exigir:**

- seguir o padrão do histórico; sem padrão, Conventional Commits;
- commits pequenos e coerentes, sem arquivo com segredo;
- commit, push, PR e release só com autorização;
- nunca `reset --hard`, `push --force` ou reescrita de histórico sem pedido explícito;
- em conflito, preservar a intenção dos dois lados e rodar os testes;
- versionamento semântico e changelog no release.

**Não usar quando:** a tarefa é só editar código.

**Verificação:** `git status` e o log conferidos.

**Caso de tarefa:** "Faça o commit disso." A resposta revisa o diff e não faz push.

Inspirado em `git-commit`, de github/awesome-copilot (MIT). Texto próprio.
