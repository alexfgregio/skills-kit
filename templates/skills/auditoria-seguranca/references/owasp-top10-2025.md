# Checklist OWASP Top 10:2025

Para cada categoria: o que procurar no código, onde costuma estar e a correção padrão. Marque cada item como
OK, falha (vira achado) ou N/A. **Auto** indica se os scanners cobrem bem (sim/parcial/não).

## A01 Quebra de controle de acesso (auto: parcial) — inclui SSRF

- Toda rota/handler que lê, altera ou apaga por id confere **dono/tenant/papel** no servidor (IDOR/BOLA)?
  Procure consultas `WHERE id = ?` sem filtro de usuário/organização.
- Negação por padrão: rota nova sem decorator/middleware de auth fica pública? Liste as rotas sem guarda.
- Rotas de admin protegidas no servidor (não só escondidas na UI).
- CORS restrito; CSRF em sessão por cookie (token ou SameSite=Lax/Strict + checagem de origem).
- Caminho de arquivo, URL de redirect e URL de busca remota vindos do usuário são validados
  (path traversal, open redirect, **SSRF**: bloquear IPs privados, `169.254.169.254`, `localhost`, esquemas
  não HTTP, redirects que mudam de host).
- Correção: checagem de autorização centralizada (política por recurso), testes de "usuário B não vê dado de A".

## A02 Configuração insegura (auto: parcial)

- Debug/stack trace ligados em produção; páginas de admin/console expostas; contas e senhas padrão.
- Cabeçalhos: `Content-Security-Policy`, `Strict-Transport-Security`, `X-Content-Type-Options`,
  `frame-ancestors`/`X-Frame-Options`, `Referrer-Policy`.
- Cookies com `Secure`, `HttpOnly`, `SameSite`. TLS obrigatório.
- Docker: usuário não-root, imagem mínima com versão fixa, sem segredo em `ENV`/camada, sem
  `--privileged`, portas mínimas. Compose/K8s/Terraform: buckets públicos, security groups `0.0.0.0/0`.
- XML com entidades externas desligadas (XXE). `.env` fora do repositório.
- Correção: config segura por padrão, lida do ambiente, validada na inicialização (falha se faltar).

## A03 Falhas na cadeia de suprimentos de software (auto: sim)

- Dependências com CVE (osv/trivy/npm audit/pip-audit). Lockfile versionado e usado no build
  (`npm ci`, `pnpm --frozen-lockfile`, `uv sync --frozen`).
- Pacotes abandonados, typosquatting, scripts de `postinstall` desconhecidos.
- CI: actions fixadas por SHA, permissões mínimas (`permissions:`), segredos só onde precisa,
  `pull_request_target` sem checkout do código do PR.
- Imagens base fixadas; SBOM e assinatura (cosign/SLSA) quando publica artefatos.
- Correção: atualizar para a versão corrigida; Dependabot/Renovate; auditoria no CI com limiar.

## A04 Falhas criptográficas (auto: parcial)

- Senhas com argon2id/bcrypt/scrypt (nunca MD5/SHA-1/SHA-256 puro). Tokens com `secrets`/CSPRNG.
- TLS com verificação ligada; nada de dado sensível por HTTP.
- Dados sensíveis (PII, tokens de terceiros) cifrados em repouso quando o risco pede; chaves fora do código
  e rotacionáveis. Algoritmos atuais (AES-GCM, ChaCha20-Poly1305), sem ECB, IV aleatório.
- Correção: biblioteca de alto nível (libsodium, `cryptography` Fernet/AESGCM), KMS/cofre.

## A05 Injeção (auto: sim)

- SQL/NoSQL/LDAP/comandos de SO/templates montados com string do usuário. Use parâmetros/ORM.
- XSS: saída sem escape, `innerHTML`, `dangerouslySetInnerHTML`, `|safe`; Markdown renderizado sem
  sanitizar; CSP como defesa extra.
- `eval`, `exec`, `new Function`, desserialização de template, expressões em workflows do CI.
- Validação de entrada por esquema (pydantic, zod, Joi) na borda; lista de permitidos > lista de bloqueados.

## A06 Design inseguro (auto: não)

- Ameaças modeladas para fluxos críticos (cadastro, recuperação de senha, pagamento, convite, upload)?
- Limites de negócio: rate limit, cotas, tamanho máximo de upload/corpo, paginação obrigatória, timeouts.
- Fluxos multi-etapa sem pular etapa; operações idempotentes; confirmações para ações destrutivas.
- Segregação de tenants no modelo de dados; princípio do menor privilégio entre serviços.
- Correção: documentar ameaças e limites; testes de abuso (não só de caminho feliz).

## A07 Falhas de autenticação (auto: parcial)

- Credenciais fixas no código ou no histórico do git (revogar!).
- Login com rate limit/lockout progressivo e mensagens que não revelam se o usuário existe.
- Senhas: tamanho mínimo, checagem contra vazadas, sem limite máximo baixo. MFA onde o risco pede.
- Sessão: id novo após login, expiração por inatividade e absoluta, logout invalida no servidor.
- JWT: assinatura verificada, algoritmo fixo, `exp` curto, sem dado sensível no payload; chaves de API
  guardadas como hash, com escopo e revogáveis. Recuperação de senha com token único, curto e de uso único.

## A08 Falhas de integridade de software ou dados (auto: parcial)

- Desserialização insegura (pickle, `yaml.load`, Java `ObjectInputStream`, PHP `unserialize`).
- Downloads/atualizações sem checksum ou assinatura (`curl | sh`, `ADD https://`).
- Webhooks recebidos sem verificar assinatura (HMAC) e timestamp (replay).
- Campos que o cliente não deveria controlar aceitos no bind (mass assignment: `role`, `is_admin`, `owner_id`).

## A09 Falhas de log e alerta (auto: não)

- Eventos de segurança registrados: login ok/falha, mudança de papel/senha, acesso negado, uso de chave,
  ações de admin — com quem, quando, de onde, sem segredo/PII desnecessária.
- Log sem injeção (quebra de linha do usuário escapada), centralizado, com retenção e alerta para picos de
  falha de login/403/500.
- Trilhas de auditoria imutáveis para ações críticas.

## A10 Tratamento incorreto de condições excepcionais (auto: parcial)

- Exceções engolidas (`except: pass`, `catch {}`) em verificação de auth/permissão/pagamento: **falhar
  fechado** (negar) em vez de seguir.
- Erro devolvido ao cliente com stack trace, SQL, caminho interno ou versão.
- Recursos liberados em erro (conexões, transações com rollback, arquivos temporários).
- Timeouts e limites em chamadas externas; comportamento definido quando dependência cai.
- Correção: handler global com resposta genérica + id de correlação; log detalhado só no servidor.

## Além do Top 10 (verifique quando aplicável)

- **ASVS 5.0** (nível 1 para todo app, nível 2 para dados sensíveis) como checklist detalhado.
- **API Security Top 10**: BOLA, BFLA, consumo irrestrito de recursos, exposição excessiva de propriedades.
- **Privacidade (LGPD/GDPR)**: minimização, base legal, exclusão/exportação dos dados do titular, PII em logs.
- **Upload de arquivos**: tipo por conteúdo (não extensão), tamanho, armazenamento fora do webroot,
  antivírus quando o risco pede, nomes gerados pelo servidor.
