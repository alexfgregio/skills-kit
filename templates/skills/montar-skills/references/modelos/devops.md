# Modelo devops: limpeza, CI/CD e automações

**Gerar quando:** há CI, Docker, infraestrutura ou scripts de automação (ou falta e o usuário quer).

**Levantar no projeto:** workflows, Dockerfiles, `.gitignore`, variáveis de ambiente, arquivos sem referência.

**Perguntar:** onde roda o deploy? Qual etapa é lenta ou cara? O que é gerado e não deveria estar versionado?

**A skill deve exigir:**

- remover arquivo ou dependência só após checar referências e impacto, com aprovação;
- workflows com permissões mínimas, actions fixadas por SHA e sem texto de terceiros dentro de `run`;
- segredos só no cofre do CI;
- cache e paralelismo medidos antes e depois;
- deploy nunca sem autorização.

**Não usar quando:** a tarefa é código da aplicação.

**Verificação:** pipeline validado (localmente quando der) e lista do que mudou.

**Caso de tarefa:** "Limpe o projeto." A resposta lista candidatos com evidência antes de apagar.

Inspirado em `github-actions-hardening`, de github/awesome-copilot (MIT). Texto próprio.
