# Checklist por eixo

Nota: 9–10 sólido e automatizado; 7–8 bom, com lacunas pontuais; 4–6 frágil; 1–3 quase inexistente; 0 ausente
ou quebrado. O que não se aplica ao projeto não tira ponto: diga que não se aplica.

## Testes

- Há testes e um comando documentado para rodá-los? Passam (só rode com o ok do usuário)?
- Os fluxos críticos (dinheiro, autenticação, escrita de dados) têm teste? Quais ficaram sem?
- Asserções conferem comportamento? Há teste pulado, desligado ou dependente de rede, hora ou ordem?
- Cobertura medida? Sem relatório, não estime percentual.

## CI

- Roda em PR e na branch principal: lint, tipos, testes e build?
- Algum passo ignora falha (`continue-on-error`, `|| true`)?
- Os comandos do CI batem com os do README e dos manifestos?
- Actions e imagens com versão fixa? Permissões mínimas no workflow?
- Há caminho de release ou deploy repetível, com volta atrás?

## Dependências

- Lockfile versionado e coerente com o manifesto?
- Versões abandonadas, muito atrasadas ou sem suporte (runtime incluído)? Confirme antes de afirmar.
- Dependência sem uso, duplicada ou que a biblioteca padrão resolve?
- Atualização automatizada? Licença compatível com a do projeto?

## Segurança

- Segredo versionado, `.env` fora do `.gitignore`?
- Achados altos e críticos da varredura: abra e confirme.
- Entradas externas validadas e rotas protegidas, por amostragem nos pontos de entrada.
- É triagem: modelo de ameaças e revisão por categoria são da skill `auditoria-seguranca`.

## Documentação

- O README diz o que é, como instalar, rodar, testar e publicar? Os comandos existem?
- Variáveis de ambiente e pré-requisitos estão listados?
- Decisões não óbvias registradas? Documento que contradiz o código?
- Licença presente, quando o projeto é distribuído?

## Dívida técnica

- Arquivos ou funções muito grandes, lógica duplicada, dependência circular?
- `TODO`, `FIXME` e código morto: quantos e onde pesam?
- Arquivos que mais mudam (`git log --format= --name-only`) e também são os mais complexos?
- Erro engolido, tipos desligados, lint silenciado em massa?

## Harness

- Há `CLAUDE.md` ou `AGENTS.md` curto, com comandos de verificação que existem?
- Skills passam na análise estática? Se não houver skills, não é erro: sugira só as que resolvem um achado.
- Permissões largas, hooks ou MCP sem explicação? A limpeza detalhada é da skill `revisar-harness`.
