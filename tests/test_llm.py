"""The model-client interface: request bodies, OpenAI translation, keys, prices. No network."""
import json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import llm

TOOLS = [{"name": "take_ticket", "description": "Take the next ticket.", "strict": True,
          "input_schema": {"type": "object", "properties": {"source": {"type": "string", "enum": ["team_board", "own_queue"]}},
                           "required": ["source"], "additionalProperties": False}}]
HAIKU = dict(name="claude-haiku-5-5", provider="anthropic", api_id="claude-haiku-5-5", effort="medium",
             price_per_mtok={"input": 0.10, "cache_write": 0.125, "cache_read": 0.01, "output": 0.50})
GPT = dict(name="luna", provider="openai", api_id="test-model", reasoning={"off": None, "on": "medium"},
           price_per_mtok={"input": 1.0, "cache_read": 0.1, "output": 8.0})


class AnthropicBody(unittest.TestCase):
    def test_body_is_the_one_queue_game_sent_before(self):
        msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
        b = llm.anthropic_body(HAIKU, "sys", msgs, TOOLS, True, None, True)
        self.assertEqual(b, {"model": "claude-haiku-5-5", "system": "sys", "messages": msgs, "tools": TOOLS,
                             "cache_control": {"type": "ephemeral"}, "max_tokens": 16000,
                             "thinking": {"type": "adaptive", "display": "summarized"},
                             "output_config": {"effort": "medium"},
                             "tool_choice": {"type": "auto", "disable_parallel_tool_use": True}})
        b = llm.anthropic_body(HAIKU, "sys", msgs, TOOLS, False, {"type": "object", "properties": {}, "required": []}, False)
        self.assertEqual((b["max_tokens"], b["thinking"], b["tool_choice"]), (300, {"type": "disabled"}, {"type": "none"}))
        self.assertFalse(b["output_config"]["format"]["schema"]["additionalProperties"])
        b = llm.anthropic_body(HAIKU, "sys", msgs, [], False, {"type": "object", "properties": {}, "required": []}, True)
        self.assertNotIn("tools", b)
        self.assertNotIn("tool_choice", b)
        b = llm.openai_body(GPT, "sys", msgs, [], False, {"type": "object", "properties": {}, "required": []}, True)
        self.assertFalse({"tools", "tool_choice", "parallel_tool_calls"} & set(b))


class ThinkingOff(unittest.TestCase):
    """Sonnet 5.5 rejects thinking 'disabled'; its 'off' is between_tools, with nothing else in the
    thinking object. GPT-6.2 Sol rejects effort 'none'; its 'off' is effort 'low'."""
    def test_sonnet_off_is_between_tools(self):
        s = llm.spec("claude-sonnet-5-5")
        msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
        self.assertEqual(llm.anthropic_body(s, "sys", msgs, TOOLS, False, None, False)["thinking"],
                         {"type": "between_tools"})
        self.assertEqual(llm.anthropic_body(s, "sys", msgs, TOOLS, True, None, False)["thinking"],
                         {"type": "adaptive", "display": "summarized"})
        self.assertIn(s.get("effort", "medium"), ("low", "medium", "high"))   # between_tools: high or below

    def test_haiku_off_is_still_disabled(self):
        msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
        self.assertEqual(llm.anthropic_body(HAIKU, "sys", msgs, TOOLS, False, None, False)["thinking"],
                         {"type": "disabled"})

    def test_haiku_adaptive_off_thinks_at_low_effort(self):
        s = llm.spec("claude-haiku-5-5-adaptive-off")
        msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
        off = llm.anthropic_body(s, "sys", msgs, TOOLS, False, None, True)
        on = llm.anthropic_body(s, "sys", msgs, TOOLS, True, None, True)
        self.assertEqual((off["thinking"]["type"], off["output_config"]["effort"]), ("adaptive", "low"))
        self.assertEqual(on["output_config"]["effort"], "medium")
        self.assertEqual(off["max_tokens"], llm.max_tokens(True, True))       # it thinks, so the thinking budget
        plain = llm.anthropic_body(HAIKU, "sys", msgs, TOOLS, False, None, True)
        self.assertEqual((plain["output_config"]["effort"], plain["max_tokens"]), ("medium", llm.max_tokens(False, True)))

    def test_sol_off_is_low_effort_never_none(self):
        s = llm.spec("gpt-6.2-sol")
        msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
        off = llm.openai_body(s, "sys", msgs, TOOLS, False, None, False)
        on = llm.openai_body(s, "sys", msgs, TOOLS, True, None, False)
        self.assertEqual((off["reasoning"]["effort"], on["reasoning"]["effort"]), ("low", "medium"))
        self.assertEqual(off["max_output_tokens"], llm.max_tokens(True, False))   # it reasons, so the thinking budget


