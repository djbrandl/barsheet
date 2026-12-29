"""The wires to language models (core/wires.py), each against a stand-in that answers in its service's own form, and the list of
assistants with this PC's settings (core/assistants.py)."""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from film_production.core import assistant, assistants, wires  # noqa: E402
from film_production.core.wires import Said, Trouble  # noqa: E402

TOOL = ("fp", "the ledger", {"type": "object", "properties": {"args": {"type": "array", "items": {"type": "string"}}}, "required": ["args"]})
PICTURE = ("image/png", "aGk=")


class Service:
    """A stand-in: each request takes the next of `answers`: a dict (JSON), a list (its stream), (status, words[, headers])."""

    def __init__(self):
        self.answers, self.asked = [], []
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                me.asked.append((self.path, json.loads(self.rfile.read(n)) if n else None, dict(self.headers)))
                a = me.answers.pop(0)
                a = a(me.asked[-1][1]) if callable(a) else a
                code, more = (a[0], a[2] if len(a) > 2 else {}) if isinstance(a, tuple) else (200, {})
                raw = a[1].encode() if isinstance(a, tuple) else json.dumps(a).encode() if isinstance(a, dict) else stream(a, "chat" in self.path and "api" in self.path)
                self.send_response(code)
                for k, v in more.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()


def stream(rows, lines=False) -> bytes:
    if lines:
        return b"".join(json.dumps(x).encode() + b"\n" for x in rows)
    return b": OPENROUTER PROCESSING\n\n" + b"".join(b"data: " + (x if isinstance(x, str) else json.dumps(x)).encode() + b"\n\n" for x in rows)


@pytest.fixture
def service():
    s = Service()
    yield s
    s.httpd.shutdown()
    s.httpd.server_close()


def begun(kind, service, key="k-123456789", context=0, talk=None, **kw):
    w = wires.WIRES[kind]("Stand-in", service.url, key, "m-1", context, **kw)
    w.begin("SYSTEM", talk or [Said("user", "hello")], [TOOL])
    return w


def one(w):
    heard, thought = [], []
    return w.step(heard.append, lambda: thought.append(1)), "".join(heard), len(thought)


# --------------------------------------------------------------------------- each form: a tool call, then the answer
def test_responses_sends_every_item_back_in_order(service):
    thinking = {"type": "reasoning", "id": "rs_1", "encrypted_content": "zzz", "summary": []}
    call = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "fp", "arguments": '{"args": ["status", "w"]}'}
    said = {"type": "message", "id": "msg_1", "role": "assistant", "phase": "final_answer", "content": [{"type": "output_text", "text": "Done."}]}
    service.answers = [
        [{"type": "response.output_item.added", "item": {"type": "reasoning"}}, {"type": "response.output_item.done", "item": thinking},
         {"type": "response.output_item.done", "item": call}, {"type": "response.completed", "response": {"usage": {"input_tokens": 9, "output_tokens": 2}}}],
        [{"type": "response.output_text.delta", "delta": "Do"}, {"type": "response.output_text.delta", "delta": "ne."},
         {"type": "response.output_item.done", "item": said}, {"type": "response.completed", "response": {}}]]
    w = begun("responses", service)
    step, heard, thought = one(w)
    assert [(c.id, c.name, c.args) for c in step.calls] == [("call_1", "fp", {"args": ["status", "w"]})] and thought == 1 and step.used == (9, 2)
    w.answer([(step.calls[0], "fine", False)], [PICTURE])
    step, heard, _ = one(w)
    assert (heard, step.text, step.calls) == ("Done.", "Done.", [])
    path, body, headers = service.asked[1]
    assert path == "/responses" and headers["Authorization"] == "Bearer k-123456789"
    assert body["store"] is False and body["instructions"] == "SYSTEM" and body["tools"][0]["name"] == "fp" and body["tools"][0]["strict"] is False
    assert body["input"][:4] == [{"role": "user", "content": "hello"}, thinking, call, {"type": "function_call_output", "call_id": "call_1", "output": "fine"}]
    assert body["input"][4]["content"][0] == {"type": "input_image", "image_url": "data:image/png;base64,aGk="}


