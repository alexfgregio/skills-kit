---
name: publicar-versao
description: Prepara a release de qualquer projeto. Confere árvore limpa e CI verde, decide a versão (semver) com o usuário, atualiza changelog e manifesto (package.json, pyproject.toml etc.), roda os gates, cria commit e tag locais e, só com confirmação explícita, faz push, publica o pacote e confere o resultado. Commits e branches do dia a dia não são desta skill: ficam com a skill de git do projeto. Use quando o usuário pede "preparar release", "publicar versão", "subir a versão", "gerar a tag de release", "publicar no npm" ou "fazer o changelog da versão".
---

# Publicar versão

Prepara a release e para antes de qualquer ação que saia da máquina. Commits e branches do dia a dia não
entram aqui: são da skill de git do projeto. Esta skill cuida só do que vira versão publicada.

**Regra fixa:** push, tag remota, publicação de pacote e release no GitHub só com confirmação explícita
do usuário, dada para cada ação. Nunca usa `--force`, nunca apaga nem move tag existente e nunca publica
uma versão que já existe no registro.

## 1. Pré-checagem

- `git status` limpo, na branch de release.
- CI da branch verde: `gh run list --branch <branch> --limit 5`. Sem `gh`, peça ao usuário a confirmação.
- Última tag: `git describe --tags --abbrev=0`. Se algo falhar, pare e relate.

## 2. Decidir a versão (com o usuário)

Liste os commits desde a última tag (`git log <tag>..HEAD --oneline`) e sugira:

- correção apenas: patch;
- funcionalidade nova compatível: minor;
- breaking change (`!` no tipo ou `BREAKING CHANGE` no corpo): major.

Em versão `0.x`, mudança incompatível sobe o minor. Apresente a sugestão e espere a resposta do usuário.

## 3. Changelog e manifesto

- Atualize o changelog (`CHANGELOG.md`, se existir) com a versão e a data, agrupando em
  Adicionado, Corrigido, Alterado e Removido. Se não existir, pergunte antes de criar.
- Atualize a versão em todos os manifestos do projeto (`package.json`, `pyproject.toml`, `Cargo.toml`,
  `pom.xml`, `*.csproj` etc.) e no lockfile, quando ele guardar a versão.
- Procure a versão antiga no repositório. Não pode sobrar nenhuma referência.

## 4. Gates

Rode, nesta ordem, os comandos que o projeto define para lint, typecheck, testes, build e auditoria de
dependências. Leia README, CLAUDE.md ou o manifesto para achá-los. Qualquer falha interrompe a release.

## 5. Commit e tag locais

- `git add` apenas dos arquivos da release.
- Commit com a mensagem no padrão do histórico (ex.: `chore(release): vX.Y.Z`).
- Tag anotada: `git tag -a vX.Y.Z -m "vX.Y.Z"`.

Nada sai da máquina nesta etapa.

## 6. Envio e publicação (confirmação por ação)

Mostre o plano completo (branch, tag, registro de destino) e peça um sim para cada ação:

1. `git push` da branch e `git push origin vX.Y.Z`.
2. Publicação com o comando do projeto. Antes, rode a versão de teste quando existir
   (ex.: `npm publish --dry-run`) e mostre o resultado.
3. Release no GitHub (`gh release create`), se o usuário quiser.

## 7. Conferir o publicado

- O registro mostra a versão nova (ex.: `npm view <pacote> version`).
- Uma instalação limpa, em pasta temporária, funciona e reporta a versão certa.
- A tag remota existe: `git ls-remote --tags origin vX.Y.Z`.

## 8. Verificação e relato

Entregue versão, commit, tag, links e o que não foi verificado. Se algum passo falhou depois do push,
descreva o estado exato e pergunte antes de qualquer correção.
