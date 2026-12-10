---
name: auditoria-seguranca
description: Audita a segurança de qualquer projeto (qualquer linguagem) com base no OWASP Top 10:2025, no OWASP Top 10 para LLM e no ASVS. Roda os scanners de mercado disponíveis (Semgrep, Bandit, Gitleaks, Trivy, OSV-Scanner, npm/pnpm audit, Hadolint) mais regras próprias, revisa manualmente o que ferramenta não pega (controle de acesso, design, autenticação, logs, erros), descarta falsos positivos e entrega relatório com nota, lista de vulnerabilidades priorizada e correção proposta para cada uma. Use quando o usuário pede "auditoria de segurança", "verificar segurança", "OWASP", "pentest do código", "nível de segurança do projeto", "procurar vulnerabilidades" ou "está seguro para produção?".
---

# Auditoria de segurança (genérica)

Só lê e relata: **não corrija código** sem o usuário pedir. Nunca rode ataque contra ambiente que não seja
local, nem copie segredos encontrados para o relatório (mostre só os 4 primeiros caracteres).

## 1. Escopo e modelo de ameaças

1. Detecte a stack e as superfícies: entradas HTTP/CLI/filas, autenticação, papéis, banco, uploads,
   chamadas a terceiros, uso de LLM, Docker/IaC, CI. Leia o README e os pontos de entrada (rotas,
   controllers, handlers) antes de qualquer conclusão.
2. **Entreviste o usuário** com `references/entrevista.md`: uma pergunta por vez, sempre com a sua resposta
   recomendada tirada do código; pule o que o repositório já responde. Se ele disser "pode seguir",
   registre as respostas recomendadas como premissas. As respostas definem a prioridade da revisão.
3. Se o usuário limitou o escopo (pasta, diff, PR), respeite: para diff, use os arquivos de
   `git diff --name-only <base>...HEAD`.

## 2. Varredura automática

```bash
python <pasta-desta-skill>/scripts/varrer.py <raiz-do-projeto> --saida <pasta-temporária>
```

- O script roda as ferramentas que achar (PATH, `uvx`, `npx`) e sempre as regras próprias; leia
  `achados.md` (resumo) e `achados.json` (detalhe). Rápido, só regras próprias: `--sem-ferramentas`.
- Ferramenta **ausente** = cobertura faltando: registre no relatório e sugira a instalação (tabela em
  `references/ferramentas.md`). Não instale nada sem o usuário pedir.
- Para CI: `--falhar-em alta` sai com 1 se houver achado alto ou crítico fora de teste.

## 3. Triagem (obrigatória)

Para cada achado alto/crítico e uma amostra dos médios, **abra o arquivo** e classifique:
`confirmado`, `falso positivo` (diga o porquê em uma linha) ou `precisa de contexto`. Valor constante em
f-string SQL, hash MD5 para bucket/checksum e credencial de teste são os falsos positivos típicos.
Agrupe repetições da mesma causa num achado só (lista de locais).

## 4. Revisão manual por categoria

Percorra `references/owasp-top10-2025.md` (e `references/owasp-llm-top10.md` se o projeto usa LLM).
Ferramentas cobrem mal **A01, A06, A07, A09 e A10**: para elas siga o checklist lendo o código de verdade
(ex.: toda rota que lê/escreve por id confere dono/tenant? há rate limit no login? erro devolve stack?).
Registre também os controles que **estão** bem feitos: entram no relatório como pontos fortes.

## 5. Nota do projeto

Parta da nota automática do script, mas recalcule só com os achados **confirmados**:
100 − 25×crítico − 10×alto − 3×médio − 1×baixo (mínimo 0). Conceito: A ≥ 90, B ≥ 75, C ≥ 60, D ≥ 40, F;
qualquer crítico limita a D. Diga quais categorias ficaram sem cobertura (ferramenta ausente ou fora do
escopo) — a nota vale só para o que foi verificado.

## 6. Relatório

Grave em `docs/seguranca/auditoria-<AAAA-MM-DD>.md` se houver `docs/`; senão na raiz como
`AUDITORIA-SEGURANCA.md`. Siga o modelo de `references/modelo-relatorio.md`:

1. Resumo executivo: nota, conceito, contagem por severidade, top 3 riscos.
2. Modelo de ameaças: ativos, atores, superfícies e premissas (da entrevista).
3. Cobertura: ferramentas que rodaram/faltaram e categorias revisadas à mão.
4. Vulnerabilidades, da mais grave à menos: id `SEG-NN`, severidade, OWASP + CWE, local
   (`arquivo:linha`), evidência curta, impacto, **correção proposta** (código antes/depois quando couber)
   e como testar a correção.
5. Falsos positivos descartados (uma linha cada) e pontos fortes.
6. Plano de ação: o que corrigir agora (crítico/alto), no próximo ciclo e o que automatizar no CI.

## 7. Fim

Responda ao usuário com a nota, os 3 riscos principais e o caminho do relatório, e pergunte se quer que
você aplique as correções dos críticos/altos (uma por vez, com teste).
