# Auditoria de segurança — <projeto> — <AAAA-MM-DD>

## Resumo executivo

- **Nota: NN/100 (conceito X)** — escopo: <todo o repositório | pasta | diff>.
- Achados confirmados: crítico N · alto N · médio N · baixo N.
- Principais riscos:
  1. <uma linha, com impacto de negócio>
  2. …
  3. …

## Modelo de ameaças

| Ativos | Atores | Superfícies | Premissas |
|---|---|---|---|
| <dados/sistemas a proteger> | <anônimo, cliente, admin, sistemas> | <rotas públicas, uploads, webhooks, LLM> | <respostas da entrevista não confirmadas> |

## Cobertura

| Verificação | Status |
|---|---|
| Semgrep / Bandit / Gitleaks / Trivy / OSV / audit JS / Hadolint | rodou · ausente (instalar) · n/a |
| Revisão manual A01–A10 | feita · parcial (dizer o que faltou) |
| OWASP LLM Top 10 | feita · n/a |

Categorias **não** cobertas e por quê: …

## Vulnerabilidades

### SEG-01 — <título curto> · Crítica · A01 / CWE-639

- **Onde:** `caminho/arquivo.ext:123` (e outros N locais)
- **Evidência:** trecho curto do código ou da requisição (sem segredo).
- **Impacto:** o que um atacante consegue fazer.
- **Correção proposta:**

  ```diff
  - codigo vulneravel
  + codigo corrigido
  ```

- **Como validar:** teste automatizado ou passo manual que prova a correção.

(repita, da mais grave à menos grave)

## Falsos positivos descartados

| Achado do scanner | Motivo |
|---|---|

## Pontos fortes

- <controle bem implementado, com local>

## Plano de ação

1. **Agora** (crítico/alto): SEG-01, SEG-02…
2. **Próximo ciclo** (médio): …
3. **Automatizar**: ferramentas a instalar, job no CI com `--falhar-em alta`, Dependabot/Renovate.
