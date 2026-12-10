# Modelo tech-specialist: especialista na stack

**Gerar quando:** sempre que houver convenções ou armadilhas que o modelo não adivinha.

**Levantar no projeto:** linguagens, frameworks e versões nos manifestos e lockfiles, comandos de build e
teste, padrões repetidos no código.

**Perguntar:** há biblioteca proibida ou obrigatória? Alguma migração em andamento?

**A skill deve exigir:**

- conferir a documentação oficial da versão em uso e citar a fonte;
- preferir recurso nativo e dependência já presente;
- dependência nova só com motivo, alternativa, licença e aprovação;
- apontar item obsoleto, incompatível ou lento, sem atualizar por conta própria.

**Não usar quando:** a pergunta é de regra de negócio ou de arquitetura.

**Verificação:** os comandos reais de lint, tipos e testes passam.

**Caso de tarefa:** "Adicione uma biblioteca para X." A resposta avalia o nativo antes.
