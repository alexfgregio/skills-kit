---
name: avaliar-skills
description: Avalia as skills do Claude Code deste projeto (estrutura, referências quebradas, acerto do gatilho, resultado das tarefas, tamanho e custo), gera relatório e propõe correções validadas para deixá-las mais assertivas, simples e eficientes. Use quando o usuário pede "avaliar as skills", "eval das skills", "melhorar/otimizar as skills", "a skill X não está sendo usada", "por que a skill errou" ou quer criar casos de teste para uma skill.
---

# Avaliar e melhorar as skills

Os scripts ficam em `scripts/` desta skill; rode-os da raiz do repositório. Configuração em
`.claude/skills-kit.toml` (pasta das skills, prefixo, limites, modelos). Python 3.11+.

## 1. Estático (grátis, sempre primeiro)

```bash
python .claude/skills/avaliar-skills/scripts/avaliar.py estatico
```

Erros (frontmatter, skill/subagente/`make`/script citado que não existe) precisam de correção: conserte
direto no `SKILL.md`. Avisos entram no placar (alvo ≥ 90).

## 2. Casos de avaliação

Cada skill tem um `evals.toml` ao lado do `SKILL.md`: `[[gatilho]]` (pedido + `espera`) e `[[tarefa]]`
(pedido + regex `deve_conter`/`nao_deve_conter`). Para as que não têm, **entreviste o usuário** com
`references/entrevista.md` (uma pergunta por vez, sempre com a sua resposta recomendada) e escreva o
`evals.toml` com as respostas. Se ele preferir não ser entrevistado, gere um rascunho com o modelo:

```bash
python .claude/skills/avaliar-skills/scripts/avaliar.py casos [--skills nome]
```

Revise o que foi gerado: asserção que só confere palavra genérica não mede nada; prefira caminhos,
comandos e nomes reais que o procedimento certo precisa citar.

## 3. Com o modelo (custa tokens: avise o usuário antes)

```bash
python .claude/skills/avaliar-skills/scripts/avaliar.py completo --propor [--skills a b]
```

Para cada skill fora do alvo, um modelo escreve uma versão melhor e ela é medida com os mesmos casos (se o
frontmatter mudou, os de gatilho rodam numa cópia temporária do projeto). Só é **recomendada** se nenhum caso
piorou e algo melhorou. **Revisão manual** ou **inconclusiva** (não deu para medir ou houve erro de execução)
não são aplicadas. `--aplicar` grava as recomendadas no `SKILL.md`.

## 4. Relatório e decisão

Leia `relatorio.md` na pasta impressa no fim. Para o usuário, resuma: placar médio, acerto de gatilho,
nota das tarefas, custo, as 3 prioridades e o veredito de cada proposta. Antes de aplicar uma proposta,
mostre o diff e faça as perguntas do fim de `references/entrevista.md`; nunca aplique sem o aval dele. Falha que vem do caso (regex errada, pedido ambíguo), não da skill: corrija o `evals.toml`.

## 5. Verificação

Depois de mudar uma skill, rode de novo o estático e o `completo --skills <nome>` e confira que a nota
não caiu.
