# Modelo business-rules: regras de negócio

**Gerar quando:** há domínio com regras (cálculo, estado, permissão, prazo), não só infraestrutura.

**Levantar no projeto:** entidades, validações, máquinas de estado, testes que descrevem comportamento.

**Perguntar:** quais regras nunca podem quebrar? Qual termo do domínio costuma ser confundido? Onde o código
e o combinado divergem?

**A skill deve exigir:**

- regra documentada com origem (arquivo:linha ou quem confirmou) em `references/regras.md`;
- regra sem confirmação marcada como pergunta em aberto, nunca inventada;
- análise de impacto, casos extremos e exceções antes de alterar;
- critérios de aceite e testes de regressão propostos.

**Não usar quando:** a mudança é só técnica e não muda comportamento.

**Verificação:** testes das regras afetadas passam, e a lista de regras foi atualizada.

**Caso de tarefa:** pedir mudança numa regra real. A resposta cita a regra atual e o impacto antes de editar.

Inspirado em `domain-modeling`, de mattpocock/skills (MIT). Texto próprio.
