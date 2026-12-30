---
name: multiagent
description: "Orca e VibeGateway — abre chats Codex independentes com uma conta por agente. Use multiagent 2 tarefa ou multiagent auto tarefa."
---

# Equipe do VibeGateway

O adaptador local do VibeGateway interpreta o pedido antes de encaminhá-lo ao modelo. O número indica quantos agentes devem trabalhar além do coordenador.

- Para escolher as tarefas, use `multiagent 2 Criar a API || Testar a API`.
- Para dimensionar a equipe, use `multiagent auto Implementar busca com interface e testes`.
- Use um chat Codex local persistente no Orca. É necessária uma conta livre e distinta por agente e outra para o coordenador.

Se esta instrução chegar ao modelo sem a distribuição do Gateway, não lance outros agentes, não use subagentes internos e não reenvie o pedido. Avise que o adaptador não reconheceu a chamada. Oriente a verificar o comando Codex no Orca e usar o texto sem barra em um novo chat.
