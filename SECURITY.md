# Política de segurança

## Versões suportadas

Só a versão mais recente publicada no npm recebe correções de segurança.

## Como reportar

**Não abra issue pública.** Use o [reporte privado de vulnerabilidades do GitHub](https://github.com/alexfgregio/skills-kit/security/advisories/new)
(aba *Security* → *Report a vulnerability*) e informe:

- versão afetada e sistema operacional;
- passos para reproduzir ou prova de conceito;
- impacto esperado.

Prazos: confirmação em até 5 dias úteis, avaliação inicial em até 10, e correção ou mitigação dos casos
confirmados o quanto antes, com crédito a quem reportou (se desejar).

## Escopo

Entram no escopo:

- a CLI (`src/`);
- os scripts copiados para os projetos (`templates/skills/*/scripts`);
- os workflows gerados (`templates/workflows`).

Exemplos: execução de comando a partir de conteúdo do repositório analisado, escrita fora das pastas
esperadas, vazamento de segredos nos relatórios e falha de mascaramento.

Ficam fora do escopo:

- vulnerabilidades nos scanners de terceiros (Semgrep, Trivy etc.): reporte aos projetos deles;
- achados que o kit *não* encontrou num projeto: abra issue comum com um exemplo mínimo.

## Práticas do projeto

- Sem dependências em tempo de execução: a CLI usa só a biblioteca padrão do Node, e os scripts só a do
  Python.
- CI com lint, tipos estritos, testes em Linux e Windows e varredura do próprio repositório.
- Actions fixadas por SHA, Dependabot e publicação no npm com proveniência.
