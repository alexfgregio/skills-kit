# Checklist OWASP Top 10 para aplicações com LLM (2025)

Use quando o projeto chama um modelo de linguagem (chat, RAG, agentes, ferramentas/MCP).

| Código | Risco | O que verificar no código |
|---|---|---|
| LLM01 | Injeção de prompt (direta e indireta) | Instruções do sistema separadas dos dados; documentos, páginas e respostas de ferramentas tratados como **não confiáveis** e delimitados; a saída nunca amplia permissões. |
| LLM02 | Vazamento de informação sensível | Prompt e contexto só com dados que o usuário atual pode ver (filtro por usuário/tenant **antes** do retrieval); PII mascarada em logs e traces. |
| LLM03 | Cadeia de suprimentos | Modelos, embeddings e plugins de fonte confiável e versão fixa; `trust_remote_code` desligado. |
| LLM04 | Envenenamento de dados/modelo | Quem pode ingerir documentos ou "ensinar" o agente? Há moderação, autoria e reversão? |
| LLM05 | Saída sem tratamento | Saída do modelo escapada ao renderizar (Markdown/HTML), nunca executada como código/SQL/shell; validada por esquema antes de virar ação. |
| LLM06 | Agência excessiva | Ferramentas com escopo mínimo, lista de permitidas, confirmação humana para ações destrutivas, credenciais por usuário (não de serviço). |
| LLM07 | Vazamento do prompt de sistema | Nada secreto no prompt de sistema (chaves, regras de autorização); autorização feita no código. |
| LLM08 | Fraquezas de vetores e embeddings | Isolamento por tenant no banco vetorial; metadados de permissão aplicados na busca. |
| LLM09 | Desinformação | Respostas citam fontes; limiar de relevância; "não sei" quando não há contexto. |
| LLM10 | Consumo irrestrito | Limite de tokens por requisição, rate limit e cota por usuário/chave, timeout, tamanho máximo de upload/contexto. |
