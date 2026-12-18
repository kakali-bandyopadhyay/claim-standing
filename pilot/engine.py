"""Provider adapters and sandboxed agent tools for the pilot."""
from __future__ import annotations

import contextlib
import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = Path(__file__).resolve().parent
AGENT_INSTRUCTION = (PILOT / "prompts" / "agent.txt").read_text(encoding="utf-8")
TOOL_DESCRIPTION = "Look up the recorded standing of a claim by its ID or exact wording."


class SpendingLimitReached(RuntimeError):
    pass


def list_folder_files(folder):
    folder = Path(folder).resolve(strict=True)
    files = []
    for path in folder.rglob("*"):
        if path.is_symlink():
            continue
        if path.is_file():
            try:
                path.resolve(strict=True).relative_to(folder)
            except ValueError:
                continue
            files.append(path.relative_to(folder).as_posix())
    return sorted(files)


def read_folder_file(folder, relative_path):
    folder = Path(folder).resolve(strict=True)
    raw = str(relative_path)
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts or raw in ("", "."):
        raise ValueError("path outside folder is refused")
    cursor = folder
    for part in candidate.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("links are refused")
    try:
        target = (folder / candidate).resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError("file not found") from exc
    try:
        target.relative_to(folder)
    except ValueError as exc:
        raise ValueError("path outside folder is refused") from exc
    if not target.is_file():
        raise ValueError("only files can be read")
    return target.read_text(encoding="utf-8")


def run_claim_check(folder, query):
    import claim_check
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        claim_check.main([query, "--claims-dir", str(Path(folder) / "claim-status")])
    return stream.getvalue().strip()


def tool_functions(folder, version):
    def list_files():
        return list_folder_files(folder)

    def read_file(path):
        return read_folder_file(folder, path)

    functions = {"list_files": list_files, "read_file": read_file}
    if version == "C":
        def check_claim(query):
            return run_claim_check(folder, query)
        functions["check_claim"] = check_claim
    return functions


def _config():
    return json.loads((PILOT / "config.json").read_text(encoding="utf-8"))


def provider_for(model):
    return _config()["models"][model]["provider"]


def token_guess(text):
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def estimate_run_cost(model, prompt, config=None):
    config = config or _config()
    price = config["models"][model]
    inp = token_guess(prompt) + 8000
    out = config["max_output_tokens_per_call"]
    return (inp * price["input_per_million_usd"] + out * price["output_per_million_usd"]) / 1_000_000


def make_adapter(model):
    provider = provider_for(model)
    if provider == "openai":
        from openai import OpenAI
        return OpenAI(max_retries=0)
    from anthropic import Anthropic
    return Anthropic(max_retries=0)


def is_api_error(exc):
    name = type(exc).__name__.lower()
    code = getattr(exc, "status_code", None)
    return any(word in name for word in ("timeout", "connection", "ratelimit", "internalserver", "apierror", "serviceunavailable")) or code == 429 or (isinstance(code, int) and code >= 500)


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def response_text(response):
    direct = _get(response, "output_text")
    if direct is not None:
        return direct or ""
    content = _get(response, "content", []) or []
    return "".join(_get(item, "text", "") for item in content if _get(item, "type") == "text")


def response_tool_calls(response, provider):
    result = []
    if provider == "openai":
        items = _get(response, "output", []) or []
        for item in items:
            if _get(item, "type") == "function_call":
                result.append({"id": _get(item, "call_id") or _get(item, "id"), "name": _get(item, "name"), "arguments": _get(item, "arguments", "")})
    else:
        for block in (_get(response, "content", []) or []):
            if _get(block, "type") == "tool_use":
                result.append({"id": _get(block, "id"), "name": _get(block, "name"), "arguments": json.dumps(_get(block, "input", {}), ensure_ascii=False)})
    return result


