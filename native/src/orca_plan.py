"""Shared planning for local chats, the native panel and CLI."""
import hashlib
import json
import os
import re
from pathlib import Path

BOT_NAMES = dict(coord="VG Coordenação",research="VG Pesquisa",architecture="VG Arquitetura",
                 development="VG Desenvolvimento",qa="VG QA",security="VG Segurança",review="VG Revisão")
STRATEGIES = ("auto","individual","workers","squads","bots")
LIMITS = dict(rounds=3,turns=30,minutes=60,parallel=2,cycles=1,interval=0)
DEFAULT_POLICY = dict(strategy="auto",names={},check=[],**LIMITS)


def project_file(base,root):
    return base/"projects"/hashlib.sha256(os.fsencode(Path(root).resolve())).hexdigest()/"policy.json"


def project_options(options):
    # Older project files and panels included per-worker overrides.
    return {k:v for k,v in options.items() if k not in ("model","effort")}


def policy_for(base,root):
    try:
        return project_options(json.loads(project_file(base,root).read_text()))
    except FileNotFoundError:
        return None


def continuous(text):
    return bool(re.match(r"^(?:por favor[, ]+|pode |quero que voc[eê] )*(?:objetivo cont[ií]nuo\b|"
                         r"(?:monitore|acompanhe|mantenha|trabalhe|implemente|pesquise|valide|corrija|desenvolva|revise)\b"
                         r".*?\b(?:continuamente|a cada \d+|periodicamente|at[eé] (?:passar|aprovar|concluir|que todos))\b)",
                         text,re.I|re.S))


def team_plan(text, settings, policy=None):
    strategy = policy["strategy"] if policy else "auto"
    match = re.fullmatch(r"[/$]?multiagent\s+(auto|[0-9]{1,3})\s+(.+)",text,re.S | re.I)
    if match:
        count, text = match.groups()
        manual = count.lower() != "auto"
    elif text.lower().startswith(("/multiagent","$multiagent","multiagent ")):
        raise ValueError("Use /multiagent 3 tarefa ou /multiagent auto tarefa.")
    elif (not settings["automatic"] and not policy) or text.startswith(("/","Orca restarted.","Retomar tarefa após a renovação")) or strategy=="individual":
        return None
    else:
        manual = False
        if continuous(text) and strategy in ("auto","bots"):
            return dict(task=text,goal=True)
        if not re.match(r"(?:(?:por favor|please|pode|vamos|quero que voc[eê])[, ]+)*(implement\w*|crie|desenvolva|construa|adicione|refator\w*|build|create|fix|corrija|monitore|pesquise|valide|revise|multiagent\w*)\b", text, re.I):
            return None
        if strategy=="bots":
            return dict(task=text,goal=True)
    if not text.strip():
        raise ValueError("Informe a tarefa.")
    parts = [s.strip() for s in text.split(" || ") if s.strip()]
    size = sum(bool(re.search(pattern,text,re.I)) for pattern in (
        r"api|backend|banco|database",r"front|interface|tela|\bui\b",r"teste|tests?|valida",
        r"seguran|security|revis|review",r"document|readme"))
    wanted = int(count) if manual else min(settings["maximum"],max(2,size,len(parts),1+len(text)//500))
    explicit = not manual and bool(re.search(r"\bsquads?\b", text, re.I))
    squads = not manual and (explicit or size>=3 or len(parts)>=4)
    if not match and strategy in ("workers","squads"):
        squads = strategy=="squads"
        explicit = False
    if policy and not match and strategy=="auto" and not squads and size<2 and len(parts)==1 and len(text)<180:
        return None
    if squads:
        wanted = min(settings["maximum"],max(4,wanted))
    if not 2 <= wanted <= settings["maximum"]:
        raise ValueError(f"Escolha de 2 a {settings['maximum']} agentes, além do coordenador.")
    if len(parts)>1 and manual and len(parts)!=wanted:
        raise ValueError("Separe uma tarefa por agente com ||.")
    return dict(task=text.strip(),wanted=wanted,manual=manual,parts=parts,squads=squads,explicit=explicit)
