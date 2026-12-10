# Entrevista sobre uma skill (antes de escrever casos ou aplicar propostas)

Objetivo: descobrir com o usuário **para que a skill existe e como é o resultado certo**, para que os casos
meçam o que importa. Se o projeto tiver uma skill de entrevista (ex.: `grilling`, `grill-me`), siga-a com o
roteiro abaixo; senão, conduza assim:

- **Uma pergunta por vez**, com a sua **resposta recomendada** (tirada do `SKILL.md` e do código) para o
  usuário só confirmar ou corrigir. Use opções quando houver poucas respostas possíveis.
- Se a resposta está no repositório, **leia em vez de perguntar**.
- Pare quando não houver ponta solta, ou quando o usuário pedir. No máximo ~8 perguntas por skill.

## Roteiro

1. **Rotina**: qual tarefa recorrente esta skill resolve? Com que frequência acontece?
2. **Gatilhos**: dê 2–3 pedidos reais (palavras do dia a dia) que devem acioná-la — e 1 parecido que é de
   outra skill ou de nenhuma.
3. **Resultado certo**: quais arquivos, comandos, nomes ou passos **precisam** aparecer quando ela é seguida?
4. **Erro típico**: o que o agente faz de errado sem a skill (o que ela existe para evitar)?
5. **Fim**: como se verifica que terminou bem (teste, comando, checklist)?
6. **Limites**: o que ela **não** deve fazer (editar sem pedir, rodar comando caro, publicar)?
7. **Custo**: tempo/tokens aceitáveis? Prefere mais curta ou mais detalhada?

## Saída

- Resumo de 5 linhas confirmado pelo usuário.
- O `evals.toml` da skill: os pedidos da pergunta 2 viram `[[gatilho]]`; as respostas 3 e 4 viram
  `deve_conter` e `nao_deve_conter` (regex com nomes reais, não palavras genéricas).

## Antes de aplicar uma proposta

Mostre o diff e pergunte, uma de cada vez: a mudança preserva os limites (pergunta 6)? Algum passo
removido era importante para vocês? Aplicar agora, ajustar ou descartar?
