"""Linux Desktop launcher. The private Electron pipe is never forwarded to the bridge or SSH."""
import json
import os
import select
import socket
import struct
import sys
import tempfile
import time
import uuid

# Only the active Codex composer is eligible. Never submit, read other inputs,
# restore into another thread, or replace a second draft.
EDITOR = r"""(arg => {
  const editors = [...document.querySelectorAll('[data-codex-composer="true"][contenteditable="true"]')]
    .filter(e => e.offsetWidth && e.closest('[data-app-shell-active-page="true"]'));
  if (editors.length !== 1) return false;
  const e = editors[0], page = e.closest('[data-app-shell-active-page="true"]');
  const ids = [...page.querySelectorAll('[data-above-composer-conversation-id]')];
  const id = ids[0]?.getAttribute('data-above-composer-conversation-id') || '';
  const placement = e.closest('[data-composer-placement]')?.dataset.composerPlacement;
  if (ids.length > 1 || id !== arg.id || (!id && placement === 'thread')) return false;
  const paragraphs = () => [...e.children];
  const read = () => paragraphs().map(p => p.textContent).join('\n');
  const mention = n => n.matches('span[at-mention-path][at-mention-label]');
  if (e.childNodes.length !== e.children.length || !paragraphs().every(p => p.tagName === 'P' &&
    [...p.children].every(n => mention(n) || n.matches('br.ProseMirror-trailingBreak')))) return false;
  const rich = () => paragraphs().map(p => [...p.childNodes].flatMap(n =>
    n.nodeType === 3 ? [n.data] : mention(n) ? [{
      label:n.getAttribute('at-mention-label'),path:n.getAttribute('at-mention-path'),
      fs:n.getAttribute('at-mention-fs-path')
    }] : []));
  const root = e.closest('[data-codex-composer-root]');
  const rows = root?.querySelectorAll('[data-composer-attachments-row]') || [];
  if (rows.length>1) return false;
  const items = [...(rows[0]?.children || [])].map(el => {
    const name = el.ariaLabel || el.querySelector('[aria-label]')?.ariaLabel;
    const img = el.querySelector('img[alt="User attachment"]');
    return img ? {name,src:img.src} : {name};
  });
  if (items.some(a=>!a.name || (a.src && !/^data:image\/(png|jpe?g|webp|gif);base64,/.test(a.src)))) return false;
  if (!arg.draft) {
    const text = read();
    if (!text && !items.length) return true;
    if (text.length > 200000 || e.inert || items.reduce((s,a)=>s+(a.src?.length||0),0)>32*1024*1024) return false;
    const sel = getSelection();
    function point(n, offset) {
      const i = paragraphs().findIndex(p => p === n || p.contains(n));
      return i < 0 ? null : [i,offset,[...paragraphs()[i].childNodes].indexOf(n)];
    }
    const focused = document.activeElement === e;
    const result = {text,items,focused,anchor:point(sel.anchorNode,sel.anchorOffset),
      focus:point(sel.focusNode,sel.focusOffset),rich:e.querySelector('[at-mention-path]')?rich():null};
    e.dataset.vgDraft = arg.token;
    e.inert = true;
    setTimeout(() => { if (e.dataset.vgDraft === arg.token) e.inert = false }, 4000);
    return result;
  }
  if (e.dataset.vgDraft === arg.token) return false;
  const d = arg.draft, current = read(), wanted = d.items || [];
  if (current && current !== d.text) return false;
  if (items.length>wanted.length || items.some((a,i)=>a.name!==wanted[i].name || a.src!==wanted[i].src)) return false;
  if (items.length<wanted.length) {
    // Each insertion is acknowledged by the next visible row before advancing.
    const i=items.length, next=wanted[i];
    if (i < (arg.sent||0) || (i===0 && current && !arg.sent)) return false;
    const rect=e.getBoundingClientRect();
    const x=Math.round(rect.left+rect.width/2), y=Math.round(rect.top+rect.height/2);
    if (!e.contains(document.elementFromPoint(x,y))) return false;
    if (!next.src) return {drop:i,x,y};
    const dt=new DataTransfer();
    const bytes=Uint8Array.from(atob(next.src.split(',')[1]),c=>c.charCodeAt(0));
    dt.items.add(new File([bytes],next.name,{type:next.src.slice(5,next.src.indexOf(';'))}));
    e.focus({preventScroll:true});
    e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));
    return {pasted:i};
  }
  if (!current && d.text) {
    e.focus({preventScroll:true});
    if (read()) return false;
    if (d.rich) {
      const box=document.createElement('div');
      for(const line of d.rich) {
        const p=document.createElement('p');
        for(const part of line) {
          if(typeof part==='string') p.append(part);
          else {
            const span=document.createElement('span');
            span.setAttribute('at-mention-path',part.path);
            span.setAttribute('at-mention-label',part.label);
            if(part.fs)span.setAttribute('at-mention-fs-path',part.fs);
            span.textContent=part.label;
            p.append(span);
          }
        }
        box.append(p);
      }
      const dt=new DataTransfer();
      dt.setData('text/html',box.innerHTML);
      dt.setData('text/plain',d.text);
      e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));
    } else if (!document.execCommand('insertText',false,d.text)) return false;
  }
  if (read() !== d.text || (d.rich && JSON.stringify(rich())!==JSON.stringify(d.rich))) return false;
  if (d.focused) {
    e.focus({preventScroll:true});
    if (d.anchor && d.focus) {
      const node = pt => paragraphs()[pt[0]].childNodes[pt[2]] || paragraphs()[pt[0]];
      getSelection().setBaseAndExtent(node(d.anchor),d.anchor[1],node(d.focus),d.focus[1]);
    }
  }
  return true;
})"""