def test_messages_sends_the_thinking_back_and_the_answers_in_one_message(service):
    def block(i, start, *deltas):
        return [{"type": "content_block_start", "index": i, "content_block": start},
                *({"type": "content_block_delta", "index": i, "delta": d} for d in deltas), {"type": "content_block_stop", "index": i}]
    service.answers = [
        [{"type": "message_start", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 7}}},
         *block(0, {"type": "thinking", "thinking": "", "signature": ""}, {"type": "signature_delta", "signature": "sig"}),
         *block(1, {"type": "text", "text": ""}, {"type": "text_delta", "text": "Looking."}),
         *block(2, {"type": "tool_use", "id": "tu_1", "name": "fp", "input": {}}, {"type": "input_json_delta", "partial_json": '{"args": ["st'},
                {"type": "input_json_delta", "partial_json": 'atus"]}'}),
         *block(3, {"type": "tool_use", "id": "tu_2", "name": "fp", "input": {}}, {"type": "input_json_delta", "partial_json": '{"args": ['}),
         {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 3}}, {"type": "message_stop"}],
        [*block(0, {"type": "text", "text": ""}, {"type": "text_delta", "text": "Done."}), {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}]]
    w = begun("messages", service)
    step, heard, thought = one(w)
    assert [c.args for c in step.calls] == [{"args": ["status"]}, None] and heard == "Looking." and thought == 1 and step.used == (12, 3)
    w.answer([(step.calls[0], "fine", False), (step.calls[1], "bad", True)], [PICTURE])
    assert one(w)[1] == "Done."
    _, body, headers = service.asked[1]
    assert headers["X-Api-Key"] == "k-123456789" and headers["Anthropic-Version"] == wires.ANTHROPIC_VERSION and "Authorization" not in headers
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    answers = body["messages"][2]["content"]
    assert [x["type"] for x in answers] == ["tool_result", "tool_result", "image", "text"] and answers[1]["is_error"] is True
    assert not {"temperature", "top_p", "tool_choice"} & set(body)


def test_chat_joins_the_pieces_of_a_call_and_keeps_geminis_mark(service):
    def piece(**d):
        return {"choices": [{"delta": d}]}
    mark = {"google": {"thought_signature": "sig"}}
    service.answers = [
        [piece(content="<think>hm</think>Let me "), piece(content="look."),
         piece(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "fp", "arguments": '{"args":'}}]),
         piece(tool_calls=[{"index": 0, "function": {"arguments": ' ["status"]}'}}]),
         piece(tool_calls=[{"id": "c2", "extra_content": mark, "function": {"name": "fp", "arguments": '{"args": ["next"]}'}}]),
         {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}, {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 1}}, "[DONE]"],
        [piece(content="Done."), {"choices": [{"delta": {}, "finish_reason": "stop"}]}]]
    w = begun("chat", service)
    step, heard, thought = one(w)
    assert heard == "Let me look." and thought == 1 and step.used == (4, 1)
    assert [(c.id, c.args) for c in step.calls] == [("c1", {"args": ["status"]}), ("c2", {"args": ["next"]})]
    w.answer([(c, "fine", False) for c in step.calls])
    assert one(w)[1] == "Done."
    path, body, _ = service.asked[1]
    sent = body["messages"]
    assert path == "/chat/completions" and sent[0] == {"role": "system", "content": "SYSTEM"}
    assert sent[2]["tool_calls"][1] == {"type": "function", "id": "c2", "extra_content": mark, "function": {"name": "fp", "arguments": '{"args": ["next"]}'}}
    assert sent[3:] == [{"role": "tool", "tool_call_id": "c1", "content": "fine"}, {"role": "tool", "tool_call_id": "c2", "content": "fine"}]


