# Instruções do projeto: AGENTS.md e CLAUDE.md

## Onde escrever

| Situação | Onde vai o bloco |
|---|---|
| Nenhum dos dois existe | `AGENTS.md`, mais um `CLAUDE.md` só com a linha `@AGENTS.md` (se usa o Claude Code) |
| Só `AGENTS.md` | `AGENTS.md` |
| Só `CLAUDE.md` | `CLAUDE.md`; criar `AGENTS.md` só se o usuário usa outro agente |
| Os dois | `AGENTS.md`; confira se o `CLAUDE.md` o importa e, se não, proponha a linha `@AGENTS.md` |

Com um `CLAUDE.md` presente, o Claude Code não lê o `AGENTS.md` sem esse import. A linha vai fora de bloco
de código.

## Como escrever

- Todo o conteúdo fica entre os marcadores. Em nova execução, troque só o que está dentro deles.
- Mostre o diff e peça o sim antes de gravar. Nada fora do bloco é alterado.
- Curto (até 30 linhas): não repita o corpo das skills nem o que o arquivo já diz.
- Liste só as skills deste repositório, uma linha cada.

## Modelo do bloco

```markdown
<!-- skills-kit:inicio -->
## Skills do projeto

| Skill | Quando usar |
|---|---|
| `<projeto>-grill-me` | Antes de decisão ou requisito ambíguo |

**Ordem quando várias se aplicam:** grill-me, regras de negócio, arquitetura, tecnologia, implementação
(frontend ou refatoração), DevOps, Git. Acione só o necessário.

**Em conflito:** regra de negócio e segurança vencem simplificação e estilo.

**Pede aprovação:** apagar arquivo, mudar regra de negócio, adicionar dependência, commit, push, release.
<!-- skills-kit:fim -->
```
