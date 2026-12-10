# Modelo refactor: refatoração e simplificação

**Gerar quando:** há código para manter. Se o agente já tem um comando de simplificação, a skill só acrescenta
as regras do projeto.

**Levantar no projeto:** funções longas, duplicação, código morto, cobertura de testes.

**Perguntar:** que trechos são frágeis ou não podem mudar de assinatura?

**A skill deve exigir:**

- testes antes e depois; sem teste, escrever o de caracterização primeiro;
- comportamento, API pública e regras de negócio preservados;
- passos pequenos, um tipo de mudança por vez;
- abstração só com uso real; legibilidade vale mais que menos linhas;
- código morto só sai depois de procurar referências, inclusive dinâmicas.

**Não usar quando:** a tarefa muda comportamento (é funcionalidade ou correção).

**Verificação:** mesmos testes passando e diff sem mudança de comportamento.

**Caso de tarefa:** "Simplifique o arquivo Y." A resposta roda os testes antes de editar.

Inspirado em `code-simplification`, de addyosmani/agent-skills (MIT). Texto próprio.
