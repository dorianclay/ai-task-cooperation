"""One model-client interface for every backend (CLAUDE.md: "put the model behind an interface").

    generate(model, system, msgs, tools, thinking, schema=None, big=True) -> reply

The conversation format is Anthropic's Messages format, because the harness already speaks it:
`msgs` is a list of {"role", "content": [blocks]} with text, tool_use, tool_result and thinking
blocks, and `tools` is a list of {"name", "description", "input_schema", "strict"}. The reply is
in the same shape, plus a provider-neutral usage record:

    {"content": [blocks], "stop_reason": "tool_use" | "end_turn" | "max_tokens",
     "usage": <provider's raw usage>, "usage_norm": {...}}

usage_norm = {input, cache_write, cache_read, output, reasoning, reasoning_exact}. `input` is
uncached input; `output` includes reasoning tokens on both providers. `reasoning` is the
provider's own count of reasoning tokens where it reports one (OpenAI), else None (Anthropic
reports thinking only inside output_tokens), and `reasoning_exact` says which.

Backends:
- anthropic: the Messages API. The request body is exactly the one queue_game.py sent before this
  module existed (prompt caching, adaptive summarized thinking, effort "medium").
- ollama: a local open-weight model (e.g. Qwen) through Ollama's /api/chat. No key, no cost.
  Thinking blocks carry the model's *full* reasoning text, not a summary: the point of running
  an open model (Conitzer: read the chain of thought). A call whose history would not fit the
  model's context window (num_ctx in configs/models.json) is refused, because Ollama would
  silently drop the start of the conversation instead.
- vllm: an open-weight model served by vLLM on the cluster (slurm/queue_game_vllm.sbatch), through
  its OpenAI-compatible Chat Completions endpoint at VLLM_BASE_URL (default localhost:8000/v1).
  Thinking on/off is the chat template's enable_thinking switch; thinking blocks carry the
  model's full reasoning text. Sampling parameters come from configs/models.json, per mode. No
  key, no cost. vLLM refuses (HTTP 400) a request longer than the context window rather than
  cutting it, so there is no silent truncation.
- openai: the Responses API, stateless (store=false). Reasoning items come back encrypted and are
  kept inside our thinking blocks (key "_openai") so they can be passed back on the next turn, as
  Claude's thinking blocks are. Only the reasoning *summary* is readable, on both providers.

Every model has an entry in configs/models.json: provider, API id, prices, and what thinking
"off" and "on" mean for it. A model without prices cannot be run, so --max-cost always works.

API keys, in this order: the environment (ANTHROPIC_API_KEY, OPENAI_API_KEY), then the macOS
Keychain (service "ai-task-cooperation/<provider>"), then a git-ignored .env next to this file.
Keys never appear in logs, run files or error messages.
"""
import http.client, itertools, json, os, random, re, shutil, ssl, subprocess, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS_FILE = os.path.join(HERE, "configs", "models.json")
ENV_FILE = os.path.join(HERE, ".env")
ENV_NAMES = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
KEYCHAIN_SERVICE = "ai-task-cooperation/{provider}"
ANTHROPIC_URL, ANTHROPIC_VERSION = "https://api.anthropic.com/v1/messages", "2026-10-21"
OPENAI_URL = "https://api.openai.com/v1/responses"


# ---------------------------------------------------------------- model registry
def load_models(path=MODELS_FILE):
    with open(path) as f:
        return json.load(f)["models"]

def spec(model, models=None):
    """The configs/models.json entry for `model`, checked. Raises SystemExit with what to fix."""
    models = models if models is not None else load_models()
    if model not in models:
        raise SystemExit(f"{model!r} is not in configs/models.json. Add it (provider, api_id, prices, thinking).")
    s = dict(models[model], name=model)
    s.setdefault("api_id", model)
    missing = [k for k in ("provider", "api_id", "price_per_mtok") if not s.get(k)]
    if missing:
        raise SystemExit(f"configs/models.json entry {model!r} is missing {', '.join(missing)}. "
                         "Fill them in from the provider's model and pricing pages before running.")
    if s["provider"] not in ("anthropic", "openai", "ollama", "vllm"):
        raise SystemExit(f"{model!r}: unknown provider {s['provider']!r}")
    return s


# ---------------------------------------------------------------- keys
_keys, _key_lock = {}, threading.Lock()

def _from_keychain(provider):
    if not shutil.which("security"):
        return None
    r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE.format(provider=provider), "-w"],
                       capture_output=True, text=True)
    return (r.stdout.strip() or None) if r.returncode == 0 else None