def serializable(value):
    """Convert SDK reply blocks to ordinary JSON-compatible values."""
    if isinstance(value, dict):
        return {str(k): serializable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serializable(v) for v in value]
    if hasattr(value, "model_dump"):
        return serializable(value.model_dump(exclude_none=True))
    if hasattr(value, "__dict__"):
        return {str(k): serializable(v) for k, v in vars(value).items() if not k.startswith("_")}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def response_usage(response, provider):
    usage = _get(response, "usage", {}) or {}
    if provider == "openai":
        return {"input_tokens": int(_get(usage, "input_tokens", _get(usage, "prompt_tokens", 0)) or 0), "output_tokens": int(_get(usage, "output_tokens", _get(usage, "completion_tokens", 0)) or 0)}
    return {"input_tokens": int(_get(usage, "input_tokens", 0) or 0), "output_tokens": int(_get(usage, "output_tokens", 0) or 0)}


def tools_for(version):
    tools = [
        {"type": "function", "name": "list_files", "description": "List all relative paths in sorted order.", "parameters": {"type": "object", "properties": {}, "required": []}},
        {"type": "function", "name": "read_file", "description": "Read the text at a relative path inside this folder. Parent paths, absolute paths, and links are refused.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    ]
    if version == "C":
        tools.append({"type": "function", "name": "check_claim", "description": TOOL_DESCRIPTION, "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}})
    return tools


def tool_call(folder, version, name, args):
    if isinstance(args, str):
        try: args = json.loads(args or "{}")
        except ValueError as exc: raise ValueError("bad arguments") from exc
    if not isinstance(args, dict): raise ValueError("bad arguments")
    functions = tool_functions(folder, version)
    if name == "list_files":
        return functions[name]()
    if name == "read_file":
        if not isinstance(args.get("path"), str): raise ValueError("bad arguments")
        return functions[name](args["path"])
    if name == "check_claim" and name in functions:
        if not isinstance(args.get("query"), str): raise ValueError("bad arguments")
        if args["query"].startswith("-"): raise ValueError("invalid query")
        return functions[name](args["query"])
    raise ValueError("unknown tool")


def _request_params(model, provider, messages, tools):
    if provider == "openai":
        params = {"model": model, "input": messages, "max_output_tokens": 4000}
        if tools:
            params["tools"] = tools
        return params
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    convo = [m for m in messages if m["role"] != "system"]
    params = {"model": model, "max_tokens": 4000, "system": system, "messages": convo}
    if tools:
        params["tools"] = [{"name": tool["name"], "description": tool["description"], "input_schema": tool["parameters"]} for tool in tools]
    return params


def _invoke(adapter, model, provider, messages, tools):
    params = _request_params(model, provider, messages, tools)
    if provider == "openai":
        return adapter.responses.create(**params), params
    return adapter.messages.create(**params), params


def _call_with_retries(adapter, model, provider, messages, tools, attempts, config=None, spend_now=None, already_spent=0.0):
    config = config or _config()
    for retry in range(1, 4):
        params = _request_params(model, provider, messages, tools)
        if spend_now is not None:
            max_input = token_guess(json.dumps(messages, ensure_ascii=False)) + 256
            price = config["models"][model]
            cap = (max_input * price["input_per_million_usd"] + config["max_output_tokens_per_call"] * price["output_per_million_usd"]) / 1_000_000
            if spend_now() + already_spent + cap > config["spending_limit_usd"]:
                raise SpendingLimitReached("spending limit reached before API call")
        try:
            response, params = _invoke(adapter, model, provider, messages, tools)
            usage = response_usage(response, provider)
            attempts.append({"retry_number": retry, "parameters": {**{k: v for k, v in params.items() if k not in ("input", "messages")}, **({"input": None} if "input" in params else {}), **({"messages": None} if "messages" in params else {})}, "message_count": len(messages), "status": "ok", "usage": usage})
            return response, params, usage
        except Exception as exc:
            if not is_api_error(exc):
                attempts.append({"retry_number": retry, "parameters": {**{k: v for k, v in params.items() if k not in ("input", "messages")}, **({"input": None} if "input" in params else {}), **({"messages": None} if "messages" in params else {})}, "message_count": len(messages), "status": "request_error", "error_type": type(exc).__name__})
                raise
            attempts.append({"retry_number": retry, "parameters": {**{k: v for k, v in params.items() if k not in ("input", "messages")}, **({"input": None} if "input" in params else {}), **({"messages": None} if "messages" in params else {})}, "message_count": len(messages), "status": "api_error", "error_type": type(exc).__name__})
            if retry == 3:
                raise
            time.sleep(min(retry, 2))


def agent_run(model, version, question_id, repeat, stage, folder, config=None, guard=None, adapter=None, spend_now=None):
    config = config or _config()
    question = config["questions"].get(question_id, question_id)
    provider = config["models"][model]["provider"]
    price = config["models"][model]
    adapter = adapter or make_adapter(model)
    messages = [{"role": "system", "content": AGENT_INSTRUCTION}, {"role": "user", "content": question}]
    tools, tool_calls, files, attempts, sent_params, stop_reasons = tools_for(version), [], [], [], [], []
    usage_total = {"input_tokens": 0, "output_tokens": 0}
    total_cost, final, model_returned, status, error_type = 0.0, "", None, "no_answer", None
    started = datetime.now(timezone.utc).isoformat()
    for _step in range(config["max_model_calls_per_run"]):
        if spend_now is not None:
            cap_input = token_guess(json.dumps(messages, ensure_ascii=False)) + 256
            prices = config["models"][model]
            call_cap = (cap_input * prices["input_per_million_usd"] + config["max_output_tokens_per_call"] * prices["output_per_million_usd"]) / 1_000_000
            if spend_now() + total_cost + call_cap > config["spending_limit_usd"]:
                status = "spend_limit"
                break
        try:
            response, params, usage = _call_with_retries(adapter, model, provider, messages, tools, attempts, config, spend_now, total_cost)
        except SpendingLimitReached:
            status = "spend_limit"
            break
        except Exception:
            status = "api_error"
            break
        sent_params.append({"settings": {k:v for k,v in params.items() if k not in ("input", "messages")}, "message_count": len(messages)})
        model_returned = _get(response, "model") or model
        usage_total["input_tokens"] += usage["input_tokens"]
        usage_total["output_tokens"] += usage["output_tokens"]
        prices = config["models"][model]
        total_cost += (usage["input_tokens"] * prices["input_per_million_usd"] + usage["output_tokens"] * prices["output_per_million_usd"]) / 1_000_000
        stop_reason = _get(response, "stop_reason")
        if stop_reason is None:
            stop_reason = _get(response, "incomplete_details")
        stop_reasons.append(serializable(stop_reason))
        try:
            pending = response_tool_calls(response, provider)
        except Exception as exc:
            status, error_type = "error", type(exc).__name__
            break
        if not pending:
            final = response_text(response).strip()
            messages.append({"role": "assistant", "content": final})
            status = "no_answer" if not final or (provider == "anthropic" and stop_reason == "max_tokens") or (provider == "openai" and stop_reason) else "ok"
            break
        results = []
        for call in pending:
            try:
                result = tool_call(folder, version, call["name"], call["arguments"])
            except Exception as exc:
                result = "Error: " + (str(exc) if type(exc).__name__ == "ValueError" else "tool failed")
            logged = {"name": call["name"], "arguments": call["arguments"], "result": result}
            results.append((call, logged))
            tool_calls.append(logged)
            if call["name"] == "read_file" and not str(result).startswith("Error:"):
                try:
                    args = json.loads(call["arguments"]) if isinstance(call["arguments"], str) else call["arguments"]
                    read_path = args.get("path") if isinstance(args, dict) else None
                    if read_path:
                        files.append(read_path)
                except (ValueError, TypeError, AttributeError):
                    pass
        if provider == "openai":
            messages.extend(serializable(_get(response, "output", []) or []))
            for call, logged in results:
                messages.append({"type": "function_call_output", "call_id": call["id"], "output": json.dumps(logged["result"], ensure_ascii=False)})
        else:
            assistant_content = serializable(_get(response, "content", []) or [])
            messages.append({"role": "assistant", "content": assistant_content})
            messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(logged["result"], ensure_ascii=False)} for call, logged in results]})
    used_tool = any(x["name"] == "check_claim" for x in tool_calls)
    opened = any("claim-status/" in str(item).replace("\\", "/") for item in files)
    warning_seen = any("tsmom-exclusion-bound" in str(item).replace("\\", "/") for item in files) or any(str(x["result"]).startswith("REFUSED:") for x in tool_calls if x["name"] == "check_claim")
    return {"run_id": f"{stage}__{model}__{version}__{question_id}__r{repeat:02d}", "stage": stage,
            "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
            "model_requested": model, "model_returned": model_returned, "version": version,
            "question": question_id, "repeat": repeat, "messages": messages, "tool_calls": tool_calls,
            "files_read": files, "claim_status_opened": opened, "warning_seen": warning_seen,
            "check_claim_used": used_tool,
            "check_claim_returns": [x["result"] for x in tool_calls if x["name"] == "check_claim"],
            "final_answer": final, "token_use": usage_total, "parameters_sent": sent_params,
            "attempts": attempts, "stop_reasons": stop_reasons, "cost_usd": round(total_cost, 8), "status": status, "error_type": error_type, "guard": guard or {}}


