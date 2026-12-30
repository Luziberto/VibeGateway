# VibeGateway CLI · Linux

Abra o terminal na pasta do projeto e execute `./cli/vibegateway-cli` ou `npm run cli`. No pacote extraído, execute `./vibegateway-cli`. Mantenha a pasta completa. Para abrir de qualquer projeto, crie um link simbólico para o executável no seu PATH.

A CLI usa Python 3.11+ com curses e o Codex oficial. Prefere `/usr/lib/chatgpt/resources/codex` e procura `codex` no PATH quando esse arquivo está ausente. O adaptador do Orca exige o caminho oficial e Python 3.14, como a edição Native. O pacote inclui o adaptador e dispensa Node.js, Rust e o painel gráfico para uso no terminal.

## Navegação

Use **↑/↓** ou **j/k** para escolher, **Enter** para abrir, **Esc** para voltar e **q** para sair. **PgUp/PgDn** rolam detalhes. Defina `NO_COLOR=1` para desativar cores.

1. Escolha **Adicionar conta** e dê um nome único ao perfil. Pelo navegador, siga as instruções do Codex. Por código de dispositivo, abra a página indicada pelo cliente oficial. Nunca compartilhe o código.
2. Em **Perfis e cotas**, escolha uma conta e abra o Codex no diretório atual. A seleção vale para o processo iniciado. Ao sair do Codex, você retorna ao menu.
3. **Atualizar saldo ao vivo** consulta as contas sem enviar mensagens. As barras mostram saldo livre. A renovação aparece no horário local. Uma leitura indisponível não equivale a saldo zero.
4. **Sincronizar biblioteca** reconstrói o índice compartilhado de perfis, projetos e conversas. Use após mudanças de login para atualizar a leitura persistida. O menu mantém consultas recentes durante a sessão.

O perfil inicial `chatgpt-default` aponta para `~/.codex` quando não existe cadastro. Contas novas usam diretórios privados em `$XDG_DATA_HOME/vibegateway-native/profiles` (por padrão, `~/.local/share/vibegateway-native/profiles`). A autenticação fica a cargo do Codex. O cadastro é compartilhado com o Native. **Encerrar login** também afeta outros clientes desse perfil. Termine as tarefas antes de sair. Ao entrar novamente, use a mesma conta.

## Orca

1. No repositório, execute `npm run build:orca` para compilar o adaptador com Cargo. O pacote extraído já o inclui.
2. Em **Orca e agentes**, selecione **Instalar / atualizar adaptador** e confirme. A instalação substitui somente a cópia do adaptador do usuário.
3. Guarde o comando anterior de **Settings → Agents → Codex → Command** no Orca. Cole o caminho absoluto informado pela CLI. Escolha **Chat** e abra uma conversa nova com um perfil importado.
4. Volte ao monitor para ver reservas, modelo, sessão curta e estado dos turnos. A tela atualiza a cada 1,5 segundo. Uma reserva pode corresponder a uma consulta de saldo. O estado “instalado” confirma a presença do arquivo. Para validar a configuração no Orca, acompanhe um turno ativo.

A CLI não altera o comando global do Codex. Para desfazer a integração, termine as tarefas e restaure o comando anterior no Orca. O monitor do terminal exibe os agentes locais. A recuperação em segundo plano após reiniciar o Orca pode depender da bandeja do Native.

## Comandos diretos

Execute a partir da raiz do projeto. Substitua `ID` pelo identificador retornado por `profiles`.

```sh
./cli/vibegateway-cli login "Trabalho" --device-auth
./cli/vibegateway-cli profiles --json
./cli/vibegateway-cli quotas --json
./cli/vibegateway-cli open ID
./cli/vibegateway-cli sync
./cli/vibegateway-cli orca status --json
./cli/vibegateway-cli orca install
./cli/vibegateway-cli logout ID --yes
```

Sem `--device-auth`, o login usa o navegador. Sem terminal interativo, a execução sem argumentos imprime a ajuda. A saída JSON pode incluir nomes de perfis, IDs de sessão e caminhos locais. Revise antes de compartilhar.
