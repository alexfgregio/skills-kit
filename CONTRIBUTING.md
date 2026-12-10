# Contribuindo

## Ambiente

```bash
npm ci            # CLI (TypeScript)
uv sync           # ferramentas Python (pytest, ruff, mypy)
```

## Verificação (a mesma do CI)

```bash
npm run lint && npm run typecheck && npm test && npm run build
uv run ruff check && uv run mypy && uv run pytest -q
python templates/skills/auditoria-seguranca/scripts/varrer.py . --falhar-em alta
```

## Estrutura

- `src/`: a CLI (`init`, `update`, `eval`, `seguranca`, `doctor`), sem dependências em tempo de execução.
- `templates/skills/`: as skills copiadas para os projetos. Os scripts Python usam só a biblioteca padrão
  (3.11+).
- `templates/workflows/`: workflows gerados pelo `init`. Fixe actions novas por SHA com
  `python scripts/fixar_actions.py`.
- `tests/`: testes dos scripts Python. Os testes da CLI ficam em `src/*.test.ts`.

## Regras

- Nada de dependência nova em tempo de execução sem discussão numa issue.
- Regra de segurança nova em `varrer.py`: venha com teste em `tests/test_varrer.py` que mostre um caso que
  dispara e um falso positivo que não dispara.
- Mudança no texto de uma skill: rode `skills-kit eval completo --skills <nome>` e cole a nota antes e
  depois no PR.
- Commits no formato `tipo: descrição` (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).

## Release

Atualize `version` no `package.json` e o `CHANGELOG.md`, faça o merge na `main` e crie a tag `vX.Y.Z`. O
workflow `release` publica no npm com proveniência.