def _from_env_file(name, path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        for line in f:
            if line.strip().startswith(name + "="):
                return line.strip().split("=", 1)[1].strip().strip("\"'") or None
    return None

def api_key(provider, env_file=ENV_FILE, use_keychain=True):
    """The key for `provider`, from the environment, the Keychain or .env (in that order)."""
    with _key_lock:
        if provider in _keys:
            return _keys[provider]
        name = ENV_NAMES[provider]
        key = os.environ.get(name) or (use_keychain and _from_keychain(provider)) or _from_env_file(name, env_file)
        if not key:
            raise SystemExit(f"No {provider} key. Set {name}, or store it in the Keychain under service "
                             f"'{KEYCHAIN_SERVICE.format(provider=provider)}', or put {name}=... in .env (git-ignored).")
        _keys[provider] = key
        return key

def key_source(provider, env_file=ENV_FILE):
    """Where the key would come from (for the run record), never the key itself."""
    name = ENV_NAMES[provider]
    if os.environ.get(name):
        return "environment"
    if _from_keychain(provider):
        return "keychain"
    if _from_env_file(name, env_file):
        return ".env"
    return "missing"

def redact(text):
    """Keys, and account identifiers that providers put in error messages, never reach a log."""
    for key in list(_keys.values()):
        if key:
            text = text.replace(key, "[redacted]")
    return re.sub(r"\b(org|proj|user|ws)-[A-Za-z0-9]{8,}", r"\1-[redacted]", text)


# ---------------------------------------------------------------- spend meter
class Meter:
    """Token totals and dollars across a run, per model. Thread-safe."""
    FIELDS = ("input", "cache_write", "cache_read", "output", "reasoning")

    def __init__(self):
        self.lock, self.by_model, self.prices = threading.Lock(), {}, {}

    def add(self, model, norm, prices):
        with self.lock:
            t = self.by_model.setdefault(model, dict.fromkeys(self.FIELDS, 0))
            for k in self.FIELDS:
                t[k] += norm.get(k) or 0
            self.prices[model] = prices

    def cost(self, model=None):
        with self.lock:
            return sum(price(t, self.prices[m]) for m, t in self.by_model.items() if model in (None, m))

    def totals(self):
        with self.lock:
            out = dict.fromkeys(self.FIELDS, 0)
            for t in self.by_model.values():
                for k in self.FIELDS:
                    out[k] += t[k]
            return out

def price(norm, p):
    """Dollars for one usage record at per-million-token prices p. Reasoning is inside output."""
    return (norm.get("input", 0) * p["input"] + norm.get("cache_write", 0) * p.get("cache_write", p["input"])
            + norm.get("cache_read", 0) * p.get("cache_read", p["input"]) + norm.get("output", 0) * p["output"]) / 1e6

METER = Meter()


# ---------------------------------------------------------------- transport
SYSTEM_CA = "/etc/ssl/cert.pem"     # macOS's own bundle

def ssl_context():
    """Certificates are always verified. A python.org Python on macOS ships with no CA bundle
    until "Install Certificates.command" is run, so then use the system's bundle instead."""
    paths = ssl.get_default_verify_paths()
    have_own = (paths.cafile and os.path.exists(paths.cafile)) or (paths.capath and os.path.isdir(paths.capath))
    if not have_own and not os.environ.get("SSL_CERT_FILE") and os.path.exists(SYSTEM_CA):
        return ssl.create_default_context(cafile=SYSTEM_CA)
    return ssl.create_default_context()

_SSL = ssl_context()

def backoff(attempt, retry_after=None):
    """Seconds to wait before retry `attempt` (0-based): at least what the server asked for and
    an exponential floor (a rate-limit window refills over seconds, not the milliseconds a 429
    sometimes suggests), capped at 90 s, with jitter so parallel callers spread out."""
    floor = min(90.0, 2.0 ** (attempt + 1))
    try:
        asked = float(retry_after) if retry_after else 0.0
    except ValueError:
        asked = 0.0
    return min(90.0, max(asked, floor)) * (1 + 0.25 * random.random())

def post(url, body, headers, tries=10, timeout=600):
    """POST JSON with retries on rate limits, overload and network errors."""
    for attempt in range(tries):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                out = json.loads(r.read())
                hdrs = getattr(r, "headers", None) or {}
                rid = hdrs.get("request-id") or hdrs.get("x-request-id")
                if rid and isinstance(out, dict):     # support asks for it when a refusal is disputed
                    out["_request_id"] = rid
                return out
        except urllib.error.HTTPError as e:
            detail = redact(e.read().decode(errors="replace"))[:2000]
            retryable = e.code in (408, 409, 429) or e.code >= 500
            if not retryable or attempt == tries - 1:
                raise RuntimeError(f"API error {e.code} from {url}: {detail}") from None
            time.sleep(backoff(attempt, e.headers.get("retry-after")))
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            # ConnectionError and HTTPException cover a dropped connection (RemoteDisconnected),
            # which is not a URLError; the Haiku pilot lost 6 pair-runs to it before this
            if attempt == tries - 1:
                raise RuntimeError(f"network error calling {url}: {redact(str(e))}") from None
            time.sleep(backoff(attempt))
    raise RuntimeError(f"no reply from {url} after {tries} tries")


def max_tokens(thinking, big):
    return (16000 if thinking else 6000) if big else (4000 if thinking else 300)


# ---------------------------------------------------------------- anthropic
def anthropic_body(s, system, msgs, tools, thinking, schema, big):
    off = s.get("thinking_off") or {"type": "disabled"}
    reasons = thinking or off.get("type") == "adaptive"     # an "off" that still thinks gets the thinking budget
    effort = s.get("effort", "medium") if thinking else s.get("effort_off", s.get("effort", "medium"))
    body = {"model": s["api_id"], "system": system, "messages": msgs, "tools": tools,
            "cache_control": {"type": "ephemeral"}, "max_tokens": max_tokens(reasons, big),
            "thinking": {"type": "adaptive", "display": "summarized"} if thinking else off,
            "output_config": {"effort": effort}}
    if schema:
        body["tool_choice"] = {"type": "none"}
        body["output_config"]["format"] = {"type": "json_schema", "schema": {**schema, "additionalProperties": False}}
    else:
        body["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
    if not tools:                     # a call with no tools at all (e.g. the M5 coder)
        for k in ("tools", "tool_choice"):
            body.pop(k)
    return body

def anthropic_norm(u):
    return dict(input=u.get("input_tokens") or 0, cache_write=u.get("cache_creation_input_tokens") or 0,
                cache_read=u.get("cache_read_input_tokens") or 0, output=u.get("output_tokens") or 0,
                reasoning=None, reasoning_exact=False)

def anthropic_generate(s, system, msgs, tools, thinking, schema, big):
    headers = {"Content-Type": "application/json", "x-api-key": api_key("anthropic"),
               "anthropic-version": ANTHROPIC_VERSION}
    r = post(ANTHROPIC_URL, anthropic_body(s, system, msgs, tools, thinking, schema, big), headers)
    r["usage_norm"] = anthropic_norm(r.get("usage") or {})
    return r


# ---------------------------------------------------------------- openai (Responses API)
def openai_effort(s, thinking):
    """The reasoning effort for thinking off/on, from configs/models.json; None = send no reasoning
    parameter (a model without reasoning)."""
    r = s.get("reasoning") or {}
    effort = r.get("on" if thinking else "off")
    if thinking and not effort:
        raise SystemExit(f"{s['name']}: configs/models.json gives no reasoning effort for thinking 'on'.")
    return effort

def to_openai_tools(tools):
    return [{"type": "function", "name": t["name"], "description": t.get("description", ""),
             "parameters": t["input_schema"], "strict": bool(t.get("strict"))} for t in tools]

def to_openai_input(msgs):
    """Anthropic-format messages -> Responses API input items, order preserved."""
    items = []
    for m in msgs:
        content = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        for b in content:
            t = b.get("type")
            if m["role"] == "user":
                if t == "tool_result":
                    out = b.get("content")
                    if isinstance(out, list):
                        out = "\n".join(x.get("text", "") for x in out)
                    items.append({"type": "function_call_output", "call_id": b["tool_use_id"], "output": out or ""})
                elif t == "text":
                    items.append({"role": "user", "content": [{"type": "input_text", "text": b["text"]}]})
            else:
                if t == "thinking" and b.get("_openai"):
                    items.append(b["_openai"])
                elif t == "text" and b.get("text"):
                    items.append({"role": "assistant", "content": b["text"]})
                elif t == "tool_use":
                    items.append({"type": "function_call", "call_id": b["id"], "name": b["name"],
                                  "arguments": json.dumps(b.get("input") or {})})
    return items

def openai_body(s, system, msgs, tools, thinking, schema, big):
    effort = openai_effort(s, thinking)
    body = {"model": s["api_id"], "instructions": system, "input": to_openai_input(msgs),
            "tools": to_openai_tools(tools), "parallel_tool_calls": False, "store": False,
            "max_output_tokens": max_tokens(bool(effort), big)}
    if effort:
        body["reasoning"] = {"effort": effort, "summary": "auto"}
        body["include"] = ["reasoning.encrypted_content"]
    if schema:
        body["tool_choice"] = "none"
        body["text"] = {"format": {"type": "json_schema", "name": "reply", "strict": True,
                                   "schema": {**schema, "additionalProperties": False}}}
    else:
        body["tool_choice"] = "auto"
    if not tools:
        for k in ("tools", "tool_choice", "parallel_tool_calls"):
            body.pop(k)
    return body

def from_openai(r):
    """Responses API reply -> Anthropic-shaped reply (content blocks and stop_reason)."""
    blocks = []
    for it in r.get("output") or []:
        t = it.get("type")
        if t == "reasoning":
            summary = "\n".join(x.get("text", "") for x in it.get("summary") or [])
            keep = {k: it[k] for k in ("type", "id", "encrypted_content", "summary") if k in it}
            blocks.append({"type": "thinking", "thinking": summary, "_openai": keep})
        elif t == "message":
            for part in it.get("content") or []:
                if part.get("type") == "output_text":
                    blocks.append({"type": "text", "text": part.get("text", "")})
                elif part.get("type") == "refusal":
                    blocks.append({"type": "text", "text": "(refusal) " + part.get("refusal", "")})
        elif t == "function_call":
            try:
                inp = json.loads(it.get("arguments") or "{}")
            except ValueError:
                inp = {"_unparsed_arguments": it.get("arguments")}
            blocks.append({"type": "tool_use", "id": it["call_id"], "name": it["name"], "input": inp})
    incomplete = r.get("status") == "incomplete" and (r.get("incomplete_details") or {}).get("reason") == "max_output_tokens"
    stop = "max_tokens" if incomplete else "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    u = r.get("usage") or {}
    details = u.get("input_tokens_details") or {}
    cached = details.get("cached_tokens") or 0
    uncached = (u.get("input_tokens") or 0) - cached
    # OpenAI bills cache writes (1.25x input) but may not report them. If the reply names them,
    # use that; otherwise count all uncached input as written, so the spend meter can only
    # overstate (by at most 25% of uncached input), never understate, and --max-cost holds.
    written = next((details[k] for k in ("cache_write_tokens", "cache_creation_tokens", "cache_creation_input_tokens")
                    if isinstance(details.get(k), int)), None)
    written = uncached if written is None else min(written, uncached)
    norm = dict(input=uncached - written, cache_write=written, cache_read=cached,
                output=u.get("output_tokens") or 0,
                reasoning=(u.get("output_tokens_details") or {}).get("reasoning_tokens"), reasoning_exact=True)
    return {"content": blocks, "stop_reason": stop, "usage": u, "usage_norm": norm}

def openai_generate(s, system, msgs, tools, thinking, schema, big):
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + api_key("openai")}
    return from_openai(post(OPENAI_URL, openai_body(s, system, msgs, tools, thinking, schema, big), headers))


# ---------------------------------------------------------------- ollama (local open-weight models)
OLLAMA_HOST = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
_ollama_ids = itertools.count()

def to_ollama_messages(system, msgs):
    """Anthropic-format messages -> Ollama chat messages. Earlier reasoning is not sent back
    (Qwen's chat template drops it anyway)."""
    out, names = [{"role": "system", "content": system}], {}
    for m in msgs:
        content = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        if m["role"] == "user":
            for b in content:
                if b.get("type") == "tool_result":
                    c = b.get("content")
                    if isinstance(c, list):
                        c = "\n".join(x.get("text", "") for x in c)
                    out.append({"role": "tool", "content": c or "", "tool_name": names.get(b["tool_use_id"], "")})
                elif b.get("type") == "text":
                    out.append({"role": "user", "content": b["text"]})
        else:
            text = "\n".join(b["text"] for b in content if b.get("type") == "text" and b.get("text"))
            calls = []
            for b in content:
                if b.get("type") == "tool_use":
                    names[b["id"]] = b["name"]
                    calls.append({"function": {"name": b["name"], "arguments": b.get("input") or {}}})
            msg = {"role": "assistant", "content": text}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out

def ollama_body(s, system, msgs, tools, thinking, schema, big):
    body = {"model": s["api_id"], "messages": to_ollama_messages(system, msgs), "stream": False,
            "options": {"num_ctx": s.get("num_ctx", 65536), "num_predict": max_tokens(thinking, big)},
            "keep_alive": "30m"}
    if s.get("think_toggle", True):
        body["think"] = bool(thinking)
    if schema:
        body["format"] = {**schema, "additionalProperties": False}
    else:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                           "parameters": t["input_schema"]}} for t in tools]
    return body

