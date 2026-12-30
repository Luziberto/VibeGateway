// The original turn stays in memory until the server confirms access to its exact ID.
use super::Status;
use anyhow::{bail, ensure, Context, Result};
use futures_util::{SinkExt, StreamExt};
use serde_json::{json, Value};
use std::{fs, io::Write, path::Path, time::Duration};
use tokio::{
    io::{AsyncRead, AsyncWrite},
    time::timeout,
};
use tokio_tungstenite::{tungstenite::Message, WebSocketStream};

fn selected(dir: &Path, thread: &str) -> Result<bool> {
    let bytes = match fs::read(dir.join("alternate.json")) {
        Ok(bytes) => bytes,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(false),
        Err(e) => return Err(e.into()),
    };
    let config: Value = serde_json::from_slice(&bytes)?;
    Ok(config["pid"] == std::process::id() && config["thread"] == thread)
}

fn pair(list: &Value) -> Result<(&Value, &Value)> {
    let sessions = list["sessions"]
        .as_array()
        .context("Lista de contas ausente.")?;
    let i = sessions
        .iter()
        .position(|s| {
            s["isActive"] == true
                && s["sessionId"] == list["activeSessionId"]
                && s["sessionId"].is_string()
        })
        .context("Conta ativa desconhecida.")?;
    let current = &sessions[i];
    let id = |s: &Value| {
        s["userId"]
            .as_str()
            .or(s["email"].as_str())
            .unwrap_or("")
            .to_lowercase()
    };
    ensure!(!id(current).is_empty(), "Identidade atual indisponível.");
    let mut sorted: Vec<_> = sessions
        .iter()
        .filter(|s| s["sessionId"].is_string() && !id(s).is_empty())
        .collect();
    sorted.sort_by_key(|s| s["sessionId"].as_str().unwrap());
    let pos = sorted.iter().position(|s| *s == current).unwrap();
    let next = sorted
        .iter()
        .cycle()
        .skip(pos + 1)
        .take(sorted.len())
        .find(|s| {
            s["isActive"] == false
                && id(s) != id(current)
                && s["sessionId"] != current["sessionId"]
                && !(s["email"].is_string() && s["email"] == current["email"])
        })
        .context("Adicione outra conta no mesmo Codex Desktop.")?;
    Ok((current, *next))
}

fn target(session: &Value) -> Result<Value> {
    let workspace = session["selectedWorkspaceAccountId"]
        .as_str()
        .or_else(|| {
            session["workspaces"]
                .as_array()
                .filter(|w| w.len() == 1)
                .and_then(|w| w[0]["accountId"].as_str())
        })
        .context("Workspace não definido pelo Codex.")?;
    Ok(json!({"sessionId":session["sessionId"],"accountId":workspace,"allowBrowserLogin":false}))
}

pub struct Relay<'a, S> {
    pub socket: WebSocketStream<S>,
    pub status: &'a mut Status,
    pub output: &'a mut dyn Write,
    pub seq: u64,
}

