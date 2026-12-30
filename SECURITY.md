# Segurança e privacidade

## Antes de conectar

- **Web** — a porta em `127.0.0.1` atende processos locais e não autentica usuários do sistema operacional. Não a exponha por túnel, proxy ou redirecionamento de portas.
- **Web e Electron** — confira o projeto e o `CODEX_HOME` antes de conectar. O modo de leitura ainda permite acesso a arquivos fora do projeto. Revise extensões e servidores MCP do perfil.
- **Native** — use apenas contas e máquinas SSH que você tem autorização para acessar. Revise a [configuração de SSH](native/README.md#servidores-ssh-no-linux) antes de sincronizar. Remover um perfil do painel preserva o login e os arquivos locais.
- **Provedores externos do Native** — confira o domínio antes de cadastrar a chave. Os destinos habilitados para a mesma pasta e cliente podem receber histórico, instruções, código e resultados das ferramentas, inclusive após troca por erro ou cota. Use apenas serviços autorizados para esses dados. Verifique custos e políticas de retenção. O adaptador usa loopback autenticado e não deve ser exposto na rede. Proteja o chaveiro, os arquivos de configuração e os históricos locais.

O Codex pode se conectar à rede e consumir cota. Após uma interrupção, verifique o que foi executado antes de repetir uma ação. O Orca pode retomar tarefas automaticamente quando houver saldo.

## Dados sensíveis

Proteja o diretório do Codex e os dados do Native em `$XDG_DATA_HOME/vibegateway-native` (por padrão, `~/.local/share/vibegateway-native`). Os registros de espera do Orca podem conter parte da última resposta. Não publique diretórios de perfil, arquivos de autenticação, URLs de retorno de login, chaves SSH, conversas ou logs brutos.

## Relatar um problema

Use o canal privado de segurança do repositório, se disponível, ou contate a manutenção em privado. Informe a edição, versão, sistema, impacto e passos mínimos com dados fictícios. Se não houver canal privado anunciado, solicite um contato sem divulgar detalhes da falha publicamente.
