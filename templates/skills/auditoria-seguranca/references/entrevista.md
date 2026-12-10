# Entrevista de modelo de ameaças (antes da auditoria)

Objetivo: entender **o que precisa ser protegido e de quem**, para priorizar a auditoria pelo risco real
(um achado "médio" num endpoint público com dado pessoal vale mais que um "alto" num script de dev). Se o
projeto tiver uma skill de entrevista (ex.: `grilling`, `grill-me`), siga-a com o roteiro abaixo; senão:

- **Uma pergunta por vez**, com a sua **resposta recomendada** (do README, configs, rotas e Docker/IaC) para
  o usuário confirmar ou corrigir. Se o código responde, **leia em vez de perguntar**.
- Pare quando não houver ponta solta ou quando o usuário pedir ("pode seguir"). Máximo ~10 perguntas.
- Se o usuário não quiser entrevista, siga com as respostas recomendadas e registre-as como **premissas**.

## Roteiro

1. **Exposição**: a aplicação fica na internet, numa rede interna ou só local? Atrás de proxy/WAF?
2. **Usuários e papéis**: quem acessa (anônimo, cliente, admin, outros sistemas)? Há multi-tenant?
3. **Dados**: quais dados sensíveis passam ou ficam guardados (PII, saúde, pagamento, segredos de clientes,
   documentos internos)? Onde ficam?
4. **Autenticação**: senha própria, SSO/OAuth, chaves de API, JWT? MFA?
5. **Integrações**: chama terceiros (pagamento, LLM, e-mail, webhooks)? Recebe webhooks?
6. **LLM/agentes** (se houver): o modelo lê conteúdo de usuários/documentos? Executa ferramentas ou ações?
7. **Conformidade**: LGPD/GDPR, PCI, HIPAA, SOC 2, ISO 27001, política interna?
8. **Histórico**: já houve incidente, pentest ou achado conhecido? Algo que preocupa em especial?
9. **Escopo e limites**: repositório todo ou parte? Pode rodar scanners instalados? DAST só contra
   ambiente local/homologação **seu**.
10. **Saída**: relatório para quem (devs, gestão, auditoria)? Quer que eu aplique correções depois?

## Saída

Uma seção **Modelo de ameaças** no relatório: ativos, atores, superfícies, premissas e as categorias
OWASP que viram prioridade. Use-a para ordenar a revisão manual e ajustar a severidade na triagem.
