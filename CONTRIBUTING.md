# Como contribuir

Comece pelo [mapa do código](README.md#desenvolvimento). Indique qual edição é afetada e descreva como reproduzir o problema. Para mudanças visuais, inclua capturas com dados simulados.

## Preparar e verificar

Na raiz, com Node.js 22.13+ e npm, execute os comandos abaixo. A compilação do Electron também valida os tipos e gera o painel em `dist/`.

```sh
npm ci
npm run build:desktop
npm test
```

Para testar a integração com a CLI instalada, use `npm run test:cli`. O teste usa um diretório temporário e um modelo simulado em loopback.

### Interface

Instale o Chromium do Playwright e inicie o servidor após a compilação. Os testes de rascunho também requerem Python 3.

```sh
npx playwright install chromium
npm start
```

Em outro terminal, execute `npm run test:ui`. Para uma porta diferente, use por exemplo `PORT=4174 npm start` e `VG_TEST_URL=http://127.0.0.1:4174 npm run test:ui`.

As capturas de demonstração do README vêm de `tests/ui.spec.ts`. Confira os dados antes de atualizar `repo-assets/`.

### Desktop e Native

| Comando | O que verificar |
| --- | --- |
| `npm run test:desktop` | Janela do Electron com perfil temporário após a compilação |
| `cargo test --release --locked --manifest-path native/Cargo.toml` | Testes Rust após gerar `dist/` com `npm run build` |
| `npm run test:native` | Janela e bandeja em uma sessão gráfica Linux compatível |
| `npm run test:bridge` | Retomada da conversa pelo Bridge com modelo simulado |

Consulte o [guia nativo](native/README.md#desenvolvimento) para dependências e empacotamento. Os testes `*_live.py` podem acessar perfis reais e consumir cota. Leia os requisitos de cada teste antes de executá-lo.

## Organizar a mudança

- Separe alterações funcionais, reorganizações e documentação em commits que possam ser revisados individualmente.
- Ao alterar a tradução compartilhada, confira o painel e a bandeja. Preserve os idiomas inglês, português e espanhol.
- Ao versionar, atualize o manifesto e o arquivo de lock da edição correspondente, além do [histórico](CHANGELOG.md). Mantenha os pacotes gerados em `release/` fora do Git.
- Descreva os testes realizados e siga as [orientações de segurança](SECURITY.md).