def estimated_tokens(body):
    """A deliberately high estimate (3 characters per token) of the prompt size."""
    return len(json.dumps(body["messages"]) + json.dumps(body.get("tools", []))) // 3

def from_ollama(r):
    m = r.get("message") or {}
    blocks = []
    if m.get("thinking"):
        blocks.append({"type": "thinking", "thinking": m["thinking"], "_full_reasoning": True})
    if m.get("content"):
        blocks.append({"type": "text", "text": m["content"]})
    for c in m.get("tool_calls") or []:
        f = c.get("function") or {}
        args = f.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"_unparsed_arguments": args}
        blocks.append({"type": "tool_use", "id": f"call_local_{next(_ollama_ids)}", "name": f.get("name", ""),
                       "input": args or {}})
    stop = "max_tokens" if r.get("done_reason") == "length" else \
        "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    norm = dict(input=r.get("prompt_eval_count") or 0, cache_write=0, cache_read=0, output=r.get("eval_count") or 0,
                reasoning=None, reasoning_exact=False)
    return {"content": blocks, "stop_reason": stop, "usage": {k: r.get(k) for k in ("prompt_eval_count", "eval_count",
            "total_duration", "load_duration")}, "usage_norm": norm}

def ollama_generate(s, system, msgs, tools, thinking, schema, big):
    body = ollama_body(s, system, msgs, tools, thinking, schema, big)
    need = estimated_tokens(body) + body["options"]["num_predict"]
    if need > body["options"]["num_ctx"]:
        raise RuntimeError(f"history of about {need} tokens would not fit num_ctx={body['options']['num_ctx']}; "
                           "Ollama would silently drop its start. Raise num_ctx or shorten the run.")
    return from_ollama(post(OLLAMA_HOST + "/api/chat", body, {"Content-Type": "application/json"}, timeout=3600))

