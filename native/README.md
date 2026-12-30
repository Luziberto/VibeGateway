# VibeGateway Native para Linux

Esta edição usa um serviço Rust com KSNI e uma janela separada em Wry, GTK 3 e WebKitGTK 4.1. O painel Vue é incorporado ao executável da janela. O processo residente fala JSON-RPC via stdio com uma instância dedicada de Codex App Server e não abre porta HTTP. O Electron e o servidor web continuam disponíveis para uso separado.

[← VibeGateway](../README.md) · [Primeiros passos](#usar) · [Perfis](#cadastro-independente-de-perfis) · [Prioridade](#ordem-de-prioridade) · [SSH](#servidores-ssh-no-linux) · [Compilação](#desenvolvimento)

## Idioma do painel · 0.21

O painel abre em inglês por padrão. Em **Preferences → Language**, escolha English, Português (Brasil) ou Español. A interface muda na hora. Use o botão de salvar preferências no idioma escolhido para manter a seleção ao reabrir o painel.

## Cliente automático no Linux · 0.20

A janela do Gateway escolhe o último perfil com saldo confirmado na ordem padrão. Mantém esse perfil enquanto ele puder enviar. O servidor continua escolhendo o primeiro disponível na ordem do projeto. A seleção do cliente vale para esta janela e não altera o login global do Codex.

Em repouso, o bridge consulta a conta ativa a cada minuto. Se todas esgotarem, repete a busca a cada 30 segundos ou perto da renovação prevista. O tempo das consultas se soma ao intervalo. Uma leitura inconclusiva não comprova a renovação. O painel mostra o estado do cliente local e SSH.

O bridge aguarda a conclusão dos turnos antes de notificar a troca. O Desktop pode mostrar a tela inicial brevemente. O bridge solicita a retomada da última conversa persistente na mesma janela Linux usando o link da conversa.

Nas janelas iniciadas pelo Gateway 0.20, um processo local usa o canal privado do Electron para preservar o texto, as menções de arquivo, a seleção, o cursor e a ordem dos anexos. O Gateway guarda a cópia em memória por até dois minutos, sem usar a área de transferência, abrir uma porta de rede ou enviar o rascunho pelo SSH. A proteção depende dos marcadores de interface do Codex Desktop e pode precisar de ajustes em versões futuras.

O processo confere a conversa ativa antes da captura e da restauração. Se houver outro texto no destino, ele não o substitui. Quando a captura falha, o painel indica a troca adiada e o bridge tenta novamente. Imagens PNG, JPEG, WebP e GIF incorporadas são guardadas em memória até o limite conjunto de 32 MiB em base64. Arquivos e pastas são referências locais. Devem permanecer no mesmo caminho, acessíveis à janela e sem substituição. A janela SSH também usa o editor local. A restauração não transfere arquivos para o Debian. O Gateway adia a troca quando não consegue reconhecer o conteúdo. Alterações posteriores nos arquivos, a navegação para outro chat ou o encerramento da janela podem impedir a recuperação. Para testar a recusa de conversas incorretas e de editores ambíguos, execute os testes de interface em `tests/draft.spec.ts`.

Nos testes reais, indique dois IDs de perfil diferentes nas variáveis de ambiente VG_TEST_SOURCE e VG_TEST_TARGET. Os testes opcionais em `tests/client_live.py` usam perfis reais previamente configurados, uma conversa sintética e uma mensagem curta. Execute com Python em modo isolado, sem argumentos para o modo local, com `--ssh` para perfis do Debian ou com `--central` para os perfis centrais via SSH. O teste disponibiliza o segundo perfil após iniciar a conversa e não altera os números da cota.

## Usar

Para Linux x86-64 com glibc 2.39 ou posterior, GTK 3 e WebKitGTK 4.1. A bandeja requer StatusNotifierWatcher. Os alertas usam notify-send. O AppImage usa as mesmas bibliotecas do sistema e requer FUSE para a montagem. Em máquinas sem FUSE, extraia o tar.gz e execute AppRun. Mantenha juntos os quatro executáveis de usr/bin. No pacote Debian, o comando é vibegateway-native.

1. Em **Contas e cotas**, use **Sincronizar perfis** para importar contas e projetos.
2. Em **Contas e cotas**, arraste os cartões na visualização **Prioridade**. Para personalizar a ordem de um projeto, abra **Ordenar perfis**, escolha o projeto em **Aplicar ordem a** e clique em **Salvar ordem**.
3. Clique em **Abrir Codex Desktop** para trabalhar. As conversas e os históricos ficam no Desktop. O painel nativo não oferece regras por conversa.
4. Em **Integrações**, o monitor local opcional consulta o consumo da conta do Codex CLI. Em **Preferências**, configure alertas, bandeja e inicialização automática.

## Visão geral e conta do cliente (0.12.0)

O cartão **Cliente** mostra o login do Desktop conectado ou o perfil selecionado para a próxima abertura. **Servidor** mostra os perfis que processam respostas agora. Em repouso, identifica separadamente o último envio. Até o primeiro envio, o campo do servidor fica sem leitura. O arquivo privado `routes.json` contém perfis, contas, cotas, projetos e horários, sem IDs de conversa ou conteúdo de mensagens.

Os cartões de saldo abrem **Contas e cotas** com o filtro correspondente. A média por janela considera cada cota válida uma vez, mesmo que vários perfis usem a mesma cota. **Com saldo** inclui os de saldo baixo. A situação considera a menor disponibilidade das janelas válidas de cinco horas e semanal. Com a visão geral ou a tela de contas visível, a consulta periódica atualiza os perfis importados sem reindexar projetos. O painel também recebe leituras do Bridge e reconsulta as cotas após os horários de renovação. Em Servidores SSH, a atualização automática ocorre a cada 90 segundos enquanto o painel estiver visível e sem edição pendente. Use **Sincronizar perfis** para atualizar todos os perfis, inclusive os ociosos.

Para usar uma conta importada como cliente, feche o Desktop do Bridge, desconecte o monitor local se estiver ativo e abra **Integrações → Conta do cliente**. Escolha um perfil, clique em **Trocar cliente** e depois em **Abrir Codex Desktop**. O perfil fornece o CODEX_HOME e suas configurações locais. A escolha persiste entre aberturas e não altera as regras dos projetos. **Padrão do Codex** restaura o ambiente original do Gateway.

## Servidor independente para o Desktop (0.7.0)

O VibeGateway supervisiona um processo do Codex App Server oficial. O Desktop pode fechar e reabrir sem encerrá-lo. A conexão é local, por WebSocket em um socket Unix privado, sem porta TCP. O monitor local do painel continua usando seu próprio processo.

Escolha um perfil já conectado do VibeGateway. Use o mesmo CODEX_HOME e XDG_DATA_HOME nos dois terminais. Para o tar.gz extraído, use `./AppRun` no lugar de `vibegateway-native`. Para o AppImage, use o caminho do executável.

No primeiro terminal, substitua ID pelo diretório do perfil e aguarde `"ready":true`.

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/ID/codex-home"
vibegateway-native --server
```

No segundo terminal, abra o Desktop.

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/ID/codex-home"
vibegateway-native --server-status
vibegateway-native --desktop-server
```

O modo `--desktop-server` exige o servidor independente. O botão **Abrir Codex Desktop** e a opção `--desktop` detectam o servidor ao iniciar e mantêm o modo anterior com processo dedicado quando ele estiver ausente. O Desktop conectado ao servidor usa outro diretório visual e reutiliza a autenticação do CODEX_HOME. Para trocar de servidor após reiniciá-lo, feche o Desktop conectado e abra-o novamente.

Compare `codexPid` em `--server-status` e `--status` para verificar a conexão. Com o Desktop fechado, apenas o primeiro deve continuar pronto. Para encerrar o servidor, termine os turnos e pressione Ctrl+C no primeiro terminal. Não há inicialização automática deste servidor.

## Codex Desktop pelo Bridge

Em **Integrações**, clique em **Abrir Codex Desktop** e aguarde **Bridge conectado**. Converse no aplicativo oficial. Ele usa a pasta e as permissões escolhidas nele. O painel pode continuar desconectado.

Inicie o VibeGateway com o CODEX_HOME que reúne as sessões de login desejadas. O Desktop compartilha o login e o histórico desse diretório e usa um perfil visual separado. A instalação Linux esperada inclui `/usr/lib/chatgpt/ChatGPT` e `/usr/lib/chatgpt/resources/codex`.

Para iniciar diretamente na raiz do repositório, execute `native/target/release/vibegateway-bridge --desktop`. Consulte `--status` no mesmo ambiente. O Bridge encaminha JSON-RPC entre stdio e o App Server oficial por WebSocket em um socket Unix privado. O arquivo bridge.json contém os identificadores de processo, o estado e os contadores de eventos da conexão. Os contadores reiniciam com o Bridge. O Codex gerencia o histórico.

## Memória

| Opção | Com a janela fechada |
| --- | --- |
| Continuar em segundo plano | O processo da janela é encerrado. O serviço mantém o Codex conectado e atualiza o consumo aproximadamente a cada minuto. |
| Economizar memória na bandeja | Após terminar as tarefas, o serviço encerra seu Codex ocioso. A consulta de limites fica suspensa. Ao reabrir, o serviço verifica a identidade antes de retomar o monitor. |
| Notificações de consumo | Mantém a conexão para poder alertar. Tem prioridade sobre a economia. |
| Segundo plano desativado ou bandeja indisponível | O aplicativo encerra ao fechar, aguardando tarefas em andamento. |

O modo de economia vem desligado. A preferência de projeto e as opções da bandeja ficam em $XDG_CONFIG_HOME/vibegateway-native ou ~/.config/vibegateway-native. O socket privado da instância aceita apenas mostrar, fechar a janela e sair. A opção de iniciar junto com o sistema usa XDG Autostart e não solicita login automaticamente.

O painel usa composição por software para reduzir a memória medida nesta máquina. Para comparar com o padrão do WebKit local, defina VIBE_USE_GPU=1. O consumo do serviço não inclui o modelo, o processo Codex, a montagem do AppImage ou outros clientes.

## Desenvolvimento

Na raiz do repositório, instale as dependências npm com npm ci. Use Rust 1.92 ou superior com Cargo, pkg-config, compilador C, GTK 3 e WebKitGTK 4.1 de desenvolvimento.

- npm run native compila o Vue e os quatro executáveis em modo release e abre o painel.
- npm run test:server valida dois clientes consecutivos, o mesmo ID de chat, o bloqueio de instâncias duplicadas e o encerramento do servidor com modelo simulado.
- npm run test:bridge valida dois turnos e a retomada do chat com a CLI do Desktop e um modelo local simulado, sem usar a conta real.
- npm run test:native testa o adaptador com uma CLI simulada, depois usa uma compilação de teste para validar o painel, fechar, medir a memória PSS e reabrir na tela de preferências em um perfil XDG temporário. Requer Linux com bandeja ativa.
- VIBE_CHECK_LOCAL=1 npm run test:native acrescenta consultas à conta real, sem prompts. Para testar suspensão, inclua VIBE_CHECK_SLEEP=1.
- npm run package:native recompila sem a instrumentação e gera os pacotes em release/. Requer GNU tar, ar e xz. O AppImage também requer mksquashfs e um runtime AppImage x86-64 fornecido em APPIMAGE_RUNTIME ou no cache do electron-builder indicado em package.sh.
- bash tests/native-package.sh valida o ciclo da janela usando o conteúdo extraído do AppImage em um ambiente de configuração temporário.

Os comandos --close e --quit controlam somente a instância nativa do mesmo usuário. --background inicia o serviço sem janela se houver bandeja. VIBE_PROJECT define o diretório inicial para testes ou uso local.

## Contas locais e perfis isolados

Em **Contas e cotas**, a seção **Contas do Codex** consulta as sessões reais do App Server local, mesmo com o monitor local desconectado. A cada minuto, com a tela aberta, o serviço cria um cliente temporário com o mesmo CODEX_HOME e consulta a lista de sessões e a cota ativa. Cada novo login usa uma pasta privada onde o Codex salva a autenticação. O Gateway mantém o perfil base e não copia conversas.

- Escolha um **Nome da conta** ao adicionar um perfil. Para alterar um nome, clique no lápis em **Contas e cotas**. O nome fica no campo `label` do cadastro de perfis, separado do identificador e do e-mail. Perfis antigos usam a parte anterior ao @ e, se necessário, um número. Passe o mouse ou use Tab no ícone de interrogação para consultar o e-mail.
- Em **Contas e cotas**, clique em **Adicionar conta**. O método **Aplicativo oficial** abre outra janela do ChatGPT com pastas exclusivas para o Codex e o Electron. Entre nessa janela e permita que o navegador abra o aplicativo se solicitado. O Gateway valida a identidade pelo cliente oficial antes de cadastrar o perfil. Após a confirmação, você pode fechar a janela adicional. O Desktop original permanece conectado.
- Durante o cadastro pelo aplicativo oficial no Linux, o Gateway associa temporariamente `codex://` a um encaminhador do usuário. Ele entrega retornos como `codex://auth/callback` à janela do novo perfil após conferir o processo e a pasta do Electron. O aplicativo oficial valida o login. Outros links seguem para o aplicativo anterior. Evite iniciar dois logins pelo navegador ao mesmo tempo, pois a associação é compartilhada pelo usuário do Linux.
- Ao terminar, cancelar, expirar ou fechar a janela, o Gateway restaura a associação anterior, respeitando alterações manuais. O encaminhador não grava URLs ou códigos. Se o sistema não permitir a associação, use **Código do dispositivo**, que não muda o aplicativo padrão.
- Para usar `codex login --device-auth`, selecione **Código do dispositivo** antes de clicar em **Adicionar conta**. Copie o código e clique em **Abrir navegador**. Digite o código somente em `https://auth.openai.com/codex/device`. O Gateway espera até 30 segundos pelo código e até 15 minutos pela autorização. Se cancelar, o perfil temporário é descartado. Após um cadastro bem-sucedido, o seletor volta para **Aplicativo oficial**. Cada perfil confirmado fica em `$XDG_DATA_HOME/vibegateway-native/profiles` (por padrão, `~/.local/share/vibegateway-native/profiles`).
- **Ativar** solicita ao Codex a seleção da sessão e do espaço de trabalho correspondente. Finalize as tarefas, desconecte o monitor local e feche o Desktop iniciado pelo Bridge antes de trocar. O Gateway não detecta clientes independentes. Abra o Desktop novamente para conferir a conta e os chats disponíveis.
- Para desvincular um perfil, em **Contas e cotas**, escolha a lixeira e confirme em **Remover do Gateway**. Se for o perfil base, escolha outro em **Integrações** antes. Feche o Desktop do Bridge para que a sessão aberta não continue roteando para o perfil removido. O Gateway retira o perfil do cadastro, da ordem de consumo e do aquecimento. A pasta, os chats e o login do Codex permanecem intactos. Para vinculá-lo novamente, registre a pasta e sincronize os perfis.
- **Ocultar sessão local** só altera a visibilidade de uma sessão do Codex que não está cadastrada como perfil. Use **Mostrar sessões ocultas** para desfazer.

Os totais estimam frações livres por plano e janela. Somente a conta ativa fornece uma leitura atual. As demais mantêm a última leitura durante a visita à tela, com horário. Leituras vencidas ficam fora da soma. O saldo não é transferível. A troca é manual. A retomada de chats entre identidades depende das permissões do Codex e não foi validada com duas contas reais.

Para verificar a conta local sem enviar mensagens, execute `cargo test --release --locked --manifest-path native/Cargo.toml --bin vibegateway read_local_accounts -- --ignored --nocapture` na raiz do repositório.

## Cadastro independente de perfis

Sem cadastro, o painel usa a pasta padrão `~/.codex`. Para adicionar um perfil, escolha um ID exclusivo e a pasta do Codex onde a conta já está conectada. Para criar uma conta isolada, use os comandos abaixo na versão Linux instalada.

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/trabalho/codex-home"
mkdir -p -m 700 "$CODEX_HOME"
codex login
vibegateway-native --register-profile trabalho "$CODEX_HOME"
vibegateway-native --sync-profiles
```

No AppImage, substitua `vibegateway-native` pelo caminho do executável. O arquivo privado `~/.config/vibegateway-native/profiles.json` aceita uma lista `profiles` com os campos `id`, `home` e `name` opcional. Use caminhos absolutos e distintos. O campo opcional `backupRoots` indica pastas adicionais de recuperação com a estrutura `chats-*/ID/sessions`.

## Projetos do VibeGateway

A sincronização do painel e o comando `--sync-profiles` consultam contas, projetos e pastas, sem indexar conversas. O Bridge consulta os registros locais separadamente para manter a continuidade no Desktop. Projetos com nomes iguais ou pastas em comum são agrupados.

## Biblioteca no Desktop oficial (0.9.0)

Com a biblioteca já importada, feche a janela anterior do Desktop do Gateway e use **Abrir Codex Desktop**, `--desktop` ou `--desktop-server`. Para a primeira importação, execute `--sync-profiles`. Sem o índice, o Bridge mantém a sessão normal. A abertura direta do aplicativo oficial não passa pelo Bridge.

O Bridge consulta os perfis importados que continuam cadastrados e o perfil ativo. Reúne projetos por nome ou pasta, elimina IDs repetidos e separa os arquivados. A busca permite localizar chats que a barra lateral recolhe. A listagem usa os metadados do SQLite local, com atualização após eventos e na próxima consulta inicial depois de 30 segundos. Consultas explícitas da conta atual continuam no servidor principal.

O histórico é aberto pelo perfil de origem. A ordem do projeto define o perfil de cada envio. Servidores auxiliares são iniciados sob demanda e encerrados com a conexão do Desktop. Se outra instância mantiver o chat aberto, libere-o nela e use **Retry**. Um perfil desconectado precisa ser autenticado na origem.

Quando só há um backup JSONL, a primeira leitura do histórico valida o ID e restaura uma cópia na pasta de sessões original, sem substituir arquivo existente. O backup permanece intacto. O Bridge não copia credenciais. Para testar a paginação, o roteamento e a restauração sem contas reais, execute `/usr/bin/python3 -I -B tests/desktop_library.py` na raiz do repositório.

## Ordem de prioridade

Na visualização **Prioridade**, arraste um cartão sobre outro ou use as setas para cima e para baixo com o foco no número da conta. No toque, arraste pela alça ao lado do número. Esc cancela o arraste. A ordem padrão é salva ao soltar e vale para o próximo envio. Contas ocultas pelos filtros mantêm suas posições. Ordens personalizadas continuam valendo.

Em **Contas e cotas**, abra **Ordenar perfis** para configurar a ordem padrão, os envios sem projeto ou a ordem de um projeto. A ordenação visual por nome, saldo ou horário de leitura não muda o consumo. Todos os perfis participam. A ordem inicial segue o cadastro e mantém as preferências antigas no início da lista. Novos perfis entram no final. A ordem de cada projeto usa o nome mesclado e fica em `failover.json` junto de `library.json`. Escolha **Usar ordem padrão** para remover uma personalização. O plano e a organização identificam a conta. As antigas restrições por workspace e listas de permissão deixam de valer nesta versão.

Antes de cada envio, o bridge consulta os perfis em ordem e usa o primeiro com saldo confirmado. Uma conta que recuperou saldo volta a ser usada no próximo envio, sem interromper a resposta atual. Uma cota esgotada compartilhada pelo mesmo usuário no mesmo workspace é consultada apenas uma vez. O login do cliente pode ser diferente da conta que processa a mensagem.

A conversa pode passar entre contas pessoais e empresariais. O bridge mantém o ID e copia o histórico JSONL, incluindo resultados de ferramentas, para o perfil de destino. No retorno, a cópia antiga precisa corresponder integralmente ao início do histórico atual. O bridge não sobrescreve históricos divergentes. Sem destino compatível o envio pode ser interrompido.

Uma falha terminal `usageLimitExceeded` durante a execução pode iniciar uma única continuação automática a partir do histórico salvo. O pedido de continuação orienta o modelo a conferir o estado antes de repetir ações. Não há garantia de execução única de operações externas. Falhas de rede ou limites transitórios não disparam repetição automática. Para verificar o roteamento local sem usar contas reais, execute `/usr/bin/python3 -I -B tests/desktop_library.py`.

## Servidores SSH no Linux

A versão 0.13 usa o alias OpenSSH `debian-local` com chave do host já conhecida e autenticação sem interação. A estação executa o controlador e o painel. O Debian precisa de Python 3, Codex em `~/.local/bin/codex` e perfis autenticados com banco de sessões em `~/.codex` ou `~/.codex-*`. Consultas usam Python temporário via stdin. Cada perfil utilizado abre seu próprio Codex App Server via SSH. O daemon habitual permanece independente.

1. Em **Servidores SSH**, clique em **Atualizar cotas**. Organize a lista e clique em **Salvar ordem**. Use uma pasta absoluta para personalizar o projeto no Debian. A regra da pasta mais específica vale para as subpastas.
2. **Testar ordem** consulta cotas e executa a seleção sem enviar prompt. Se a principal tiver saldo, o teste pode escolher a própria principal.
3. **Abrir Desktop via SSH** inicia uma janela dedicada. Use caminhos do Debian. Seletores de arquivos nativos e recursos como Local Work podem depender do ambiente e do login locais.
4. O painel distingue o cliente do perfil usado no último envio. A ordem pode mudar com a janela aberta. Reabra janelas de versões antigas para atualizar o bridge.

O controlador mantém metadados e regras em `$XDG_DATA_HOME/vibegateway-native/ssh/debian-local` (por padrão, em `~/.local/share`). O login de cada perfil permanece no Debian. Uma retomada pode copiar o histórico entre perfis no próprio Debian. Histórico incompatível ou destino já ocupado podem impedir a retomada. A conexão depende da estação e do SSH.

Valide sem rede com `python3 -IB tests/ssh_controller.py`. Após compilar o bridge e atualizar cotas, o teste opcional `python3 -IB tests/ssh_live.py` requer uma conta esgotada e saldo em `VG_TEST_TARGET`. Ele abre uma conversa de teste no Debian sem enviar mensagem.

### Continuação na versão 0.14

Quando o Codex identifica o limite de uso durante uma resposta, o bridge tenta retomar uma vez. Durante a troca, mantém os identificadores da resposta e do texto em transmissão para o cliente. O servidor da reserva recebe o histórico e, se houver texto parcial, os últimos 4096 caracteres já exibidos como referência. A continuação é gerada pelo modelo e pode haver pausa, repetição ou variação. Os turnos internos podem aparecer separadamente no histórico recarregado. Se a troca falhar, o cliente recebe a falha terminal. A troca exige que a janela tenha iniciado com o bridge atualizado.

Os dois testes abaixo consomem cota e criam conversas sintéticas no Debian. Mantêm as regras de teste em uma pasta local temporária.

- `python3 -IBu tests/ssh_continuity.py` simula uma leitura de saldo desatualizada e espera uma recusa real em `VG_TEST_SOURCE`, com continuação em `VG_TEST_TARGET`.
- `python3 -IBu tests/ssh_continuity.py --stream` interrompe uma geração real em `VG_TEST_SOURCE`, converte a interrupção em evento de cota no teste e verifica a sequência completa e o contexto em `VG_TEST_TARGET`.

### Contas centrais na versão 0.15

Em **Servidores SSH → Contas do VibeGateway**, atualize as cotas, defina a ordem, salve e teste. O painel consulta os perfis ChatGPT configurados no VibeGateway da estação. O modo **Contas do Debian** mantém suas próprias regras e janela. 

Todos os perfis conectados da origem escolhida podem fornecer acesso ao alias `debian-local`. O controlador inicia o Codex oficial local no perfil escolhido, consulta a autenticação por RPC privado e envia o token de acesso ao App Server remoto pelo SSH com verificação estrita de chave. O recurso experimental `chatgptAuthTokens` usa o armazenamento `ephemeral`. A senha e o arquivo de autenticação ficam na origem. O Debian recebe uma credencial de acesso válida, portanto use somente um host sob seu controle. A renovação depende do Codex local e da estação conectada. Se o login local expirar ou a identidade mudar, revise a autorização no servidor principal.

O histórico central permanece em `~/.local/share/vibegateway-codex/<perfil>` no Debian. A janela, os metadados e as regras locais ficam na subpasta `central` da conexão. A seleção não migra históricos das contas cadastradas no Debian. Para usar a CLI nesse modo, defina `VIBEGATEWAY_CENTRAL=1` ao invocar o bridge. O teste opcional `python3 -IBu tests/ssh_central_live.py` usa três mensagens sintéticas e regras temporárias para verificar a ida e volta entre VG_TEST_SOURCE e VG_TEST_TARGET com o mesmo histórico. A opção `--central` usa perfis centrais e envia uma mensagem curta. Os testes consomem cota.

### Barra lateral compartilhada no Desktop local

Ao abrir o Desktop pelo Gateway, o Bridge consulta os perfis importados e atualiza os atalhos da barra lateral do cliente antes de iniciar o Electron. O arquivo de preferências do cliente recebe nomes, caminhos, ordem e vínculos de IDs. Os projetos e as conversas continuam nos bancos de origem. Não há cópia dos arquivos de sessão para listar os chats.

Projetos já vinculados por pasta mantêm seus atalhos. A ordem personalizada e os vínculos SSH existentes são preservados. Conversas sem projeto continuam na lista sem projeto e as arquivadas continuam no arquivo. A próxima abertura pelo Gateway atualiza as referências de projetos criados ou removidos em outros perfis. Abrir o aplicativo diretamente fora do Gateway não inicia o Bridge compartilhado.

### Aquecimento semanal automático (0.23.0)

Em Preferências, marque **Aquecimento semanal automático** e salve. A opção começa desativada. O serviço local verifica as contas importadas ao ativar e a cada hora enquanto estiver em execução. Isso inclui perfis ocultos no painel. Para manter a verificação com a janela fechada, habilite o funcionamento em segundo plano.

O Gateway compara duas leituras de cota separadas por oito segundos. Se o uso semanal é zero e a previsão de renovação se desloca junto com a hora da consulta, envia uma solicitação temporária ao Codex. Esse critério é uma heurística. O ping consome tokens e também pode iniciar a janela de cinco horas. Duas novas leituras verificam se a data ficou fixa.

O arquivo warmup.json ao lado de library.json guarda o resultado por identificador de cota, sem conteúdo da conversa. O serviço reserva a tentativa antes de enviar. Se não confirmar a renovação, aguarda sete dias para evitar novas cobranças por repetição. Desativar e salvar impede novos envios. Testes locais sem consumo de cota em tests/warmup.py.

Na versão 0.24.0, a primeira cota elegível testa o GPT-5.6 Luna com esforço baixo. Se a renovação ficar fixa e o modelo responder OK, o serviço continua usando Luna. Se a previsão continuar avançando, outra verificação precede uma única tentativa com GPT-6.3 Astra. Em caso de timeout ou leitura inconclusiva, o serviço evita repetir o envio imediato. As demais cotas usam Astra enquanto houver tentativa inconclusiva ou fallback registrado. O campo model em warmup.json identifica o modelo solicitado para cada tentativa mais recente e fallback indica se o Astra foi acionado após o Luna.

### Modelo e desempenho por perfil local (0.25.0)

Em **Contas e cotas**, abra **Modelo e desempenho** no perfil importado. Modelo, esforço e velocidade começam em **Herdar do cliente**. Salve para aplicar ao próximo envio pelo Bridge da versão 0.25.0 ou superior. **Herdar tudo** e **Salvar preferências** removem a personalização. A configuração vale por perfil do VibeGateway e fica em model-preferences.json ao lado de library.json.

A lista vem do catálogo local do perfil. Se o modelo for herdado, uma opção incompatível com o modelo recebido é ignorada. Se o modelo for fixo e não aceitar o esforço herdado, o Gateway usa o último nível da lista de esforços suportados. Se não aceitar a velocidade herdada, usa Standard. Fast pode aumentar o consumo. O painel mostra os parâmetros do último envio aceito por perfil durante a sessão do Bridge. O servidor pode ajustar o processamento posteriormente.

A cada troca, o Gateway aplica as preferências do destino sobre o pedido original do cliente. As preferências não alteram o aquecimento semanal nem os perfis remotos do modo SSH.

## Provedores de IA · 0.43

Esta integração experimental atende aos chats locais do Orca e do Codex Desktop iniciados pelos adaptadores do Native. Ela usa o Codex App Server oficial e o Python do sistema. O [catálogo local](../shared/providers.json) inclui 35 configurações adaptadas do [FreeLLMAPI](../third_party/freellmapi/README.md), mais Ollama local, OpenAI, Gemini, DeepSeek e Anthropic. As entradas são endereços de API. A disponibilidade, o preço e as ferramentas dependem do modelo. O Gateway não consulta o serviço de catálogo do FreeLLMAPI.

1. Mantenha um perfil Codex local cadastrado para o cliente. No Orca, use **Integrações → Orca IDE → Atualizar integração** e reinicie os agentes depois de concluir os turnos. Para o Desktop, reabra pelo Gateway.
2. Em **Integrações → Provedores de IA**, adicione uma conta para um cliente e a pasta exata que ele envia em `thread/start`. Cadastre worktrees separadamente. Confira o endereço antes de informar a chave. Para uma API remota, use HTTPS, o chaveiro Secret Service e `/usr/bin/secret-tool` (libsecret-tools no Debian). Ollama local usa `http://127.0.0.1:11434/v1` e dispensa chave.
3. Informe o ID de um modelo instalado ou disponível na conta. Escolha **Chat Completions** para a API compatível com OpenAI ou **Responses** para um servidor que aceite diretamente os eventos do Codex. Salve e use **Consultar modelos** para ler `GET /models` e ajustar a seleção. Alguns provedores não oferecem essa rota. A consulta não testa inferência.
4. Use o mesmo grupo e os mesmos limites para credenciais com saldo compartilhado, inclusive entre clientes. Os contadores locais incluem tentativas de inferência. Zero desliga o respectivo limite. O limite por minuto usa uma janela móvel de 60 segundos. O diário reinicia à meia-noite UTC. Não representam o saldo oficial do provedor.
5. Ative apenas destinos autorizados a receber todo o contexto do projeto. A ordem do painel define a prioridade. Abra um novo chat persistente nessa pasta. Em **Agentes ativos**, confira conta e modelo. Para voltar ao fluxo padrão de novos chats, desative todas as contas dessa pasta e cliente.

### Execução e limites

Cada chat externo tem seu próprio perfil em `$XDG_DATA_HOME/vibegateway-native/providers/homes` e um adaptador temporário em 127.0.0.1 com porta aleatória e autenticação por token. A chave do provedor fica no chaveiro e é consultada pelo adaptador. A pasta padrão de dados é `~/.local/share`. A remoção da conta não apaga os históricos. Chats existentes mantêm sua origem. Reativar ou adicionar destinos para a mesma pasta e cliente pode compartilhar o histórico externo com esses destinos no próximo turno.

Cada turno reserva um grupo exclusivo por bloqueio de arquivo entre processos. Se todos estiverem ocupados, tente novamente depois. Em HTTP 429, 500, 502, 503 ou 504 antes da resposta, o adaptador coloca o grupo em espera e tenta outra conta habilitada. Não repete automaticamente uma transmissão parcial. O fluxo de contas ChatGPT continua com suas próprias reservas e recuperação. Não há transferência automática de conversas entre ChatGPT e APIs externas.

O modo Chat Completions traduz texto, imagens de entrada e chamadas de função. Ferramentas nativas específicas do fornecedor, itens de raciocínio e bifurcação de chats externos não têm equivalência garantida. Prefira Responses para modelos com suporte nativo. SSH, Web e Electron ficam fora dessa integração.

Após a compilação de release, execute na raiz `python3 -IB tests/providers.py` e `python3 -IB tests/provider_live.py`. O segundo teste usa o Codex oficial, perfis temporários e APIs simuladas em loopback. Para o painel, execute `npx playwright test tests/providers.spec.ts` após `npm run build`.

## Skill multiagent no Orca · 0.44.2

A instalação ou atualização da integração também cadastra a skill pessoal em `~/.codex/skills/multiagent/SKILL.md` e cria um link em `~/.agents/skills/multiagent` para os perfis isolados. Se já houver conteúdo personalizado, a instalação avisa e preserva o arquivo.

Abra um novo chat Codex pelo adaptador, digite `/multiagent` e escolha **$multiagent** em **Skills**. Após selecionar, escreva apenas os argumentos, por exemplo `2 Criar API || Testar API` ou `auto Criar busca com filtros e testes`. O Gateway reconhece a seleção do menu, a forma com barra e o texto sem barra. A seleção automática por mensagem comum continua opcional em **Integrações → Orca IDE → Equipes de agentes**.

## Objetivos com bots nativos · 0.46

Use [a CLI de objetivos](../cli/README.md#objetivos-com-bots-nativos-do-orca) na pasta do projeto para combinar bots persistentes com um worker Codex. O adaptador reserva a conta no início de cada turno e libera ao terminar. O controlador acompanha os testes, pede correções e mantém memória local entre rodadas.

## Squads automáticos no Orca · 0.45

Com a seleção automática ligada, envie por exemplo “Crie uma API, interface e testes para calcular o total do carrinho”. O adaptador identifica três ou mais áreas entre backend, interface, testes, revisão e documentação, ou quatro partes separadas por ` || `. Também aceita `multiagent auto Crie squads para revisar o carrinho`. O modo numérico mantém uma equipe única.

O Orca cria uma Run nativa com uma tarefa por squad e subtarefas por participante. O Gateway consulta `task-list --ready` antes de entregar cada tarefa. Cada líder aguarda os especialistas do próprio squad e recebe seus relatos e caminhos de trabalho. Os líderes trabalham em paralelo quando suas dependências permitem. O chat inicial consolida os resultados. Uma falha do especialista bloqueia o trabalho dependente. Os agentes usam chats Codex gerenciados pelo Gateway, sem terminais de `worker-start`.

Com quatro agentes e um coordenador são cinco contas. Os squads iniciais são Entrega e Qualidade. A partir de seis agentes entra Integração e com oito entra Confiabilidade. O limite é um teto e a quantidade depende do escopo. Se houver menos de quatro agentes disponíveis, a seleção automática mantém uma equipe quando possível. Pedir squads explicitamente exige pelo menos quatro agentes. Se a CLI recusar a orquestração, o Gateway interrompe a execução. A Run mantém títulos, identificadores de chat e estados. Após uma interrupção abrupta podem restar tarefas abertas.

## Equipes no Orca · 0.44

Em **Integrações → Orca IDE**, atualize a integração e abra um novo chat Codex local com o comando do Gateway. Use uma conta para o coordenador e de duas a oito contas distintas para os agentes. O limite inicial é quatro agentes. Contas duplicadas com o mesmo identificador de usuário não contam duas vezes.

| Mensagem no chat principal | Comportamento |
| --- | --- |
| `/multiagent 2 Crie a API e os testes` | Exige duas contas de trabalho livres além da conta principal. |
| `/multiagent auto Implemente login, interface, testes e revisão` | Escolhe o tamanho conforme escopo, limite e contas livres. |
| `Implemente um filtro de busca com testes` | Ativa a divisão por regras quando a opção automática está ligada. |

Também funciona sem a barra inicial se o cliente interceptar comandos. Para definir as funções explicitamente, envie por exemplo `multiagent 2 Criar a API de busca || Testar a API de busca`. Use espaços ao redor de `||`. O modo numérico exige uma parte por agente quando houver separadores. O modo automático distribui as partes entre as contas livres. Sem separadores, regras locais escolhem funções predefinidas, com base em palavras-chave e tamanho do pedido. A opção de iniciar automaticamente em mensagens comuns começa desligada. Perguntas e mensagens que não começam com os verbos reconhecidos seguem o fluxo normal.

Em **Equipes de agentes**, configure o limite, a criação de worktrees e a revisão final. Por padrão o Orca cria branches `codex/vg-…` a partir de HEAD, sem copiar alterações não commitadas. Worktrees e branches são preservados para conferência. Com a opção desligada, todos editam a mesma pasta. Use escopos separados para evitar conflitos. Cada agente recebe o texto original e seu papel, sem anexos nem histórico anterior do coordenador. Descreva o objetivo completo em uma mensagem de texto.

A CLI local do Orca deve estar disponível em `linux-orca-cli-shim/orca`. Apenas chats Codex locais persistentes são elegíveis. Perfis de APIs externas, terminais, SSH e subagentes internos ficam fora dessa modalidade. Não habilite uma rota externa para a pasta de uma equipe. O Gateway solicita chats independentes, valida as respostas da CLI e aguarda a reserva de todas as identidades antes de entregar o trabalho. Se o Orca abrir um terminal ou falhar, podem restar abas e worktrees sem tarefa. Não há repetição automática da abertura.

A exclusividade vale entre os chats gerenciados pelo adaptador local. Outros programas que acessam as mesmas contas ainda podem consumir saldo. Uma conta esgotada espera pela própria renovação. O coordenador recebe os últimos 6.000 caracteres de cada relato, o estado, a pasta e a sessão. Com revisão ligada, ele recebe a instrução de integrar mudanças compatíveis e testar, sem push nem merge automático. Com revisão desligada, apenas resume. Confira alterações parciais se um agente falhar.

O coordenador mantém as reservas até o fim da síntese. Interrompa o chat principal para cancelar o grupo. Se o coordenador cair, os participantes detectam a perda do bloqueio e tentam interromper os turnos. Reiniciar o Orca não recria uma equipe automaticamente. Os arquivos temporários privados em `orca/teams` podem conter prompts e resultados após uma queda. O painel **Agentes ativos** diferencia o coordenador dos agentes numerados.

Teste isolado na raiz com `python3 -IB tests/orca_team.py`. A CLI e o servidor de modelo são simulados, com processos independentes, bloqueios reais e worktrees Git temporários.

## Integrações e agentes ativos · 0.40

Em **Integrações**, conecte o Codex Desktop e configure o Orca. Para chats comuns, o Orca gerencia os agentes e worktrees. No modo de equipe, o Gateway coordena esses chats pela CLI local. O Gateway seleciona as contas, aplica as preferências de modelo e gerencia a troca por cota. Os worktrees e registros de execuções das versões anteriores permanecem no disco.

O painel **Agentes ativos** mostra cliente, conta, modelo informado e identificador curto da sessão enquanto o turno está em execução. Consultas de cota e chats ociosos não contam como agentes ativos. Os processos locais publicam os metadados em arquivos privados com bloqueio de processo. O painel ignora registros de processos encerrados. Os registros não incluem prompts, respostas ou credenciais.

Para ver o monitoramento em instalações anteriores, atualize a integração do Orca e abra novos chats. Para o Desktop, use o bridge atualizado na próxima abertura.

### Instalação

Em **Integrações → Orca → Configurar integração**, clique em **Instalar integração**. Também é possível instalar pelo terminal com `vibegateway --install-orca`. O executável permanece disponível após o fechamento da AppImage. Para atualizar uma instalação existente, use **Atualizar integração**.

1. No Orca, abra **Settings → Agents → Codex → Command**. Guarde o valor anterior e cole o caminho exibido pelo VibeGateway. Por padrão é `~/.local/share/vibegateway-native/orca/vibegateway-orca`. Use o caminho absoluto.
2. Escolha **Chat** para o agente Codex. Inicie novos chats em paralelo, de preferência em worktrees separados. O Orca gerencia os agentes e arquivos. A distribuição é por chat Codex local, não por ferramenta ou subagente interno. Terminais, outros provedores, servidores remotos e o histórico anterior do Orca ficam fora desse fluxo.
3. Em **Integrações → Orca**, acompanhe as reservas. O contador inclui consultas de saldo em andamento e a reserva breve do primeiro turno. Para desconectar, termine as tarefas e restaure o comando anterior no Orca.

O adaptador usa o Codex oficial em `/usr/lib/chatgpt/resources/codex`. Ele mantém os argumentos de inicialização do Orca nos processos de cada perfil. As chamadas auxiliares da CLI seguem para o binário oficial. O adaptador usa os perfis locais cadastrados, sem substituir o executável global, alterar a conta do Desktop ou abrir uma porta de rede. As contas e cotas continuam compartilhadas com os demais clientes. Os históricos ficam nos perfis usados e podem aparecer na biblioteca compartilhada. O Orca só retoma IDs registrados pelo adaptador. O mapa privado em `vibegateway-native/orca/threads` associa cada conversa ao perfil atual.

Ao abrir um chat, a prioridade segue as regras do projeto, inclusive para worktrees Git vinculados ao repositório principal. Uma reserva exclusiva por cota evita que dois agentes do adaptador escolham o mesmo saldo. Uma janela esgotada com renovação futura é ignorada. As demais exigem confirmação de saldo. Fora do modo de equipe, a reserva termina ao concluir o turno, após 15 segundos de espera pelo primeiro envio ou ao encerrar o processo. Ao iniciar um chat sem cotas livres, tente de novo quando outra estiver livre.

Os envios seguintes preferem a conta que já possui o histórico. Em caso de esgotamento, o adaptador tenta uma conta livre com saldo e histórico compatível. Se a cota acabar durante a resposta e nenhuma conta puder assumir, o painel exibe **Aguardando cota**. A próxima consulta ocorre após 15 segundos. O intervalo dobra até o máximo de dois minutos. Qualquer conta livre com saldo confirmado pode retomar a tarefa, inclusive a original. O VibeGateway salva a espera por cota dos chats locais em arquivos privados em `vibegateway-native/orca/waiting` na pasta de dados. O registro inclui os identificadores e a instrução para continuar, que pode conter os últimos 4.096 caracteres da resposta. A confirmação do novo turno ou o cancelamento remove o registro.

Ao reabrir o Orca, um agente que permaneceu em segundo plano volta a consultar as contas. Se o processo terminou, a integração reconhece o pedido de retomada do Orca. Mantenha o VibeGateway atualizado na bandeja para recuperar também chats que o Orca marcou como interrompidos sem retomar. Depois de 15 segundos o monitor pode solicitar a continuação no mesmo chat usando a CLI local do Orca. Nesse caso o histórico pode mostrar o aviso de interrupção e uma nova mensagem. A execução só prossegue após confirmação de saldo e compatibilidade do histórico. Essa recuperação depende dos eventos de reinício e das mensagens de interrupção do Orca, testados na versão 1.4.327. Não se aplica a chats removidos, temporários ou interrompidos manualmente. Para cancelar, interrompa o turno no Orca. A recuperação de uma conta não desloca um agente que já voltou a trabalhar. Confira eventuais efeitos externos de ferramentas após uma interrupção. Falhas genéricas não provocam reenvio. Conversas temporárias sem histórico persistido não permitem transferência de contexto.

Valide com `python3 -IB tests/orca.py`. O teste opcional `VG_ORCA_LIVE=1 python3 -IB tests/orca_live.py` usa a compilação release e abre duas conversas temporárias de leitura em contas reais, sem enviar turnos.


## Orquestração por pasta · 0.47

Em **Integrações → Orca IDE → Orquestração**, selecione o projeto, salve a estratégia e o comando de aceite e confira a prévia antes de enviar o pedido pelo Orca. A tela mostra as equipes, a atividade por conta abreviada, os limites e os resultados de cada etapa. O mesmo núcleo atende à CLI. Consulte [configuração, exemplos e limites](../cli/README.md#orquestração-por-projeto--native-047-e-cli-03).
