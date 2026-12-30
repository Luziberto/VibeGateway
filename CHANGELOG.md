# Histórico por edição

As edições têm numeração independente. Os registros abaixo descrevem o código disponível no início do histórico Git. Os pacotes antigos em `release/` ficam fora do repositório.

## CLI 0.1.0

[Guia do terminal](cli/README.md)

- Menu interativo com perfis isolados, login por navegador ou dispositivo e barras de saldo.
- Instalação do adaptador Orca, acompanhamento de reservas e agentes ativos.
- Comandos diretos e saída JSON para consultas.

## Native 0.42.0

[Manifesto Rust](native/Cargo.toml) · [Guia Linux](native/README.md)

- Painel Linux com bandeja, janela separada e monitoramento de cotas.
- Cadastro de perfis, prioridade por projeto e integração com Codex Desktop pelo Bridge.
- Servidores SSH, agentes ativos e recuperação de tarefas do Orca em espera por cota.

## Web e Electron 0.1.0

[Manifesto npm](package.json) · [Guia Web e Electron](docs/web-desktop.md)

- Painel Vue com atividade por dia, uso por janela e busca de conversas.
- Serviço Node.js com conexão local ao Codex App Server.
- Acesso pelo navegador em loopback ou pelo Electron com IPC e bandeja.