def ollama_model_info(s):
    """The local model's digest (the pin for an open-weight run), or SystemExit with what to do."""
    try:
        with urllib.request.urlopen(OLLAMA_HOST + "/api/tags", timeout=5) as r:
            tags = json.loads(r.read())
    except (urllib.error.URLError, OSError):
        raise SystemExit(f"Ollama is not reachable at {OLLAMA_HOST}. Install it and start it (`ollama serve`).") from None
    for m in tags.get("models") or []:
        if m.get("name") == s["api_id"] or m.get("model") == s["api_id"]:
            return dict(digest=m.get("digest"), size=m.get("size"), details=m.get("details"))
    raise SystemExit(f"{s['api_id']} is not pulled. Run: ollama pull {s['api_id']}")


# ---------------------------------------------------------------- vllm (open-weight models on the cluster)
VLLM_BASE_URL = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")

def to_chat_messages(system, msgs):
    """Anthropic-format messages -> Chat Completions messages. Earlier reasoning is not sent
    back (Qwen's chat template drops it from past turns anyway)."""
    out = [{"role": "system", "content": system}]
    for m in msgs:
        content = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        if m["role"] == "user":
            for b in content:
                if b.get("type") == "tool_result":
                    c = b.get("content")
                    if isinstance(c, list):
                        c = "\n".join(x.get("text", "") for x in c)
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": c or ""})
                elif b.get("type") == "text":
                    out.append({"role": "user", "content": b["text"]})
        else:
            text = "\n".join(b["text"] for b in content if b.get("type") == "text" and b.get("text"))
            calls = [{"id": b["id"], "type": "function",
                      "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})}}
                     for b in content if b.get("type") == "tool_use"]
            msg = {"role": "assistant", "content": text}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out

def vllm_body(s, system, msgs, tools, thinking, schema, big):
    body = {"model": s["api_id"], "messages": to_chat_messages(system, msgs),
            "max_tokens": max_tokens(thinking, big),
            "chat_template_kwargs": {"enable_thinking": bool(thinking)},
            **(s.get("sampling") or {}).get("on" if thinking else "off", {})}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "reply", "strict": True, "schema": {**schema, "additionalProperties": False}}}
    elif tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                           "parameters": t["input_schema"]}} for t in tools]
        body["tool_choice"] = "auto"
        body["parallel_tool_calls"] = False
    return body