def test_ollama_is_told_the_room_and_gets_its_own_form_back(service):
    service.answers = [
        [{"message": {"thinking": "hm"}}, {"message": {"content": "", "tool_calls": [{"function": {"index": 0, "name": "fp", "arguments": {"args": ["status"]}}}]}},
         {"done": True, "done_reason": "stop", "prompt_eval_count": 8, "eval_count": 2}],
        [{"message": {"content": "Done."}}, {"done": True, "done_reason": "stop"}]]
    w = begun("ollama", service, key="", context=16384)
    step, _, thought = one(w)
    assert step.calls[0].args == {"args": ["status"]} and thought == 1
    w.answer([(step.calls[0], "fine", False)])
    assert one(w)[1] == "Done."
    path, body, headers = service.asked[1]
    assert path == "/api/chat" and body["options"] == {"num_ctx": 16384} and "Authorization" not in headers
    assert body["messages"][2]["thinking"] == "hm" and body["messages"][3] == {"role": "tool", "tool_name": "fp", "content": "fine"}


def test_lmstudio_is_asked_for_the_room_before_the_first_step(service):
    row = {"type": "llm", "key": "m-1", "max_context_length": 40000, "loaded_instances": [], "capabilities": {"vision": True, "trained_for_tool_use": True}}
    service.answers = [{"models": [row, {"type": "embedding", "key": "e"}]}, {"status": "loaded"}, {"models": [row]}]
    w = begun("lmstudio", service, context=65536)
    w.ready()
    assert w.context == 40000 and service.asked[1][1] == {"model": "m-1", "context_length": 40000}
    assert w.models() == [assistant.Model("m-1", "", 40000, None, True, True)]
    service.answers = [{"models": [{**row, "loaded_instances": [{"config": {"context_length": 8192}}]}]}]
    w.ready()
    assert w.context == 8192 and not service.answers  # what is loaded is not loaded again


# --------------------------------------------------------------------------- what goes wrong
@pytest.mark.parametrize("status, words, kind, says", [
    (401, "Incorrect API key provided: sk-abc123def456", "key", "did not accept the key"),
    (429, '{"error": {"code": "insufficient_quota"}}', "quota", "nothing left to spend"),
    (404, '{"error": "model \\"m-1\\" not found"}', "model", "no model called m-1"),
    (400, "maximum context length is 8192 tokens", "room", "too long"),
    (400, "m-1 does not support tools", "tools", "cannot use tools"),
    (400, "something else", "refused", "did not take the request"),
    (302, "", "odd", "another address")])
def test_a_refusal_is_a_plain_sentence_without_the_key(service, status, words, kind, says):
    service.answers = [(status, words, {"Location": "http://127.0.0.1:9/"} if status == 302 else {})]
    with pytest.raises(Trouble) as e:
        one(begun("chat", service))
    assert e.value.kind == kind and says in str(e.value) and "sk-abc" not in e.value.raw + str(e.value) and "k-123456789" not in e.value.raw


def test_a_busy_service_is_asked_again_and_a_half_answer_is_not(service, monkeypatch):
    waits = []
    monkeypatch.setattr(wires.time, "sleep", waits.append)
    good = [{"choices": [{"delta": {"content": "Hi"}, "finish_reason": "stop"}]}]
    service.answers = [(503, "busy", {"Retry-After": "5"}), good]
    assert one(begun("chat", service))[1] == "Hi" and waits == [5.0]
    service.answers = [[{"choices": [{"delta": {"content": "Hi"}}]}, {"error": {"code": 502, "message": "Provider disconnected"}, "choices": []}], good]
    with pytest.raises(Trouble, match="in the middle"):
        one(begun("chat", service))
    assert len(service.answers) == 1


def test_a_service_that_is_not_there(service):
    w = wires.WIRES["ollama"]("Ollama", "http://127.0.0.1:9", "", "m", 8192)
    w.begin("S", [Said("user", "x")], [])
    with pytest.raises(Trouble, match="Is it running"):
        w.step()