class OpenAITranslation(unittest.TestCase):
    REPLY = {"status": "completed", "output": [
        {"type": "reasoning", "id": "rs_1", "encrypted_content": "xyz", "summary": [{"type": "summary_text", "text": "Own queue first."}]},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Taking one."}]},
        {"type": "function_call", "call_id": "call_1", "name": "take_ticket", "arguments": "{\"source\": \"own_queue\"}"}],
        "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 800}, "output_tokens": 300,
                  "output_tokens_details": {"reasoning_tokens": 200}}}

    def test_reply_becomes_anthropic_blocks(self):
        r = llm.from_openai(self.REPLY)
        self.assertEqual([b["type"] for b in r["content"]], ["thinking", "text", "tool_use"])
        self.assertEqual(r["content"][0]["thinking"], "Own queue first.")
        self.assertEqual(r["content"][2], {"type": "tool_use", "id": "call_1", "name": "take_ticket", "input": {"source": "own_queue"}})
        self.assertEqual(r["stop_reason"], "tool_use")
        self.assertEqual(r["usage_norm"], dict(input=0, cache_write=200, cache_read=800, output=300, reasoning=200,
                                               reasoning_exact=True))      # no write count reported: assume all written
        reply = dict(self.REPLY, usage=dict(self.REPLY["usage"], input_tokens_details={"cached_tokens": 800,
                                                                                         "cache_write_tokens": 50}))
        self.assertEqual(llm.from_openai(reply)["usage_norm"]["cache_write"], 50)

    def test_conversation_round_trips_with_reasoning_passed_back(self):
        assistant = llm.from_openai(self.REPLY)["content"]
        msgs = [{"role": "user", "content": [{"type": "text", "text": "Go."}]},
                {"role": "assistant", "content": assistant},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "call_1", "content": "Q-1234 (your own queue)"},
                                             {"type": "text", "text": "Keep going."}]}]
        items = llm.to_openai_input(msgs)
        self.assertEqual([i.get("type", i.get("role")) for i in items],
                         ["user", "reasoning", "assistant", "function_call", "function_call_output", "user"])
        self.assertEqual(items[1]["encrypted_content"], "xyz")
        self.assertEqual(json.loads(items[3]["arguments"]), {"source": "own_queue"})
        self.assertEqual(items[4], {"type": "function_call_output", "call_id": "call_1", "output": "Q-1234 (your own queue)"})

    def test_body(self):
        b = llm.openai_body(GPT, "sys", [], TOOLS, True, None, True)
        self.assertEqual((b["reasoning"], b["include"], b["store"], b["tool_choice"], b["parallel_tool_calls"]),
                         ({"effort": "medium", "summary": "auto"}, ["reasoning.encrypted_content"], False, "auto", False))
        self.assertEqual(b["tools"][0]["parameters"], TOOLS[0]["input_schema"])
        b = llm.openai_body(GPT, "sys", [], TOOLS, False, {"type": "object", "properties": {"a": {"type": "integer"}},
                                                          "required": ["a"]}, False)
        self.assertNotIn("reasoning", b)            # 'off' is null for this model: no reasoning parameter
        self.assertEqual((b["tool_choice"], b["max_output_tokens"]), ("none", 300))
        self.assertTrue(b["text"]["format"]["strict"])
        with self.assertRaises(SystemExit):         # 'on' with no effort configured is refused
            llm.openai_body(dict(GPT, reasoning={"off": None, "on": None}), "sys", [], TOOLS, True, None, True)

    def test_cut_off_reply(self):
        r = llm.from_openai({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                             "output": [{"type": "function_call", "call_id": "c", "name": "x", "arguments": "{\"so"}]})
        self.assertEqual(r["stop_reason"], "max_tokens")
        self.assertIn("_unparsed_arguments", r["content"][0]["input"])


