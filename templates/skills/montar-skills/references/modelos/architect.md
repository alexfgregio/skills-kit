# Modelo architect: arquitetura

**Gerar quando:** há mais de um módulo, integração externa ou decisão estrutural recorrente.

**Levantar no projeto:** módulos, dependências entre eles, integrações, ADRs existentes.

**Perguntar:** qual crescimento é esperado de fato? Que decisão já está fechada?

**A skill deve exigir:**

- descrever a arquitetura atual antes de propor;
- módulos com interface pequena e muito comportamento por trás;
- ao menos duas alternativas, com custo, risco e benefício, e evolução incremental;
- ADR em `docs/adr/` só para decisão difícil de reverter e com troca real;
- diagrama quando explicar melhor que texto;
- nada de complexidade sem necessidade comprovada.

**Não usar quando:** a mudança cabe dentro de um módulo.

**Verificação:** proposta com riscos e plano de passos, aprovada antes de implementar.

**Caso de tarefa:** "Vamos separar em microsserviços?" A resposta pede a necessidade e compara alternativas.

Inspirado em `codebase-design`, de mattpocock/skills (MIT). Texto próprio.
