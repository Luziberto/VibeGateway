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

## Objetivos com bots nativos do Orca

Instale o adaptador 0.46.0 ou posterior e abra chats novos no Orca. Em **Bots → New bot**, crie bots locais Codex para as responsabilidades desejadas ou use bots existentes. Selecione **GPT-6 Luna** com esforço **Medium** em cada bot para reproduzir o teste. Use bots dedicados ao projeto, pois o histórico do chat Home persiste. Confira os nomes com `vibegateway-cli goals bots`. O coordenador e o revisor precisam ser bots distintos. Os outros papéis são opcionais.

Inicie na raiz de um projeto local já aberto no Orca. Substitua os nomes pelos do seu perfil e escolha um comando de aceite confiável. O parâmetro `--check` deve ficar por último.

```bash
vibegateway-cli goals start 'Implemente o cálculo de frete e cubra os casos limite' \
  --bot 'coord=VG Coordenação' --bot 'research=VG Pesquisa' \
  --bot 'architecture=VG Arquitetura' --bot 'development=VG Desenvolvimento' \
  --bot 'qa=VG QA' --bot 'security=VG Segurança' --bot 'review=VG Revisão' \
  --parallel 2 --rounds 3 --turns 30 --minutes 60 \
  --check python3 -m unittest discover -v
```

O comando imprime o ID e inicia um controlador em segundo plano. Os bots são consultivos. Pesquisa e Arquitetura podem trabalhar juntas, assim como QA e Segurança. O bot de Desenvolvimento prepara o trabalho para um chat Codex independente, criado no workspace original. Esse worker edita a pasta atual e recebe as correções nas rodadas seguintes. O modelo e o esforço do worker são definidos por `--model` e `--effort`, com padrão `gpt-6-luna` e `medium`. As preferências individuais das contas continuam valendo.

As contas são reservadas por turno. Participantes simultâneos usam identidades distintas. Quando não há vaga, o controlador aguarda e tenta novamente dentro do prazo. Use `--parallel 1` para execução sequencial. Não há vínculo permanente entre bot e conta. Se o adaptador estiver ausente, o Orca recebe apenas o identificador temporário da tarefa.

- `vibegateway-cli goals list` lista objetivos locais.
- `vibegateway-cli goals status ID` mostra etapa, memória, verificações e histórico.
- `vibegateway-cli goals pause ID` impede novos envios após a etapa em andamento. Turnos enviados podem terminar.
- `vibegateway-cli goals note ID 'Preserve o contrato público'` substitui a orientação para os próximos turnos.
- `vibegateway-cli goals resume ID` retoma um objetivo pausado ou bloqueado. O prazo inclui as pausas.
- `vibegateway-cli goals recover` recupera controladores interrompidos. Isso também ocorre quando o adaptador inicia um novo processo de chat. Um turno já iniciado sem resultado confirmado não é reenviado automaticamente. Confira a sessão no Orca em caso de bloqueio.

O controlador exige código de saída zero e a primeira linha `APROVADO` do revisor. Se uma condição falhar, inicia outra rodada com os relatórios e os últimos resultados. Os limites de tempo, turnos e rodadas restringem novos envios. Eles não medem tokens ou valores financeiros. O teste tem limite de 120 segundos. Uma rodada completa usa nove turnos incluindo a síntese se aprovada.

O comando de aceite é executado localmente com as permissões do usuário, fora do sandbox do agente. Use somente projetos e testes confiáveis, de preferência com critérios externos ao diretório editável. Não inclua segredos nos argumentos ou na saída. O objetivo, as orientações e trechos dos relatórios e dos testes são compartilhados com os participantes. O estado e os convites ficam em `$XDG_DATA_HOME/vibegateway-native/orca/goals` ou `~/.local/share/vibegateway-native/orca/goals` e podem conter dados privados.

### Orquestração por projeto · Native 0.47 e CLI 0.3

Abra **Integrações → Orca IDE → Orquestração** e escolha a pasta local. Configure os testes como uma lista de argumentos, por exemplo `["python3","-m","unittest","discover"]`. A configuração fica fora do repositório e vale para a pasta exata e o perfil local do Orca. A CLI usa a pasta atual.

```bash
vibegateway-cli goals configure --strategy auto --turns 30 --minutes 60 --check python3 -m unittest discover
vibegateway-cli goals preview 'Implemente a API, interface e testes'
vibegateway-cli goals preview 'Monitore continuamente as falhas dos testes'
vibegateway-cli goals dashboard
```

Em um chat Codex local do Orca, escreva o pedido diretamente. A prévia usa as mesmas regras de texto do chat. `auto` mantém perguntas e mudanças pequenas no chat, usa workers para frentes independentes, sugere squads para três ou mais áreas e seleciona bots para pedidos como “Objetivo contínuo” ou “Implemente continuamente até passar nos testes”. A prévia informa a intenção antes de consultar as contas. As estratégias `individual`, `workers`, `squads` e `bots` ajustam o modo dos pedidos de trabalho. `/multiagent 2 tarefa` mantém a seleção manual. Uma equipe automática pode diminuir ou executar no próprio chat. Um número manual ou um pedido explícito de squads exige o mínimo solicitado.

Os bots Codex ativos reconhecidos pelo nome são VG Coordenação, VG Revisão, VG Pesquisa, VG Arquitetura, VG Desenvolvimento, VG QA e VG Segurança. São obrigatórios os dois primeiros. Para usar nomes próprios, configure o conjunto com `--bot coord=Nome --bot review=Outro` antes de `--check`. Para propor um bot ausente, peça em um chat de bot local que execute `vibegateway-cli goals offer research`, aceite o cartão no Orca e abra o Home. Use bots dedicados quando os projetos precisarem de históricos separados.

`goals start` e **Iniciar com bots** iniciam diretamente um objetivo com bots. O último resumo aprovado da pasta entra na memória do próximo objetivo. Dois objetivos da mesma pasta aguardam sua vez. `--cycles 2 --interval 15` repete uma entrega aprovada depois de 15 minutos. O padrão é um ciclo. Cada ciclo tem seu limite de rodadas. O prazo e os turnos são compartilhados por todos os ciclos. `goals reset` remove a estratégia salva da pasta e preserva o histórico e as execuções já iniciadas. Acompanhe o resultado pelo ID do objetivo. Um recibo de registro indica apenas que o supervisor foi iniciado.