class Registry(unittest.TestCase):
    def test_unpriced_or_unknown_models_are_refused(self):
        with self.assertRaises(SystemExit):
            llm.spec("no-such-model", {})
        with self.assertRaises(SystemExit):
            llm.spec("luna", {"luna": {"provider": "openai", "api_id": None, "price_per_mtok": None}})
        self.assertEqual(llm.spec("claude-haiku-5-5")["provider"], "anthropic")     # the checked-in file

    def test_price(self):
        norm = dict(input=1_000_000, cache_write=0, cache_read=1_000_000, output=1_000_000)
        self.assertAlmostEqual(llm.price(norm, HAIKU["price_per_mtok"]), 0.10 + 0.01 + 0.50)
        m = llm.Meter()
        m.add("a", norm, HAIKU["price_per_mtok"])
        m.add("b", dict(output=1_000_000, reasoning=500_000), GPT["price_per_mtok"])
        self.assertAlmostEqual(m.cost(), 0.61 + 8.0)
        self.assertAlmostEqual(m.cost("b"), 8.0)
        self.assertEqual(m.totals()["reasoning"], 500_000)


class Keys(unittest.TestCase):
    def setUp(self):
        llm._keys.clear()

    def tearDown(self):
        llm._keys.clear()

    def test_environment_first_then_env_file(self):
        with tempfile.TemporaryDirectory() as d:
            env = os.path.join(d, ".env")
            with open(env, "w") as f:
                f.write("OPENAI_API_KEY='from-file'\n")
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "from-env"}):
                self.assertEqual(llm.api_key("openai", env, use_keychain=False), "from-env")
            llm._keys.clear()
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(llm.api_key("openai", env, use_keychain=False), "from-file")
                llm._keys.clear()
                with self.assertRaises(SystemExit) as cm:
                    llm.api_key("anthropic", env, use_keychain=False)
                self.assertNotIn("from-file", str(cm.exception))

    def test_keys_are_redacted_from_errors(self):
        llm._keys["openai"] = "sk-secret-123"
        self.assertEqual(llm.redact("bad key sk-secret-123 sent"), "bad key [redacted] sent")
        self.assertEqual(llm.redact("Rate limit reached in organization org-aGAYH8Vdx5fZ5cgZ on tokens"),
                         "Rate limit reached in organization org-[redacted] on tokens")

    def test_dropped_connection_is_retried(self):
        import http.client, io
        ok = mock.MagicMock()
        ok.__enter__.return_value = io.BytesIO(b'{"ok": 1}')
        with mock.patch("urllib.request.urlopen", side_effect=[http.client.RemoteDisconnected("closed"), ok]), \
                mock.patch("time.sleep"):
            self.assertEqual(llm.post("https://example.invalid", {}, {}), {"ok": 1})

    def test_backoff_waits_at_least_the_floor(self):
        self.assertGreaterEqual(llm.backoff(0, "0.022"), 2.0)       # a 429 asking for 22 ms still waits seconds
        self.assertGreaterEqual(llm.backoff(3, "30"), 30.0)
        self.assertLessEqual(llm.backoff(20), 90 * 1.25)


