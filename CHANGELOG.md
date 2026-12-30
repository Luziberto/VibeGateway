# Histórico por edição

Cada edição tem numeração própria. As notas do Native de 0.43.0 a 0.46.0 registram as etapas incorporadas ao código da 0.47.0. Os binários de `release/` ficam fora do Git.

## Native 0.47.0

- O painel de [orquestração por pasta](native/README.md#orquestração-por-pasta--047) permite configurar a estratégia, visualizar a divisão do trabalho e acompanhar atividade, memória e histórico de equipes.
- O Orca pode iniciar objetivos a partir de uma mensagem comum. O controlador organiza a fila por projeto, limita os ciclos e escolhe contas disponíveis a cada turno.
- Para usar os novos comandos, atualize a integração no painel e abra novos chats depois de concluir os turnos atuais.

## Native 0.46.0

- Objetivos persistentes com bots do Orca e um agente de programação. O controlador reserva contas por turno, executa o comando de aceite e solicita revisão.
- Os limites de rodadas, turnos e duração controlam novos envios. Objetivos interrompidos podem ser recuperados.

## Native 0.45.2

- O adaptador verifica a Run e os estados das tarefas antes da síntese. O coordenador recebe o resultado da conferência sem o identificador da Run e valida as entregas nos worktrees.

## Native 0.45.1

- O líder de Qualidade pode criar e editar os testes que o pedido lhe atribui. Pedidos de revisão sem edição continuam restritos à análise.

## Native 0.45.0

- Squads automáticos com tarefas pai, dependências e estados na Run nativa do Orca. Os chats de especialistas, líderes e coordenador mantêm reservas individuais até a síntese.
- O modo numérico continua com uma equipe. A seleção automática respeita o limite de agentes e a disponibilidade de contas distintas.

## Native 0.44.2

- Cadastro automático da skill multiagent ao instalar ou atualizar a integração do Orca.
- Reconhecimento da seleção pelo menu de skills nos modos manual e automático.

## Native 0.44.1

- Botões de provedores com largura ajustada ao texto e formulário responsivo em uma ou duas colunas.

## Native 0.44.0

- Equipes de chats Codex no Orca por comando manual, seleção automática ou detecção opcional de pedidos de implementação.
- Reserva de uma identidade por participante até o fim da revisão, com espera pela própria cota.
- Configuração do limite de agentes, worktrees e revisão em Integrações → Orca IDE.

## Native 0.43.0

- Provedores de IA opcionais para novas conversas locais no Orca e Codex Desktop, com catálogo incorporado e chaves no Secret Service.
- Reservas por grupo de cota, limites locais e troca de conta antes do início da resposta.
- Histórico externo isolado por conversa e identificação de conta e modelo no painel de agentes ativos.

## Native 0.42.0

[Manifesto Rust](native/Cargo.toml) · [Guia Linux](native/README.md)

- Painel Linux com bandeja, janela separada e monitoramento de cotas.
- Cadastro de perfis, prioridade por projeto e integração com Codex Desktop pelo Bridge.
- Servidores SSH, agentes ativos e recuperação de tarefas do Orca em espera por cota.

## CLI 0.3.0

- `goals configure` salva a estratégia da pasta atual. `goals preview` mostra se o pedido usará um chat individual, agentes em paralelo, equipes ou bots.
- `goals dashboard` exibe a atividade do projeto. `goals offer` propõe um bot e `goals reset` remove a configuração sem apagar o histórico.
- Os novos comandos exigem o adaptador do Native 0.47.0. Atualize com `vibegateway-cli orca install` a partir do pacote 0.3.0.

## CLI 0.2.0

- O comando [`goals`](cli/README.md#objetivos-com-bots-nativos-do-orca) permite iniciar, listar, pausar, orientar e retomar objetivos. Use `goals status ID` para conferir os resultados e o histórico.
- Requer o adaptador do Orca do Native 0.46.0 ou posterior.

## CLI 0.1.0

[Guia do terminal](cli/README.md)

- Menu interativo com perfis isolados, login por navegador ou dispositivo e barras de saldo.
- Instalação do adaptador Orca, acompanhamento de reservas e agentes ativos.
- Comandos diretos e saída JSON para consultas.

## Web e Electron 0.1.0

[Manifesto npm](package.json) · [Guia Web e Electron](docs/web-desktop.md)

- Painel Vue com atividade por dia, uso por janela e busca de conversas.
- Serviço Node.js com conexão local ao Codex App Server.
- Acesso pelo navegador em loopback ou pelo Electron com IPC e bandeja.