impl<S: AsyncRead + AsyncWrite + Unpin> Relay<'_, S> {
    fn emit(&mut self, line: &str) -> Result<()> {
        self.status.observe(line);
        if line.contains(['\n', '\r']) {
            writeln!(self.output, "{}", serde_json::from_str::<Value>(line)?)?;
        } else {
            writeln!(self.output, "{line}")?;
        }
        self.output.flush()?;
        Ok(())
    }

    pub fn incoming(&mut self, msg: Message) -> Result<bool> {
        match msg {
            Message::Text(line) => self.emit(&line)?,
            Message::Close(_) => return Ok(false),
            Message::Binary(_) => bail!("Quadro inesperado do Codex"),
            _ => {}
        }
        Ok(true)
    }

    async fn rpc(&mut self, method: &str, params: Value) -> Result<Value> {
        self.seq += 1;
        let id = format!("vg-internal-{}-{}", std::process::id(), self.seq);
        self.socket
            .send(Message::Text(
                json!({"id":id,"method":method,"params":params})
                    .to_string()
                    .into(),
            ))
            .await?;
        while let Some(msg) = self.socket.next().await {
            let msg = msg?;
            if let Message::Text(ref line) = msg {
                if line.contains(&id) {
                    let r: Value = serde_json::from_str(line)?;
                    if r["id"] == id && r["method"].is_null() {
                        ensure!(
                            r["error"].is_null() && !r["result"].is_null(),
                            "Codex recusou {method}."
                        );
                        return Ok(r["result"].clone());
                    }
                }
            }
            ensure!(self.incoming(msg)?, "Conexão encerrada.");
        }
        bail!("Conexão encerrada.")
    }

    async fn switch(&mut self, params: Value) -> Result<()> {
        let r = self.rpc("accountSession/switch", params.clone()).await?;
        ensure!(
            r["activeSessionId"] == params["sessionId"],
            "Troca não confirmada."
        );
        Ok(())
    }

    async fn rotate(&mut self, thread: &str) -> Result<()> {
        ensure!(
            self.status.started == self.status.completed + self.status.failed,
            "Há outro turno em andamento."
        );
        let list = self
            .rpc(
                "accountSession/list",
                json!({"refreshWorkspaceMetadata":false}),
            )
            .await?;
        let (from, to) = pair(&list)?;
        let back = target(from)?;
        let next = target(to)?;
        let attempt=async {
            self.switch(next).await?;
            let identity=self.rpc("account/read",json!({"refreshToken":false})).await?;
            let same=if to["userId"].is_string() {identity["userId"]==to["userId"]} else {
                to["email"].is_string() && identity["account"]["email"]==to["email"]
            };
            ensure!(same && identity["account"]["type"]=="chatgpt","Nova identidade não confirmada.");
            let visible=self.rpc("thread/list",json!({"currentAccountOnly":true,"includedThreadIds":[thread],"archived":false})).await?;
            ensure!(visible["data"].as_array().is_some_and(|rows|rows.iter().any(|r|r["id"]==thread)),"Chat indisponível para a outra conta.");
            ensure!(selected(&self.status.dir,thread)?,"Alternância cancelada.");
            Ok::<(),anyhow::Error>(())
        }.await;
        if let Err(e) = attempt {
            self.switch(back)
                .await
                .context("Confira a conta ativa. Não foi possível restaurá-la.")?;
            return Err(e);
        }
        Ok(())
    }

    pub async fn outgoing(&mut self, line: String) -> Result<()> {
        if line.contains("turn/start") {
            let req: Value = serde_json::from_str(&line)?;
            if req["method"] == "turn/start" {
                if let Some(thread) = req["params"]["threadId"].as_str() {
                    if selected(&self.status.dir, thread)? {
                        let result = timeout(Duration::from_secs(30), self.rotate(thread))
                            .await
                            .context("Troca expirou. Confira a conta antes de reconectar.")?;
                        if let Err(e) = result {
                            let error = json!({"id":req["id"],"error":{"code":-32001,"message":format!("Bridge: {e} Turno não enviado.")}});
                            return self.emit(&error.to_string());
                        }
                    }
                }
            }
        }
        self.socket.send(Message::Text(line.into())).await?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio_tungstenite::tungstenite::protocol::Role;

    fn sessions() -> Value {
        json!({"activeSessionId":"a","sessions":[
            {"isActive":true,"sessionId":"a","userId":"u1","selectedWorkspaceAccountId":"w1"},
            {"isActive":false,"sessionId":"b","userId":"u2","selectedWorkspaceAccountId":"w2"}
        ]})
    }

    #[test]
    fn requires_distinct_users() {
        let mut list = sessions();
        list["sessions"][1]["userId"] = json!("u1");
        assert!(pair(&list).is_err());
        list["sessions"].as_array_mut().unwrap().pop();
        assert!(pair(&list).is_err());
    }

    async fn exercise(visible: bool, correct_user: bool) {
        let dir = tempfile::tempdir().unwrap();
        let mut status = Status {
            dir: dir.path().into(),
            ready: true,
            started: 1,
            completed: 1,
            failed: 0,
        };
        let chat = "11111111-1111-1111-1111-111111111111";
        fs::write(
            dir.path().join("alternate.json"),
            json!({"pid":std::process::id(),"thread":chat}).to_string(),
        )
        .unwrap();
        let (a, b) = tokio::io::duplex(65536);
        let socket = WebSocketStream::from_raw_socket(a, Role::Client, None).await;
        let mut server = WebSocketStream::from_raw_socket(b, Role::Server, None).await;
        let mut output = Vec::new();
        let mut relay = Relay {
            socket,
            status: &mut status,
            output: &mut output,
            seq: 0,
        };
        let turn=json!({"id":57,"method":"turn/start","params":{"threadId":chat,"input":[{"type":"text","text":"anterior + 8"}]}}).to_string();
        let app = async {
            let mut step = 0;
            loop {
                let frame = server.next().await.unwrap().unwrap().into_text().unwrap();
                let request: Value = serde_json::from_str(&frame).unwrap();
                let method = request["method"].as_str().unwrap();
                let response = match (step, method) {
                    (0, "accountSession/list") => sessions(),
                    (1, "accountSession/switch") => {
                        assert_eq!(request["params"]["sessionId"], "b");
                        assert_eq!(request["params"]["accountId"], "w2");
                        server
                            .send(Message::Text(
                                json!({"method":"account/updated","params":{}})
                                    .to_string()
                                    .into(),
                            ))
                            .await
                            .unwrap();
                        json!({"activeSessionId":"b"})
                    }
                    (2, "account/read") => {
                        json!({"userId":if correct_user {"u2"} else {"u1"},"account":{"type":"chatgpt"}})
                    }
                    (3, "thread/list") if correct_user => {
                        assert_eq!(request["params"]["currentAccountOnly"], true);
                        assert_eq!(request["params"]["includedThreadIds"], json!([chat]));
                        json!({"data":[{"id":if visible {chat} else {"other"}}]})
                    }
                    (4, "turn/start") if visible && correct_user => {
                        assert_eq!(frame.as_str(), turn);
                        break;
                    }
                    (3 | 4, "accountSession/switch") if !visible || !correct_user => {
                        assert_eq!(request["params"]["sessionId"], "a");
                        json!({"activeSessionId":"a"})
                    }
                    _ => panic!("RPC inesperado: {method} na etapa {step}"),
                };
                server
                    .send(Message::Text(
                        json!({"id":request["id"],"result":response})
                            .to_string()
                            .into(),
                    ))
                    .await
                    .unwrap();
                if step >= 3 && method == "accountSession/switch" {
                    break;
                }
                step += 1;
            }
        };
        let (_, result) = tokio::join!(app, relay.outgoing(turn.clone()));
        result.unwrap();
        let out = String::from_utf8(output).unwrap();
        assert!(out.contains("account/updated"));
        assert!(!out.contains("vg-internal"));
        assert_eq!(out.contains("Turno não enviado"), !visible || !correct_user);
    }

    #[tokio::test(flavor = "current_thread")]
    async fn same_chat_or_rollback() {
        for (visible, correct) in [(true, true), (false, true), (true, false)] {
            timeout(Duration::from_secs(2), exercise(visible, correct))
                .await
                .unwrap()
        }
    }
}