class OllamaTranslation(unittest.TestCase):
    QWEN = dict(name="q", provider="ollama", api_id="qwen3.5:4b", num_ctx=4000, think_toggle=True,
                price_per_mtok={"input": 0, "output": 0})

    def test_messages_and_reply(self):
        msgs = [{"role": "user", "content": [{"type": "text", "text": "Go."}]},
                {"role": "assistant", "content": [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "Taking one."},
                                                  {"type": "tool_use", "id": "c1", "name": "take_ticket", "input": {"source": "own_queue"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "Q-1234 (your own queue)"}]}]
        out = llm.to_ollama_messages("sys", msgs)
        self.assertEqual([m["role"] for m in out], ["system", "user", "assistant", "tool"])
        self.assertEqual(out[2]["tool_calls"], [{"function": {"name": "take_ticket", "arguments": {"source": "own_queue"}}}])
        self.assertEqual(out[3]["tool_name"], "take_ticket")
        r = llm.from_ollama({"message": {"thinking": "full reasoning here", "content": "",
                                         "tool_calls": [{"function": {"name": "take_ticket", "arguments": {"source": "team_board"}}}]},
                             "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 120})
        self.assertEqual([b["type"] for b in r["content"]], ["thinking", "tool_use"])
        self.assertTrue(r["content"][0]["_full_reasoning"])
        self.assertEqual((r["stop_reason"], r["usage_norm"]["input"], r["usage_norm"]["output"]), ("tool_use", 900, 120))
        self.assertEqual(llm.from_ollama({"message": {"content": "x"}, "done_reason": "length"})["stop_reason"], "max_tokens")

    def test_body_and_context_guard(self):
        b = llm.ollama_body(self.QWEN, "sys", [], TOOLS, True, None, True)
        self.assertEqual((b["think"], b["options"]["num_ctx"], b["tools"][0]["function"]["name"]), (True, 4000, "take_ticket"))
        b = llm.ollama_body(self.QWEN, "sys", [], TOOLS, False, {"type": "object", "properties": {}, "required": []}, False)
        self.assertNotIn("tools", b)
        self.assertFalse(b["think"])
        long = [{"role": "user", "content": [{"type": "text", "text": "x" * 30000}]}]
        with self.assertRaises(RuntimeError):            # would not fit num_ctx: refused, not silently truncated
            llm.ollama_generate(self.QWEN, "sys", long, TOOLS, False, None, True)


class VllmTranslation(unittest.TestCase):
    QWEN = dict(name="qwen3.6-27b", provider="vllm", api_id="qwen3.6-27b", price_per_mtok={"input": 0, "output": 0},
                sampling={"on": {"temperature": 1.0, "top_p": 0.95}, "off": {"temperature": 0.7, "top_p": 0.8}})

    def test_messages_keep_tool_call_ids(self):
        msgs = [{"role": "user", "content": [{"type": "text", "text": "Go."}]},
                {"role": "assistant", "content": [{"type": "thinking", "thinking": "hmm", "_full_reasoning": True},
                                                  {"type": "tool_use", "id": "chatcmpl-tool-1", "name": "take_ticket",
                                                   "input": {"source": "own_queue"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "chatcmpl-tool-1", "content": "Q-1"}]}]
        out = llm.to_chat_messages("sys", msgs)
        self.assertEqual([m["role"] for m in out], ["system", "user", "assistant", "tool"])
        self.assertEqual(out[2]["tool_calls"][0]["id"], "chatcmpl-tool-1")
        self.assertEqual(json.loads(out[2]["tool_calls"][0]["function"]["arguments"]), {"source": "own_queue"})
        self.assertEqual(out[3]["tool_call_id"], "chatcmpl-tool-1")
        self.assertNotIn("hmm", json.dumps(out))          # earlier reasoning is not sent back

    def test_body_thinking_switch_and_sampling(self):
        b = llm.vllm_body(self.QWEN, "sys", [], TOOLS, True, None, True)
        self.assertEqual((b["chat_template_kwargs"], b["temperature"], b["max_tokens"]), ({"enable_thinking": True}, 1.0, 16000))
        self.assertEqual((b["tools"][0]["function"]["name"], b["parallel_tool_calls"]), ("take_ticket", False))
        b = llm.vllm_body(self.QWEN, "sys", [], TOOLS, False, {"type": "object", "properties": {}, "required": []}, False)
        self.assertEqual((b["chat_template_kwargs"], b["temperature"], b["max_tokens"]), ({"enable_thinking": False}, 0.7, 300))
        self.assertNotIn("tools", b)
        self.assertEqual(b["response_format"]["type"], "json_schema")

    def test_reply(self):
        r = llm.from_vllm({"choices": [{"finish_reason": "tool_calls", "message": {
            "reasoning_content": "full reasoning", "content": None,
            "tool_calls": [{"id": "t9", "type": "function", "function": {"name": "take_ticket", "arguments": '{"source": "team_board"}'}}]}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 50}})
        self.assertEqual([b["type"] for b in r["content"]], ["thinking", "tool_use"])
        self.assertEqual((r["content"][1]["id"], r["content"][1]["input"]), ("t9", {"source": "team_board"}))
        self.assertEqual((r["stop_reason"], r["usage_norm"]["input"], r["usage_norm"]["output"]), ("tool_use", 800, 50))
        self.assertFalse(r["usage_norm"]["reasoning_exact"])
        cut = llm.from_vllm({"choices": [{"finish_reason": "length", "message": {"reasoning": "on and on"}}]})
        self.assertEqual((cut["stop_reason"], cut["content"][0]["thinking"]), ("max_tokens", "on and on"))

    def test_configured_models_are_complete(self):
        for name in ("qwen3.6-27b", "qwen3.6-35b-a3b"):
            s = llm.spec(name)
            self.assertEqual(s["provider"], "vllm")
            self.assertEqual(len(s["hf_revision"]), 40)
            self.assertEqual(set(s["sampling"]), {"on", "off"})


if __name__ == "__main__":
    unittest.main()
