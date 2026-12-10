# Checklist: o que o script não julga

## Instruções (CLAUDE.md, AGENTS.md, regras, imports)

- Cita comando, pasta ou ferramenta que não existe mais?
- Duas regras se contradizem (global x projeto, arquivo x import)?
- Há frase que o agente cumpriria sem ela ("escreva código limpo")? Candidata a sair.
- Procedimento longo que só vale às vezes? Vira skill ou documento lido sob demanda.
- Regra que precisa acontecer sempre ("rode X depois de editar") está só em prosa? Proponha um hook.
- AGENTS.md e CLAUDE.md repetem conteúdo? Um deve importar o outro (`@AGENTS.md`).

## Settings, permissões e hooks

- Regra em `allow` com caminho ou comando de uma vez só (sobra de "sempre permitir")?
- Regra no `settings.local.json` que deveria valer para o time, ou o contrário?
- Hook aponta para script que existe? Faz rede ou escreve fora do projeto?
- `settings.local.json` e `CLAUDE.local.md` estão fora do Git?

## MCP, plugins, skills, subagentes e comandos

- Servidor, plugin ou skill sem uso recente? Pergunte antes de propor a remoção.
- Servidor de origem desconhecida, ou instalado por `npx`/`uvx` sem versão fixa?
- Descrições de skills vagas ou sobrepostas? A avaliação em detalhe é da skill `avaliar-skills`.
- Comando que virou skill (os dois fazem a mesma coisa)?

## Memória

- Fato vencido, resolvido ou que contradiz o código?
- Memória que repete o CLAUDE.md?
- Dado pessoal ou credencial que não deveria estar guardado?

## Falsos positivos comuns

- Segredo de exemplo, de teste ou nome de variável sem valor.
- Skill igual em `.claude/skills` e `.agents/skills`: esperado quando o projeto usa os dois agentes.
- Caminho absoluto de ferramenta instalada na máquina no settings global.
- Memória citada no índice só pelo nome, sem link.
