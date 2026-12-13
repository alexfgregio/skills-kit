---
name: arquitetar-arquivos
description: Arquiteto de arquivos. Monta a estrutura de pastas e arquivos do projeto e conduz a refatoração até ela, com plano de movimentos, correção das referências e testes. Use quando o usuário pede "organizar as pastas", "montar a estrutura de arquivos", "reestruturar o projeto", "onde coloco este arquivo?", "refatorar a estrutura de pastas" ou "dividir este arquivo grande".
---

# Arquitetar arquivos

## Regras

- Nada é movido, renomeado, criado ou dividido sem o usuário aprovar a estrutura e o plano.
- Só muda onde o código mora. Comportamento, API pública e regras de negócio ficam iguais; bug encontrado
  no caminho é anotado, não corrigido junto.
- A convenção do framework e a da linguagem vêm antes de qualquer preferência de organização.
- Caminho que é contrato (rota por arquivo, ponto de entrada, caminho publicado no pacote, migração, URL)
  só muda se o usuário aceitar a quebra.

## 1. Mapear

```bash
python <pasta-desta-skill>/scripts/estrutura.py mapear <raiz-do-projeto>
```

Os sinais do mapa são pistas: abra os arquivos antes de concluir. Identifique o tipo de projeto, o
framework, os pontos de entrada, os comandos de teste, lint e build, e o `docs/estrutura.md`, se houver.

## 2. Entrevistar

Uma pergunta por vez, cada uma com a resposta sugerida a partir do código:

- O que dói hoje (achar arquivo, conflito de merge, acoplamento, arquivo gigante)?
- Como o projeto deve crescer: novas funcionalidades, outro app, pacote publicado?
- Que pastas ou caminhos não podem mudar?

## 3. Montar a estrutura

Siga `references/estrutura.md`. Apresente:

1. A árvore proposta, com uma linha dizendo o que vai em cada pasta.
2. As regras: convenção de nomes, o que pode depender de quê e onde entra um arquivo novo.
3. Uma alternativa viável e por que ela perdeu.

Após o aval, grave a árvore e as regras em `docs/estrutura.md`. Se o pedido era só a estrutura, ou onde
colocar um arquivo, responda e pare aqui.

## 4. Planejar

Escreva o plano em `.skills-kit/estrutura/plano.toml`, em etapas pequenas (uma área por vez):

```toml
[[mover]]
de = "src/utils.ts"   # arquivo ou pasta
para = "src/texto/formatar.ts"
```

Liste à parte o que o script não faz: arquivos a dividir ou juntar.

```bash
python <pasta-desta-skill>/scripts/estrutura.py conferir <plano> <raiz-do-projeto>
python <pasta-desta-skill>/scripts/estrutura.py mover <plano> <raiz-do-projeto>
```

Mostre os movimentos e quantas referências mudam, e peça o aval da etapa.

## 5. Refatorar

1. Exija árvore limpa (de preferência num branch próprio) e rode os testes: anote o resultado de partida.
   Sem teste que cubra a área, avise e combine como conferir antes de mover.
2. Rode `mover` com `--aplicar`. Ele usa `git mv`, que preserva o histórico.
3. Rode `conferir` e corrija cada referência, até não sobrar nenhuma. Caso apontado por engano (texto que
   só parece caminho) fica como está, e você o cita.
4. Procure o que o script não vê: aliases de import (`@/…`), caminhos montados em tempo de execução, imports
   dinâmicos, globs e exclusões em configuração, CI, Dockerfile e os nomes dos módulos movidos.
5. Divisão de arquivo: um por vez, movendo blocos inteiros sem reescrevê-los, e atualizando quem importa.

## 6. Verificar

Rode teste, typecheck, lint e build do projeto e compare com o resultado de partida. Falha nova: corrija a
referência ou desfaça a etapa. Confira `git diff -M --stat`: arquivo movido deve aparecer como renomeado.
Informe o que foi movido, corrigido e não verificado. Commit só com pedido; depois, a próxima etapa.