# File cards expose only the basename to accessibility. Read only the file
# references attached to the active composer, never arbitrary page paths.
REFERENCES = r"""(() => {
  const row=document.querySelector('[data-app-shell-active-page="true"] [data-codex-composer-root] [data-composer-attachments-row]');
  if(!row) return [];
  let node=row[Object.keys(row).find(k=>k.startsWith('__reactFiber'))];
  for(let i=0;node&&i<10;i++,node=node.return){
    const p=node.memoizedProps;
    if(Array.isArray(p?.addedFiles))return p.addedFiles.map(f=>({name:f.label,path:f.fsPath}));
  }
  return [];
})()"""

def fingerprint(path):
    import stat
    if not isinstance(path,str) or not os.path.isabs(path) or os.path.normpath(path)!=path:
        raise ValueError()
    s=os.stat(path,follow_symlinks=False)
    if not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
        raise ValueError()
    return (s.st_dev,s.st_ino,s.st_mtime_ns if stat.S_ISREG(s.st_mode) else None)

class Window:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.buf = bytearray()
        self.serial = 0

    def rpc(self, method, params, session=None):
        self.serial += 1
        msg = dict(id=self.serial, method=method, params=params)
        if session:
            msg["sessionId"] = session
        raw = memoryview(json.dumps(msg).encode()+b"\0")
        while raw:
            raw = raw[os.write(self.writer,raw):]
        deadline = time.monotonic()+1.5
        while True:
            while b"\0" not in self.buf:
                if not select.select([self.reader],[],[],max(0,deadline-time.monotonic()))[0]:
                    raise TimeoutError()
                chunk = os.read(self.reader,65536)
                if not chunk:
                    raise EOFError()
                self.buf.extend(chunk)
            line,self.buf = self.buf.split(b"\0",1)
            response = json.loads(line)
            if response.get("id")==self.serial:
                return response["result"]

    def editor(self,arg):
        pages = [p for p in self.rpc("Target.getTargets",{})["targetInfos"]
                 if p["type"]=="page" and p["url"].split("?")[0]=="app://-/index.html"]
        if len(pages)!=1:
            return False
        sid = self.rpc("Target.attachToTarget",dict(targetId=pages[0]["targetId"],flatten=True))["sessionId"]
        try:
            frame = self.rpc("Page.getFrameTree",{},sid)["frameTree"]["frame"]
            if not frame["url"].startswith("app://-/index.html"):
                return False
            context = self.rpc("Page.createIsolatedWorld",dict(frameId=frame["id"],worldName="VibeGatewayDraft"),sid)
            value = self.rpc("Runtime.evaluate",dict(expression=EDITOR+"("+json.dumps(arg)+")",
                contextId=context["executionContextId"],returnByValue=True),sid)
            result = value["result"].get("value",False)
            if not isinstance(result,dict):
                return result
            if "draft" not in arg:
                cards = [a for a in result["items"] if not a.get("src")]
                if cards:
                    refs = self.rpc("Runtime.evaluate",dict(expression=REFERENCES,returnByValue=True),sid)["result"]["value"]
                    if len(cards)!=len(refs):
                        return False
                    for card,ref in zip(cards,refs):
                        path = ref["path"]
                        if card["name"]!=ref["name"] or os.path.basename(path)!=ref["name"]:
                            return False
                        card.update(path=path,stamp=fingerprint(path))
                return result
            index = result.get("drop",result.get("pasted"))
            if type(index)!=int or not 0<=index<len(arg["draft"]["items"]):
                return False
            arg["sent"] = index+1
            if "drop" in result:
                item = arg["draft"]["items"][index]
                if fingerprint(item["path"])!=item["stamp"]:
                    return False
                data = dict(items=[],files=[item["path"]],dragOperationsMask=1)
                for kind in ("dragEnter","dragOver","drop"):
                    self.rpc("Input.dispatchDragEvent",dict(type=kind,x=result["x"],y=result["y"],data=data),sid)
            return False
        finally:
            self.rpc("Target.detachFromTarget",dict(sessionId=sid))