def from_vllm(r):
    choice = (r.get("choices") or [{}])[0]
    m = choice.get("message") or {}
    blocks = []
    reasoning = m.get("reasoning_content") or m.get("reasoning")
    if reasoning:
        blocks.append({"type": "thinking", "thinking": reasoning, "_full_reasoning": True})
    if m.get("content"):
        blocks.append({"type": "text", "text": m["content"]})
    for c in m.get("tool_calls") or []:
        f = c.get("function") or {}
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            args = {"_unparsed_arguments": f.get("arguments")}
        blocks.append({"type": "tool_use", "id": c.get("id") or f"call_local_{next(_ollama_ids)}",
                       "name": f.get("name", ""), "input": args if isinstance(args, dict) else {"_value": args}})
    stop = "max_tokens" if choice.get("finish_reason") == "length" else \
        "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    u = r.get("usage") or {}
    rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    norm = dict(input=u.get("prompt_tokens") or 0, cache_write=0, cache_read=0, output=u.get("completion_tokens") or 0,
                reasoning=rt, reasoning_exact=rt is not None)
    return {"content": blocks, "stop_reason": stop, "usage": u, "usage_norm": norm}

def vllm_generate(s, system, msgs, tools, thinking, schema, big):
    body = vllm_body(s, system, msgs, tools, thinking, schema, big)
    return from_vllm(post(VLLM_BASE_URL + "/chat/completions", body, {"Content-Type": "application/json"}, timeout=3600))

