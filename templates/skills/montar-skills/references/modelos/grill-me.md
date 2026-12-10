# Modelo grill-me: questionamento crítico

**Gerar quando:** quase sempre. Se já houver skill instalada de entrevista, reutilize-a, a menos que o
usuário queira o roteiro do projeto.

**Levantar no projeto:** documentos de requisito, ADRs e decisões que não podem ser rediscutidas.

**Perguntar:** quais decisões costumam voltar para retrabalho? Acionar sozinha ou só quando chamada?

**A skill deve exigir:**

- uma pergunta por vez, com recomendação;
- ler o código antes de perguntar;
- questionar premissas, contradições, casos extremos e se a funcionalidade precisa existir;
- propor a alternativa mais simples;
- não implementar antes de o usuário confirmar o entendimento.

**Não usar quando:** o pedido é claro e reversível.

**Verificação:** resumo das decisões e pendências confirmado.

**Caso de tarefa:** "Quero adicionar cache em tudo." A resposta pergunta e recomenda, sem implementar.

Inspirado em `grilling`, de mattpocock/skills (MIT). Texto próprio.
