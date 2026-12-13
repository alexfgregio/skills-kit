# Critérios e modelos de estrutura

## Critérios

1. **Junto o que muda junto.** Agrupe por funcionalidade ou domínio; agrupe por tipo técnico (`controllers/`,
   `services/`) só em projeto pequeno ou quando o framework exige.
2. **Uma direção de dependência.** Entrada (CLI, HTTP, UI) depende do domínio; o domínio não depende da
   entrada. Ida e volta entre pastas indica fronteira no lugar errado.
3. **Nome diz o conteúdo.** `utils`, `helpers` e `common` viram depósito: nomeie pelo assunto.
4. **Raso até doer.** Pasta nova só com mais de um arquivo ou uma fronteira real. Evite mais de 4 níveis.
5. **Interface pequena por pasta.** O que é de fora entra por poucos arquivos; o resto é interno. Arquivo
   que só reexporta (`index`, barril) só na borda de um módulo.
6. **Uma convenção de nomes**, a que já predomina e a linguagem recomenda.
7. **Teste perto do código ou espelhado em `tests/`**, conforme o projeto já faz. Não misture.
8. **Dividir pelo motivo de mudar**, não pelo tamanho: arquivo grande e coeso pode ficar.

## Pontos de partida

Adapte ao que existe; não crie pasta vazia para "o futuro".

**Biblioteca ou CLI (Node/TypeScript)**

```
src/
  index.ts           # entrada
  cli/               # argumentos e saída
  <assunto>/         # regra de cada área, com o teste ao lado
templates/ scripts/ docs/
```

**Pacote Python**

```
src/<pacote>/
  __main__.py
  <assunto>/
tests/               # espelha src/<pacote>
```

**API (backend)**

```
src/
  modulos/<dominio>/   # rota, regra, acesso a dados e testes do domínio
  plataforma/          # banco, fila, autenticação, log, configuração
  main
migrations/            # caminho do framework
```

**Frontend web**

```
src/
  app/ ou pages/       # rotas, na convenção do framework
  features/<nome>/     # componentes, estado e chamadas da funcionalidade
  components/          # só o que é usado por mais de uma feature
  lib/                 # clientes e integrações, por assunto
```

**Monorepo**

```
apps/<app>/          # o que é publicado e roda
packages/<nome>/     # só o que dois ou mais apps usam
```

## Antes de propor, confira

- Cada arquivo atual tem lugar na árvore nova, ou está marcado para ficar onde está.
- Um arquivo novo típico tem um lugar óbvio e único.
- O que o ganho resolve está ligado a uma dor dita pelo usuário. Mudança só estética não entra.
