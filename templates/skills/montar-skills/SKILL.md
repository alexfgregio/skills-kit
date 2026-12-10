---
name: montar-skills
description: Entrevista o usuário e monta as skills próprias deste projeto a partir dos modelos instalados (stack, domínio, arquitetura, Git, DevOps, frontend, refatoração e grill me), e cria ou atualiza o AGENTS.md ou CLAUDE.md que as lista. Use quando o usuário pede "monte as skills do projeto", "crie o pack de skills", "configurar as skills deste repositório" ou "iniciar o AGENTS.md".
---

# Montar as skills do projeto

Você escreve skills curtas e específicas para **este** repositório. Os modelos ficam em
`references/modelos/`, e só os presentes ali foram escolhidos pelo usuário.

## Regras

- Nada é criado, alterado ou removido antes da aprovação do passo 4.
- Nunca sobrescreva skill ou arquivo existente sem mostrar o diff e receber um sim.
- Nunca invente regra de negócio: sem confirmação, ela vira pergunta em aberto.
- Não copie segredos para skills ou instruções. Não instale dependência nem execute script de terceiros.
- Sem commit nem push.

## 1. Discovery

Leia o README, os manifestos, as instruções existentes (`AGENTS.md`, `CLAUDE.md`), o CI e os pontos de
entrada. Anote nome do projeto (manifesto ou pasta), stack, comandos de verificação, domínio e skills já
instaladas no projeto, no usuário e em plugins. Skill que já cobre o assunto é reutilizada, não duplicada.

## 2. Grill me

Siga `references/entrevista.md`: **uma pergunta por vez**, com a sua resposta recomendada, usando as
perguntas interativas do agente quando houver. O que o código responde, leia em vez de perguntar.

## 3. Proposta

Leia cada modelo e mostre uma tabela: skill, ação (criar, adaptar, reutilizar ou descartar), motivo e
quando é acionada. Descarte o que não se aplica (ex.: frontend em projeto sem interface). Pesquisar skills
externas é opcional e depende de pedido: cite fonte e licença e leia o conteúdo antes de sugerir.

## 4. Aprovação

Pergunte quais skills gerar e se o arquivo de instruções pode ser escrito. Espere a resposta.

## 5. Gerar

Para cada aprovada, crie `<projeto>-<modelo>/SKILL.md` em kebab-case, na mesma pasta de skills desta:

- frontmatter com `name` igual à pasta e `description` que diz o que faz e "Use quando…", sem repetir
  gatilho de outra skill;
- objetivo, quando não usar, fluxo, restrições, verificação final e formato da resposta, com um exemplo;
- caminhos e comandos reais do projeto; até 80 linhas e 900 palavras (detalhe vai para `references/`);
- um `evals.toml` ao lado, com `[[gatilho]]` positivo e negativo e uma `[[tarefa]]`.

Se existirem `.claude/skills` e `.agents/skills` com esta skill, grave o mesmo conteúdo nas duas.

## 6. Instruções do projeto

Siga `references/instrucoes.md` para escrever o bloco que lista as skills próprias. Em
`.claude/skills-kit.toml`, se existir, ajuste `prefixo` para `<projeto>-`.

## 7. Verificação

Rode `npx @alexfgregio/skills-kit eval` e corrija os erros e avisos das skills novas. Confira que os
comandos citados existem. Responda com as skills criadas, o que foi descartado e as perguntas em aberto.
Ofereça `skills-kit eval completo`, avisando que usa o modelo e custa tokens.
