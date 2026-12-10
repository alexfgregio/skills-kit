# Ferramentas de mercado usadas (todas gratuitas/open source)

O varrer.py (pasta scripts desta skill) usa o que estiver instalado. Quanto mais ferramentas, maior a cobertura e mais
confiável a nota. Instale só com o aval do usuário.

| Ferramenta | Cobre | OWASP | Instalação |
|---|---|---|---|
| Semgrep CE | SAST multi-linguagem, regras `p/owasp-top-ten`, `p/security-audit`, `p/secrets` | A01–A10 | `pip install semgrep` ou `uvx semgrep` (Windows: use WSL se falhar) |
| Bandit | SAST Python | A02, A04, A05, A08 | `pip install bandit` ou `uvx bandit` |
| Gitleaks | Segredos no código **e no histórico do git** | A07 | `brew install gitleaks`, `winget install gitleaks`, `scoop install gitleaks` |
| Trivy | Dependências (todas as linguagens), Dockerfile/IaC/K8s, segredos | A02, A03, A07 | `brew install trivy`, `winget install AquaSecurity.Trivy`, `scoop install trivy` |
| OSV-Scanner | Dependências contra a base OSV.dev (lockfiles) | A03 | `brew install osv-scanner`, `scoop install osv-scanner`, `go install github.com/google/osv-scanner/v2/cmd/osv-scanner@latest` |
| npm/pnpm/yarn audit | Dependências JavaScript | A03 | vem com o gerenciador |
| Hadolint | Boas práticas de Dockerfile | A02 | `brew install hadolint`, `scoop install hadolint` |

## Complementares (fora do script, sugira quando couber)

- **OWASP ZAP** (DAST): varre a aplicação rodando (`docker run -t ghcr.io/zaproxy/zaproxy:stable
  zap-baseline.py -t http://host:porta`). Só contra ambiente local/homologação **do usuário**.
- **Nuclei**: templates de vulnerabilidades conhecidas em serviços HTTP (mesma restrição).
- **Checkov**: IaC (Terraform, CloudFormation, K8s, Helm) em profundidade.
- **pip-audit**: dependências Python do ambiente/requirements.
- **OpenSSF Scorecard**: práticas de segurança do repositório (branch protection, pin de actions, etc.).
- **CodeQL** (GitHub Advanced Security): SAST semântico no CI do GitHub.

## No CI

Rodar `python scripts/varrer.py . --falhar-em alta --saida relatorio-seguranca` em um job e publicar a pasta
como artefato. Para reduzir ruído, marque linhas já triadas com `# nosec`, `# nosemgrep`,
`# noqa: S…` ou `seguranca:ignorar` (com o motivo ao lado).
