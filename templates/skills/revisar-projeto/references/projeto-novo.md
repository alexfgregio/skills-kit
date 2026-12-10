# Roteiro para projeto novo

Não há o que pontuar: monte a base com o usuário. **Uma pergunta por vez**, sempre com a sua resposta
recomendada; leia do repositório o que ele já responde. Se o usuário disser "pode seguir", use as
recomendadas e registre-as como premissas.

## Perguntas

1. O que o projeto faz e para quem?
2. Linguagem, runtime e gerenciador de pacotes?
3. Tipo (biblioteca, CLI, API, interface web) e onde vai rodar ou ser publicado?
4. Público ou privado? Se público, qual licença?
5. Lida com dados pessoais, autenticação, pagamento ou LLM?
6. Onde fica o CI e quem trabalha no repositório?

## Proposta

Mostre uma tabela (arquivo, conteúdo, motivo) e o texto de cada um, no tamanho do projeto:

- `README.md`: o que é, requisitos, instalar, rodar, testar.
- `.gitignore`: o da stack, mais `.env`, saídas de build e `.skills-kit/`.
- Testes: o executor padrão da stack, um primeiro teste e o comando único de verificação (lint, tipos,
  testes).
- CI: um workflow que roda esse mesmo comando em PR, com permissões mínimas e versões fixas.
- `CLAUDE.md` (ou `AGENTS.md`): o que é, layout, comandos de verificação e as regras que o código não mostra.

## Aplicação

Pergunte quais arquivos criar. Crie só os aprovados, sem sobrescrever o que existe (mostre o diff e peça o
sim), sem instalar dependência nem fazer commit sem pedir. Depois rode o comando de verificação, com o ok do
usuário, e relate o resultado. Sem instalar nada, diga que não foi verificado.

Skills próprias só quando houver o que descrever: aí encaminhe para a skill `montar-skills`.