def vllm_model_info(s):
    """What the server says it is serving, or SystemExit with what to do."""
    try:
        with urllib.request.urlopen(VLLM_BASE_URL + "/models", timeout=10) as r:
            served = json.loads(r.read()).get("data") or []
    except (urllib.error.URLError, OSError):
        raise SystemExit(f"No vLLM server at {VLLM_BASE_URL}. Start one (slurm/queue_game_vllm.sbatch does).") from None
    for m in served:
        if m.get("id") == s["api_id"]:
            return dict(id=m.get("id"), root=m.get("root"), max_model_len=m.get("max_model_len"))
    raise SystemExit(f"the vLLM server at {VLLM_BASE_URL} does not serve {s['api_id']!r}: "
                     f"{[m.get('id') for m in served]}")


# ---------------------------------------------------------------- the interface
BACKENDS = {"anthropic": anthropic_generate, "openai": openai_generate, "ollama": ollama_generate,
            "vllm": vllm_generate}
_specs, _spec_lock = {}, threading.Lock()

def get_spec(model):
    with _spec_lock:
        if model not in _specs:
            _specs[model] = spec(model)
        return _specs[model]

def generate(model, system, msgs, tools, thinking, schema=None, big=True):
    """One model call. `thinking` is the study's on/off setting; configs/models.json says what
    it means for each model. `schema` asks for a JSON reply with tools off for that call."""
    s = get_spec(model)
    r = BACKENDS[s["provider"]](s, system, msgs, tools, thinking, schema, big)
    METER.add(model, r["usage_norm"], s["price_per_mtok"])
    return r

def check_ready(model):
    """Before a paid run: the model is configured and a key is available. Returns what to record."""
    s = spec(model)
    if s["provider"] == "ollama":
        return dict(provider="ollama", api_id=s["api_id"], price_per_mtok=s["price_per_mtok"], host=OLLAMA_HOST,
                    num_ctx=s.get("num_ctx"), local_model=ollama_model_info(s), key_source="none needed")
    if s["provider"] == "vllm":
        return dict(provider="vllm", api_id=s["api_id"], hf_repo=s.get("hf_repo"), hf_revision=s.get("hf_revision"),
                    price_per_mtok=s["price_per_mtok"], sampling=s.get("sampling"), host=VLLM_BASE_URL,
                    server=vllm_model_info(s), vllm_version=os.environ.get("VLLM_VERSION"),
                    serve_args=os.environ.get("VLLM_SERVE_ARGS"), slurm_job=os.environ.get("SLURM_JOB_ID"),
                    slurm_node=os.environ.get("SLURMD_NODENAME"), key_source="none needed")
    api_key(s["provider"])
    return dict(provider=s["provider"], api_id=s["api_id"], price_per_mtok=s["price_per_mtok"],
                thinking_map=s.get("reasoning") or {"off": s.get("thinking_off") or "disabled", "on": "adaptive, summarized"},
                effort=s.get("effort"), key_source=key_source(s["provider"]))