def serve(listener,window,parent):
    pending = None
    while os.getppid()==parent:
        try:
            if select.select([listener],[],[],0.35 if pending else 2)[0]:
                with listener.accept()[0] as peer:
                    peer.settimeout(1)
                    pid,uid,_ = struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if uid!=os.getuid():
                        continue
                    for _ in range(5):
                        if pid==parent:
                            break
                        with open(f"/proc/{pid}/status") as f:
                            pid=int(next(line for line in f if line.startswith("PPid:")).split()[1])
                    else:
                        continue
                    tid = peer.recv(64).decode().strip()
                    if tid:
                        tid = str(uuid.UUID(tid))
                    if pending:
                        peer.sendall(b"wait")
                        continue
                    arg = dict(id=tid,token=uuid.uuid4().hex)
                    result = window.editor(arg)
                    if isinstance(result,dict):
                        arg["draft"] = result
                        pending = arg
                        deadline = time.monotonic()+120
                    peer.sendall(b"ok" if result else b"wait")
                    del result,arg
            if pending and (time.monotonic()>=deadline or window.editor(pending)):
                pending = None
        except (KeyError,OSError,ValueError,TypeError,IndexError,StopIteration):
            continue
        except EOFError:
            break

def launch():
    root = tempfile.mkdtemp(prefix="vg-editor-",dir="/tmp")
    path = root+"/draft"
    listener = socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    listener.bind(path)
    listener.listen(1)
    read_in,write_in = os.pipe()
    read_out,write_out = os.pipe()
    parent = os.getpid()
    if os.fork()==0:
        os.close(read_in)
        os.close(write_out)
        try:
            serve(listener,Window(read_out,write_in),parent)
        finally:
            listener.close()
            os.unlink(path)
            os.rmdir(root)
            os._exit(0)
    listener.close()
    os.close(read_out)
    os.close(write_in)
    os.dup2(read_in,3,inheritable=True)
    os.dup2(write_out,4,inheritable=True)
    os.environ["VIBEGATEWAY_EDITOR"] = path
    os.execv(sys.argv[1],[sys.argv[1],"--remote-debugging-pipe",*sys.argv[2:]])

if __name__=="__main__":
    launch()