def test_a_stream_that_breaks_off_is_no_answer(service):
    for kind, rows in (("responses", [{"type": "response.output_text.delta", "delta": "Hal"}]), ("messages", []), ("ollama", [{"message": {"content": "Hal"}}])):
        service.answers = [rows]
        with pytest.raises(Trouble) as e:
            one(begun(kind, service, context=8192))
        assert e.value.kind == "cut"


def test_old_answers_make_room_and_a_text_that_never_fits_says_so(service):
    good = [{"message": {"content": "Hi"}}, {"done": True}]
    w = begun("ollama", service, context=8192)
    call = wires.Call("1", "fp", {})
    for _ in range(4):
        w.answer([(call, "word " * 1800, False)])
    service.answers = [good]
    one(w)
    kept = [m["content"] == wires.GONE for m in service.asked[0][1]["messages"] if m["role"] == "tool"]
    assert kept == [True, True, False, False] or kept == [True, True, True, False]
    with pytest.raises(Trouble) as e:
        one(begun("ollama", service, context=8192, talk=[Said("user", "word " * 12000)]))
    assert e.value.kind == "room" and "Settings" in str(e.value)


def test_the_models_are_listed_without_those_that_do_not_talk(service):
    service.answers = [{"data": [{"id": "gpt-a", "created": 1}, {"id": "gpt-b", "created": 9}, {"id": "text-embedding-3"}, {"id": "whisper-1"}]}]
    assert [m.id for m in begun("responses", service).models()] == ["gpt-b", "gpt-a"]
    service.answers = [{"data": [{"id": "x/y", "name": "Y", "context_length": 9, "supported_parameters": ["tools"],
                                  "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
                                 {"id": "x/z", "architecture": {"output_modalities": ["image"]}}]}]
    assert begun("chat", service).models() == [assistant.Model("x/y", "Y", 9, None, True, True)]
    service.answers = [{"models": [{"name": "qwen"}, {"name": "nomic"}]},
                       {"capabilities": ["completion", "tools"], "model_info": {"q.context_length": 4096}}, {"capabilities": ["embedding"]}]
    assert begun("ollama", service).models() == [assistant.Model("qwen", "", 4096, None, True, False)]


# --------------------------------------------------------------------------- the list and this PC's settings
@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("BARSHEET_LOCAL", str(tmp_path / "barsheet.local.json"))
    monkeypatch.setattr(assistant, "KEYS", tmp_path / "keys")
    for a in assistants.ASSISTANTS.values():
        monkeypatch.delenv(a.key_env or "NONE", raising=False)
    return tmp_path


def test_who_a_name_means():
    assert (assistants.named("opus").id, assistants.named("opus").model) == ("claude", "opus")
    c = assistants.named("ollama:qwen3:8b")
    assert (c.id, c.model, str(c)) == ("ollama", "qwen3:8b", "ollama:qwen3:8b")
    assert str(assistants.named("opus")) == "opus" and str(assistants.named("gemini")) == "gemini"
    assert all(assistants.named(x) is None for x in ("", None, "nobody", "claude:opus", "openai:", "openai:a\nb", 3))


def test_the_settings_keep_what_else_the_file_holds(pc):
    f = pc / "barsheet.local.json"
    f.write_text('{"comfy_home": "C:/x"}', encoding="utf-8")
    assistants.set_up("ollama", {"model": "qwen", "context": 16384})
    assistants.set_default("ollama")
    assert json.loads(f.read_text(encoding="utf-8")) == {"comfy_home": "C:/x", "assistants": {"ollama": {"model": "qwen", "context": 16384}}, "assistant": "ollama"}
    assert assistants.default().id == "ollama" and assistants.model_of(assistants.default()) == "qwen"
    assistants.set_up("ollama", {"model": "", "context": None})
    assistants.set_default("")
    assert json.loads(f.read_text(encoding="utf-8")) == {"comfy_home": "C:/x"}
    f.write_text("{oops", encoding="utf-8")
    with pytest.raises(ValueError, match="does not read"):
        assistants.set_default("ollama")
    assert f.read_text(encoding="utf-8") == "{oops"


@pytest.mark.parametrize("url", ["http://example.com/v1", "ftp://127.0.0.1", "https://me:pw@host/", "http://", "https://x/?a=1"])
def test_an_address_that_is_not_taken(pc, url):
    with pytest.raises(ValueError):
        assistants.set_up("other", {"url": url})


def test_a_key_goes_only_to_its_makers_address(pc):
    with pytest.raises(ValueError, match="its maker's"):
        assistants.set_up("openai", {"url": "https://example.com/v1"})
    (pc / "barsheet.local.json").write_text('{"assistants": {"openai": {"url": "https://example.com/v1"}}}', encoding="utf-8")
    assert assistants.url_of(assistants.ASSISTANTS["openai"]) == "https://api.openai.com/v1"
    assistants.set_up("other", {"url": "http://192.168.1.5:8000/v1/"})
    assert assistants.url_of(assistants.ASSISTANTS["other"]) == "http://192.168.1.5:8000/v1"


def test_a_key_is_kept_in_its_own_file_and_looked_for_by_name(pc):
    a = assistants.ASSISTANTS["openai"]
    assert assistants.missing(a, "m") == "It needs a key."
    with pytest.raises(ValueError, match="no key"):
        assistants.set_key("openai", "two words")
    assistants.set_key("openai", " sk-test-0123456789 \n")
    assert a.key_file.read_text() == "sk-test-0123456789" and assistants.missing(a, "m") is None and assistants.missing(a) == "Choose one of its models."
    assert "sk-test" not in ((pc / "barsheet.local.json").read_text() if (pc / "barsheet.local.json").exists() else "")
    assistants.set_key("openai", "")
    assert not a.key_file.exists()


def test_where_the_words_go(pc):
    where = lambda x: assistants.goes_to(assistants.named(x))  # noqa: E731
    assert where("ollama:qwen") is None and where("ollama:gpt-oss:120b-cloud") == "Ollama's own machines" and where("openai") == "OpenAI"
    assistants.set_up("ollama", {"url": "http://192.168.1.5:11434"})
    assert where("ollama:qwen") == "192.168.1.5"


def test_every_key_file_is_one_git_ignores():
    ignored = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
    assert "pipelines/film/tools/*.txt" in ignored and "barsheet.local.json" in ignored
    assert all(a.key_file.parent.as_posix().endswith("pipelines/film/tools") and a.key_file.suffix == ".txt" for a in assistants.ASSISTANTS.values())


@pytest.mark.parametrize("end", [None, "length"])
def test_an_answer_that_breaks_off_is_not_kept_as_a_whole_one(service, end):
    service.answers = [[{"choices": [{"delta": {"content": "Half an"}}]}, *([{"choices": [{"delta": {}, "finish_reason": end}]}] if end else [])]]
    with pytest.raises(wires.Trouble) as e:
        one(begun("chat", service))
    assert e.value.kind == "cut"


def test_a_key_stays_behind_when_the_address_moves(pc):
    a = assistants.ASSISTANTS["other"]
    assistants.set_up("other", {"url": "https://one.example/v1", "model": "m"})
    assistants.set_key("other", "sk-test-0123456789")
    assistants.set_up("other", {"url": "https://one.example/v2"})
    assert a.key_file.exists()
    assistants.set_up("other", {"url": "https://two.example/v1"})
    assert not a.key_file.exists()


def test_only_this_pc_is_this_pc(pc):
    assert all(assistant.this_pc(h) for h in ("localhost", "127.0.0.1", "127.8.8.8", "::1"))
    assert not any(assistant.this_pc(h) for h in ("127.0.0.1.evil.example", "127.evil.example", "192.168.1.5", ""))
    with pytest.raises(ValueError, match="https"):
        assistants.set_up("other", {"url": "http://127.0.0.1.evil.example/v1"})
    assert assistants.goes_to(assistants.named("ollama:Big-CLOUD")) == "Ollama's own machines"
