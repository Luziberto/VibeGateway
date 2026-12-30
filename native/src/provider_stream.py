"""Translate Codex Responses input and Chat Completions SSE without replaying tools."""
import json
import uuid


def chat_request(request, model):
    messages = []
    if request.get("instructions"):
        messages.append(dict(role="system", content=request["instructions"]))
    inputs = request.get("input", [])
    if isinstance(inputs, str):
        inputs = [dict(role="user", content=inputs)]
    for item in inputs:
        kind = item.get("type", "message")
        if kind == "message":
            content = item["content"]
            if isinstance(content, list):
                if any(part["type"] not in ("input_text","output_text","text","input_image") for part in content):
                    raise ValueError("Unsupported content")
                if any(part["type"] == "input_image" for part in content):
                    content = [dict(type="image_url",image_url=dict(url=p["image_url"])) if p["type"]=="input_image"
                               else dict(type="text",text=p["text"]) for p in content]
                else:
                    content = "\n".join(p["text"] for p in content)
            role = item["role"]
            messages.append(dict(role="system" if role=="developer" else role, content=content))
        elif kind == "function_call":
            if not messages or "tool_calls" not in messages[-1]:
                messages.append(dict(role="assistant", content=None, tool_calls=[]))
            messages[-1]["tool_calls"].append(dict(id=item["call_id"], type="function",
                function=dict(name=item["name"], arguments=item["arguments"])))
        elif kind == "function_call_output":
            output = item["output"]
            messages.append(dict(role="tool", tool_call_id=item["call_id"],
                                 content=output if isinstance(output,str) else json.dumps(output)))
        elif kind not in ("reasoning","compaction","item_reference"):
            raise ValueError("Unsupported input")
    result = dict(model=model, messages=messages, stream=True)
    tools = [dict(type="function",function={k:t[k] for k in ("name","description","parameters") if k in t})
             for t in request.get("tools",[]) if t["type"]=="function"]
    if tools:
        result["tools"] = tools
    if request.get("max_output_tokens"):
        result["max_tokens"] = request["max_output_tokens"]
    return result


def chat_events(stream, model):
    response = dict(id="resp_"+uuid.uuid4().hex, object="response", model=model,
                    status="in_progress", output=[])
    calls = {}
    message = None
    finished = created = False
    for raw in stream:
        if not raw.startswith(b"data:"):
            continue
        data = raw[5:].strip()
        if data == b"[DONE]":
            break
        chunk = json.loads(data)
        if "error" in chunk:
            raise ValueError("Upstream error")
        if not chunk.get("choices"):
            continue
        choice = chunk["choices"][0]
        delta = choice.get("delta", {})
        if not created:
            created = True
            yield dict(type="response.created", response=dict(response, output=[]))
        text = delta.get("content") or delta.get("refusal")
        if text:
            if message is None:
                message = dict(id="msg_"+uuid.uuid4().hex, type="message", role="assistant",
                               status="in_progress", content=[])
                yield dict(type="response.output_item.added", output_index=0, item=dict(message))
                part = dict(type="output_text", text="", annotations=[])
                message["content"] = [part]
                yield dict(type="response.content_part.added", item_id=message["id"], output_index=0,
                           content_index=0, part=dict(part))
            part["text"] += text
            yield dict(type="response.output_text.delta", item_id=message["id"], output_index=0,
                       content_index=0, delta=text)
        for tool in delta.get("tool_calls") or []:
            call = calls.setdefault(tool.get("index",0), dict(type="function_call", id="fc_"+uuid.uuid4().hex,
                                    call_id="", name="", arguments="", status="completed"))
            call["call_id"] += tool.get("id") or ""
            for key in ("name","arguments"):
                call[key] += tool.get("function",{}).get(key) or ""
        if choice.get("finish_reason"):
            finished = choice["finish_reason"] in ("stop","tool_calls")
    if not finished or not (message or calls):
        raise ValueError("Incomplete completion")
    if message:
        message["status"] = "completed"
        yield dict(type="response.output_text.done", item_id=message["id"], output_index=0,
                   content_index=0, text=part["text"])
        yield dict(type="response.content_part.done", item_id=message["id"], output_index=0,
                   content_index=0, part=part)
        yield dict(type="response.output_item.done", output_index=0, item=message)
        response["output"].append(message)
    for call in calls.values():
        if not call["call_id"] or not call["name"]:
            raise ValueError("Incomplete tool call")
        json.loads(call["arguments"])
        index = len(response["output"])
        yield dict(type="response.output_item.added", output_index=index,
                   item=dict(call, arguments="", status="in_progress"))
        yield dict(type="response.function_call_arguments.delta", output_index=index,
                   item_id=call["id"], delta=call["arguments"])
        yield dict(type="response.function_call_arguments.done", output_index=index,
                   item_id=call["id"], arguments=call["arguments"])
        yield dict(type="response.output_item.done", output_index=index, item=call)
        response["output"].append(call)
    response["status"] = "completed"
    yield dict(type="response.completed",response=response)
