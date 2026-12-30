<p align="center">
  <img src="desktop/icon.png" width="80" alt="">
</p>

<h1 align="center">VibeGateway</h1>

<p align="center">
  Acompanhe as cotas do Codex, encontre conversas e escolha quais perfis usar em cada projeto.
</p>

<p align="center">
  <a href="native/README.md"><img alt="Native para Linux" src="https://img.shields.io/badge/Native-Linux-6941ed"></a>
  <a href="cli/README.md"><img alt="CLI interativa" src="https://img.shields.io/badge/CLI-Interativa-087c91"></a>
  <a href="docs/web-desktop.md"><img alt="Web e Electron" src="https://img.shields.io/badge/Interface-Web%20%2B%20Electron-16775c"></a>
  <a href="LICENSE"><img alt="Licença MIT" src="https://img.shields.io/badge/Licen%C3%A7a-MIT-48556a"></a>
</p>

<p align="center">
  <a href="#início-rápido">Início rápido</a> ·
  <a href="#edições">Edições</a> ·
  <a href="#como-funciona">Arquitetura</a> ·
  <a href="SECURITY.md">Segurança</a> ·
  <a href="CONTRIBUTING.md">Contribuição</a> ·
  <a href="CHANGELOG.md">Versões</a>
</p>

![Painel Web com atividade diária, consumo por janela e conversas recentes](repo-assets/web.png)

*Painel Web em português. Todas as capturas usam dados fictícios.*

## Início rápido

**Terminal Linux** · Execute `./cli/vibegateway-cli` para acessar o [menu interativo](cli/README.md) com login, cotas, seleção de perfil e agentes do Orca. Use as setas e Enter. Requer Python 3.11+ com curses.

**Navegador** · Para abrir o painel no navegador, use Node.js 22.13 ou superior e npm. Execute na raiz do repositório.

```sh
npm ci
npm run dev
```

Abra [127.0.0.1:4173](http://127.0.0.1:4173). O comando compila a interface e inicia o servidor local. O painel começa desconectado.

1. Para usar sua conta, instale a CLI do Codex e confira o login com `codex login status`. Se necessário, execute `codex login`.
2. Para mudar o idioma, abra **Preferences → Language** e salve **Português (Brasil)**.
3. Em **Conexão**, escolha **Conectar Codex local**. Use **Ctrl+K** ou **Cmd+K** para localizar uma conversa do projeto.

Enviar uma mensagem pode consumir cota. Para encerrar o servidor, use **Ctrl+C** no terminal.

## Edições

| Se você quer… | Edição e versão | Como abrir |
| --- | --- | --- |
| Gerenciar contas e monitorar agentes no terminal | [CLI para Linux 0.3.0](cli/README.md) | `./cli/vibegateway-cli` |
| Consultar o uso e conversar pelo navegador | [Web 0.1.0](docs/web-desktop.md#servidor-web-independente) | `npm run dev` |
| Escolher uma pasta e acompanhar o uso pela bandeja | [Electron 0.1.0](docs/web-desktop.md#desktop-electron) | `npm run desktop` |
| Ordenar perfis por projeto e integrar Codex Desktop, SSH e Orca | [Native para Linux 0.47.0](native/README.md#usar) | `npm run native` |

Execute `npm ci` antes de iniciar uma edição gráfica pelo código-fonte. O Native requer Rust 1.92+, Cargo, compilador C, pkg-config e bibliotecas de desenvolvimento do GTK 3 e WebKitGTK 4.1. Consulte os [requisitos e formatos de pacote](native/README.md#desenvolvimento).

### Perfis e cotas no Linux

![Contas simuladas em ordem de prioridade com saldo de cinco horas e semanal](repo-assets/contas-dark.png)

Em **Contas e cotas**, adicione uma conta ou sincronize os perfis existentes. Abra **Ordenar perfis** para escolher a prioridade de um projeto. O perfil do cliente identifica a janela do Desktop. O perfil do servidor indica quem processa a resposta. Eles podem ser diferentes.

- [Cadastrar perfis isolados](native/README.md#cadastro-independente-de-perfis)
- [Definir a ordem de prioridade](native/README.md#ordem-de-prioridade)
- [Criar uma equipe no Orca com um único prompt](native/README.md#equipes-no-orca--044)
- [Configurar servidores SSH](native/README.md#servidores-ssh-no-linux)

<details>
<summary>Ver agentes ativos e integrações no Native</summary>

![Painel de integrações com agentes simulados, Codex Desktop e Orca](repo-assets/integrations.png)

</details>

## Orquestração no Orca

Em **Integrações → Orca IDE → Orquestração**, escolha a pasta do projeto e confira como o pedido será distribuído. Você pode manter uma conversa individual, dividir tarefas entre agentes ou acompanhar um objetivo contínuo com revisão e testes.

Na CLI 0.3.0, [instale ou atualize o adaptador do Orca](cli/README.md#orca) para a versão do Native 0.47.0. Com `vibegateway-cli` no PATH, execute estes comandos na pasta do projeto.

```sh
vibegateway-cli goals preview 'Implemente a API, a interface e os testes'
vibegateway-cli goals dashboard
```

A prévia usa a configuração da pasta e não inicia agentes. Antes de iniciar um objetivo, revise o [comando de aceite e os limites de execução](cli/README.md#objetivos-com-bots-nativos-do-orca). O comando roda localmente com as permissões do seu usuário.

## Como funciona

A CLI usa a biblioteca de perfis do Native e chama o Codex diretamente. As três edições gráficas compartilham o painel Vue. Cada edição escolhe como enviar comandos ao serviço local.

```mermaid
flowchart LR
  Web[Navegador] -->|HTTP local| Node[Serviço Node.js]
  Electron[Electron] -->|IPC| Node
  Native[Janela Wry] --> Rust[Serviço Rust]
  Node -->|JSON-RPC via stdio| Codex[Codex App Server]
  Rust -->|JSON-RPC via stdio| Codex
```

O modo Web usa uma porta HTTP. No Native, chats com [provedores externos](native/README.md#provedores-de-ia--043) usam uma porta temporária autenticada em loopback. Mantenha o serviço em loopback e use projetos confiáveis. Consulte os [cuidados com perfis, históricos e registros](SECURITY.md).

## Desenvolvimento

| Diretório | Conteúdo |
| --- | --- |
| [cli/](cli/) | Menu interativo, consultas JSON e instalação do adaptador Orca |
| [client/](client/) | Painel Vue, componentes e estilos |
| [shared/](shared/) | Tipos TypeScript, traduções e catálogo de provedores |
| [server/](server/) | Servidor HTTP, serviço de conversas e cliente JSON-RPC |
| [desktop/](desktop/) | Processo principal, ponte IPC e ícones do Electron |
| [native/](native/) | Serviço Linux, janela Wry, Bridge e adaptador Orca |
| [third_party/](third_party/freellmapi/README.md) | Origem e licença do catálogo adaptado do FreeLLMAPI |
| [tests/](tests/) | Testes do gateway, da interface e das integrações |

Veja [como validar uma alteração](CONTRIBUTING.md) e o [histórico por edição](CHANGELOG.md).

Distribuído sob a [licença MIT](LICENSE).
