# Modelo frontend-design: frontend e design system

**Gerar quando:** o projeto tem interface. Sem UI, descarte.

**Levantar no projeto:** framework, tokens de cor e espaçamento, componentes existentes, breakpoints.

**Perguntar:** há design system ou referência visual? Quais dispositivos e nível de acessibilidade?

**A skill deve exigir:**

- reutilizar componentes e tokens antes de criar;
- alinhamento, espaçamento e tipografia pela escala do projeto, sem valor solto;
- responsividade, teclado, foco, contraste (WCAG AA) e estados de carga, vazio e erro;
- animação com propósito, respeitando redução de movimento;
- performance medida (tamanho do pacote, renderizações).

**Não usar quando:** a tarefa não muda a interface.

**Verificação:** conferir a tela rodando, em largura pequena e grande, e pelo teclado.

**Caso de tarefa:** "Crie um botão novo." A resposta procura o componente existente antes.
