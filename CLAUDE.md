# skills-kit

Pacote npm (`@alexfgregio/skills-kit`) que instala em qualquer projeto a avaliação das skills do Claude Code
e uma auditoria de segurança OWASP, com workflows de CI. Veja `README.md`.

## Layout

- `src/`: CLI em TypeScript (`init`, `update`, `listar`, `eval`, `seguranca`, `doctor`, `harness`), publicada no npm como `dist/`.
- `templates/skills/`: skills do kit (montar-skills, avaliar-skills, auditoria-seguranca, revisar-harness, revisar-projeto, atualizar-dependencias, publicar-versao). Registradas em `src/catalogo.ts`.
- `templates/workflows/`: workflows do GitHub Actions copiados para o projeto do usuário.
- `tests/`: testes Python (pytest) dos scripts dos templates.
- `scripts/`: utilitários de manutenção (ex.: `fixar_actions.py`).

## Verificação

Antes de considerar uma mudança pronta, rode:

- `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`
- `uv run --frozen ruff check`, `uv run --frozen mypy`, `uv run --frozen pytest -q`

## Regras

- Skills em `templates/` são autocontidas: não dependem de arquivos fora da própria pasta.
- Scripts Python usam só a biblioteca padrão, Python 3.11+.
- Textos para o usuário, documentação e mensagens são em português.
- Nunca publicar no npm, criar tag ou fazer push sem pedir antes.
