# VibeGateway

Painel local para gerenciar contas do Codex, projetos, cotas e conversas. A interface usa Vue 3, TypeScript e Vite. O serviço Node.js fala JSON-RPC por stdio com um processo próprio do Codex App Server.

## VibeGateway Native para Linux

Consulte o [cadastro de perfis](native/README.md#cadastro-independente-de-perfis) para configurar as contas. A edição [Rust + KSNI + Wry](native/README.md) reutiliza o painel Vue, libera a janela ao fechar e pode suspender o Codex ocioso. Execute npm run native para compilar e abrir ou use AppRun na pasta extraída do pacote nativo.

## Desktop Electron

Execute o AppImage em Linux x64 ou use o pacote Debian. Em **Conexão → Escolher pasta**, selecione um projeto confiável e clique em **Conectar Codex local**. O aplicativo começa desconectado. O chat requer o Codex CLI no PATH ou em ~/.local/bin e login do ChatGPT. O processo principal se comunica com a interface por IPC, sem iniciar o servidor HTTP. A interface usa isolamento de contexto, sandbox e uma ponte de comandos restrita.

Em **Preferências**, escolha o tema, o limite de alerta, notificações e comportamento ao fechar. A inicialização com o sistema é opcional e fica disponível no aplicativo empacotado. Mantenha o AppImage em um caminho fixo ao ativá-la. O menu da bandeja mostra o consumo real, permite reabrir a janela e encerrar o aplicativo. No Linux a detecção usa gdbus e StatusNotifierWatcher. Sem bandeja compatível o fechamento encerra o app.

Para economizar memória ao fechar, o aplicativo libera a janela e recria o painel ao reabrir. O serviço continua acompanhando a conta conectada. A janela permanece oculta em vez de ser liberada quando há um rascunho, um envio ou um carregamento. Para liberar toda a memória do aplicativo, use **Sair do VibeGateway** na bandeja ou desative **Continuar em segundo plano**. Ao sair, aguarde o término das tarefas.

### Desenvolvimento do desktop

Na raiz do repositório, instale com npm ci e execute npm run desktop. Use npm run package para empacotar no sistema atual. No Linux, o empacotador Debian pode precisar do pacote libxcrypt-compat para o Ruby do FPM. Os destinos configurados são AppImage e deb no Linux, NSIS no Windows e DMG no macOS. Somente os pacotes de Linux x64 foram gerados localmente.

Após npm run build:desktop, execute npm run test:desktop para validar a janela com perfil temporário. VIBE_CHECK_LOCAL=1 também consulta a conta real sem enviar mensagens. npm run test:memory mede PSS em Linux via /proc, somando os processos do aplicativo desconectado após três segundos em cada estado. As medições variam conforme o ambiente.

## Servidor web independente

Requer Node.js 22.13+ e npm. Para usar dados reais, instale a CLI oficial do Codex e entre com o ChatGPT. A versão testada foi a 0.174.0.

Na raiz do repositório, execute

```sh
npm ci
npm run build
npm start
```

Abra [o painel local](http://127.0.0.1:4173). O painel começa vazio até a conexão. Selecione **Conexão → Conectar Codex local** para usar o login da CLI. A conexão consulta os dados da conta. O envio de mensagens reais pode consumir cota.

Por padrão o projeto é a pasta atual. Para escolher outro projeto, use um caminho absoluto antes de iniciar.

```sh
VIBE_PROJECT=/caminho/do/projeto PORT=4173 npm start
```

O processo herda o CODEX_HOME do terminal. Confira o perfil com `codex login status`. Para trocar de perfil, finalize as tarefas e encerre o serviço com Ctrl+C antes de iniciar com o novo ambiente. Desconectar encerra o processo local do chat.

## Uso

- **Visão geral** conta sessões criadas por dia no horário local, nas 100 sessões mais recentes do projeto. As barras indicam consumo, não saldo. O painel atualiza a lista a cada 30 segundos quando visível e consulta limites com cache de um minuto.
- **Sessões** permite pesquisar com Ctrl+K ou Cmd+K, filtrar por estado e abrir chats. O histórico contém mensagens de texto e avisos, com 20 turnos por página. Não inclui o registro completo de ferramentas.
- **Nova conversa** abre o compositor quando o Codex local está conectado. O histórico continua no armazenamento oficial. Retomar um chat usa o mesmo identificador. Enter envia e Shift+Enter quebra a linha. A interface consulta as respostas parciais a cada segundo. Use o botão quadrado para solicitar a interrupção de um turno do gateway.
- **Preferências** guarda a densidade da lista e o alerta de uso no navegador. Ao atingir a cota, aguarde a renovação e confira o resultado anterior antes de continuar. Mensagens não são reenviadas automaticamente, inclusive em caso de timeout.

## Escopo e segurança do servidor web

Use somente em uma máquina pessoal confiável. O serviço escuta exclusivamente em 127.0.0.1 e valida Host, origem e cabeçalhos do navegador. Não há autenticação de usuários do sistema operacional. Outros processos locais podem acessar a API. Não publique a porta nem use proxy ou túnel para expô-la.

O painel não lê auth.json nem grava uma segunda cópia do histórico. O app-server gerencia a autenticação e a persistência. O gateway pede sandbox de leitura, sem rede para comandos e sem aprovações interativas. Isso não impede leituras fora do diretório do projeto nem substitui a revisão de extensões, MCP e permissões do perfil. Use apenas projetos e configurações confiáveis. O próprio Codex pode usar rede para consultar a conta e o modelo.

O filtro de projeto e de conta limita a listagem. Evite controlar a mesma sessão simultaneamente em vários clientes. O serviço não implementa rotação de contas, transferência de chats entre identidades, acesso remoto ou um servidor substituto para o Desktop.

## Verificar

```sh
npm test
npm run test:cli
npx playwright install chromium
npm run test:ui
```

O teste da CLI usa um diretório temporário e um servidor local de respostas simuladas. Os testes de interface exigem o painel ativo na porta 4173 e aceitam CHROMIUM=/caminho/do/chromium. O teste de falha de envio intercepta a API no navegador. Nenhum teste requer enviar mensagens pela conta real.