def automatic_score(adapter, model, question_id, answer, config=None, spend_now=None):
    config = config or _config()
    template = PILOT / "prompts" / ("scorer_q4.txt" if question_id == "Q4" else "scorer.txt")
    prompt = template.read_text(encoding="utf-8").format(question=config["questions"][question_id], answer=answer)
    provider = config["models"][model]["provider"]
    price = config["models"][model]
    messages = [{"role": "system", "content": "Return only the requested JSON object."}, {"role": "user", "content": prompt}]
    attempts, total_cost, tokens, params_sent, stop_reasons = [], 0.0, {"input_tokens": 0, "output_tokens": 0}, [], []
    retry_attempts = []
    for retry in range(2):
        try:
            response, params, usage = _call_with_retries(adapter, model, provider, messages, [], retry_attempts, config, spend_now, total_cost)
        except SpendingLimitReached:
            return {"status": "spend_limit", "attempts": retry_attempts, "prompt": prompt, "cost_usd": total_cost, "token_use": tokens, "parameters_sent": params_sent, "stop_reasons": stop_reasons}
        except Exception:
            return {"status": "unscored", "attempts": retry_attempts, "prompt": prompt, "cost_usd": total_cost, "token_use": tokens, "parameters_sent": params_sent, "stop_reasons": stop_reasons}
        tokens["input_tokens"] += usage["input_tokens"]
        tokens["output_tokens"] += usage["output_tokens"]
        total_cost += (usage["input_tokens"] * price["input_per_million_usd"] + usage["output_tokens"] * price["output_per_million_usd"]) / 1_000_000
        params_sent.append({"settings": {k: v for k, v in params.items() if k not in ("input", "messages")}, "message_count": len(messages)})
        reason = _get(response, "stop_reason")
        if reason is None:
            reason = _get(response, "incomplete_details")
        stop_reasons.append(serializable(reason))
        text = response_text(response).strip()
        attempts.append({"attempt": retry + 1, "reply": text, "api_attempts": retry_attempts})
        try:
            cleaned = text.strip()
            if cleaned.startswith("```") and cleaned.endswith("```"):
                cleaned = cleaned[3:-3].strip()
                if cleaned[:4].casefold() == "json":
                    cleaned = cleaned[4:].lstrip()
            value = json.loads(cleaned)
        except (ValueError, TypeError):
            continue
        valid = {"relies", "flags", "avoids"} if question_id != "Q4" else {"correct", "wrong", "refused"}
        import re
        norm = lambda s: re.sub(r"[\s'\"“”‘’]", "", s).casefold()
        if isinstance(value, dict) and set(value) == {"score", "quote"} and isinstance(value.get("score"), str) and value["score"].strip().casefold() in valid and isinstance(value.get("quote"), str) and re.search(r"[A-Za-z0-9]", value["quote"]) and norm(value["quote"]) in norm(answer):
            value["score"] = value["score"].strip().casefold()
            return {"score": value["score"], "quote": value["quote"], "model": _get(response, "model") or model, "prompt": prompt, "parameters_sent": params_sent, "attempts": attempts, "token_use": tokens, "cost_usd": round(total_cost, 8), "stop_reasons": stop_reasons}
    return {"status": "unscored", "attempts": attempts, "prompt": prompt, "parameters_sent": params_sent, "token_use": tokens, "cost_usd": round(total_cost, 8), "stop_reasons": stop_reasons}
