from __future__ import annotations

import json

import pytest

from skillab_hub.chat import ChatSession, find_format, find_skill, parse_intent
from skillab_hub.llm import LLMClient, llm_from_env

NAMES = ["pdf-tools", "csv-analyzer", "commit-message-writer", "misc-helper"]


@pytest.mark.parametrize("text,action,args", [
    ("find me a skill for PDFs", "search", {"query": "pdfs"}),
    ("search for csv", "search", {"query": "csv"}),
    ("is there anything for git commits?", "search", {"query": "anything for git commits"}),
    ("convert this to cursor rules", "convert", {"skill": None, "to": "cursor"}),
    ("export pdf-tools to Gemini CLI", "convert", {"skill": "pdf-tools", "to": "gemini"}),
    ("turn csv analyzer into an openai gpt", "convert", {"skill": "csv-analyzer", "to": "openai"}),
    ("what changed in 1.1?", "diff", {"skill": None, "versions": ["1.1"]}),
    ("diff pdf-tools 1.0.0 1.1.0", "diff", {"skill": "pdf-tools", "versions": ["1.0.0", "1.1.0"]}),
    ("lint it", "lint", {"skill": None}),
    ("check misc-helper", "lint", {"skill": "misc-helper"}),
    ("show me the history of pdf-tools", "versions", {"skill": "pdf-tools"}),
    ("list everything", "list", {}),
    ("tell me about csv-analyzer", "show", {"skill": "csv-analyzer"}),
    ("pdf-tools", "show", {"skill": "pdf-tools"}),
    ("which formats do you support?", "formats", {}),
    ("bump it to minor", "bump", {"skill": None, "part": "minor"}),
    ("2", "pick", {"index": 2}),
    ("quit", "quit", {}),
    ("help", "help", {}),
    ("", "help", {}),
    ("purple elephants", "unknown", {"text": "purple elephants"}),
])
def test_parse_intent(text, action, args):
    intent = parse_intent(text, NAMES)
    assert intent.action == action
    for key, value in args.items():
        assert intent.args.get(key) == value


def test_install_intent():
    i = parse_intent("install pdf-tools 1.0.0 into vendor/skills as cursor", NAMES)
    assert i.action == "install"
    assert i.args == {"skill": "pdf-tools", "version": "1.0.0", "target": "vendor/skills", "to": "cursor"}


def test_find_helpers():
    assert find_format("make it a GEMINI.md section") == "gemini"
    assert find_format("for chatgpt") == "openai"
    assert find_format("nothing") is None
    assert find_skill("the commit message writer please", NAMES) == "commit-message-writer"
    assert find_skill("pdf-tools@1.0.0", NAMES) == "pdf-tools"


def test_session_flow(loaded):
    chat = ChatSession(loaded, llm=False)
    r = chat.ask("find me a skill for PDFs")
    assert "pdf-tools" in r["reply"] and r["suggestions"]
    r = chat.ask("convert this to cursor rules")
    assert r["intent"]["action"] == "convert"
    assert ".cursor/rules/pdf-tools.mdc" in r["reply"]
    r = chat.ask("what changed in 1.1?")
    assert "pdf-tools@1.0.0 -> pdf-tools@1.1.0" in r["reply"]
    r = chat.ask("lint it")
    assert "clean" in r["reply"] or "issue" in r["reply"]
    r = chat.ask("versions")
    assert "1.1.0" in r["reply"]


def test_pick_suggestion(loaded):
    chat = ChatSession(loaded, llm=False)
    chat.ask("search csv")
    r = chat.ask("1")
    assert r["intent"]["source"] == "suggestion"
    assert r["intent"]["action"] == "show"
    assert "csv-analyzer" in r["reply"]
    assert "no option 9" in chat.ask("9")["reply"].lower()


def test_pick_shell_only_suggestion(loaded):
    chat = ChatSession(loaded, llm=False)
    chat.last_suggestions = [{"text": "do it", "command": "skillab-hub x", "intent": None}]
    assert "shell step" in chat.ask("1")["reply"]


def test_needs_skill_and_errors(loaded):
    chat = ChatSession(loaded, llm=False)
    assert "which skill" in chat.ask("lint it")["reply"].lower()
    chat.current = "nope-skill"
    assert "unknown skill" in chat.ask("versions")["reply"]


def test_unknown_falls_back_to_search(loaded):
    chat = ChatSession(loaded, llm=False)
    r = chat.ask("spreadsheet summary")
    assert r["reply"].startswith("I wasn't sure")
    assert r["intent"]["action"] == "search"


def test_install_and_bump_in_chat(loaded, tmp_path):
    chat = ChatSession(loaded, llm=False)
    target = (tmp_path / "skills-dir").as_posix()
    r = chat.ask("install csv-analyzer into %s" % target)
    assert "Installed csv-analyzer@0.2.0" in r["reply"]
    assert (tmp_path / "skills-dir" / "csv-analyzer" / "SKILL.md").is_file()
    r = chat.ask("bump it minor")
    assert "0.3.0" in r["reply"]


def test_greeting_quit_help(loaded):
    chat = ChatSession(loaded, llm=False)
    assert "4 skills" in chat.greeting()["reply"]
    assert chat.ask("help")["suggestions"]
    assert chat.ask("bye")["reply"] == "Bye."
    assert "I can convert to" in chat.ask("what formats are there")["reply"]


def fake_transport(reply):
    calls = []

    def transport(url, headers, body):
        calls.append((url, headers, body))
        if "anthropic" in url:
            return {"content": [{"type": "text", "text": reply}]}
        return {"choices": [{"message": {"content": reply}}]}
    return transport, calls


def test_llm_used_for_unknown(loaded):
    transport, calls = fake_transport('Sure: {"action": "show", "args": {"skill": "csv-analyzer"}}')
    llm = LLMClient("openai", "k", "m", "http://x/v1", transport)
    chat = ChatSession(loaded, llm=llm)
    r = chat.ask("gimme the tabular thingy")
    assert r["intent"]["source"] == "llm" and "csv-analyzer" in r["reply"]
    assert calls[0][0] == "http://x/v1/chat/completions"
    assert calls[0][1]["authorization"] == "Bearer k"
    chat.ask("find pdf")
    assert len(calls) == 1  # rules handled it, no LLM call


def test_llm_bad_output_falls_back(loaded):
    transport, _ = fake_transport("no json here")
    chat = ChatSession(loaded, llm=LLMClient("anthropic", "k", "m", "http://anthropic/v1", transport))
    assert chat.ask("gimme the tabular thingy")["intent"]["action"] == "search"
    transport, _ = fake_transport(json.dumps({"action": "rm -rf", "args": {}}))
    chat = ChatSession(loaded, llm=LLMClient("openai", "", "m", "http://x", transport))
    assert chat.ask("weird")["intent"]["source"] == "fallback"


def test_llm_errors_fall_back(loaded):
    def boom(url, headers, body):
        raise OSError("offline")
    chat = ChatSession(loaded, llm=LLMClient("openai", "k", "m", "http://x", boom))
    assert chat.ask("gimme the tabular thingy")["intent"]["source"] == "fallback"


def test_llm_from_env():
    assert llm_from_env({}) is None
    assert llm_from_env({"SKILLAB_HUB_LLM": "off", "OPENAI_API_KEY": "k"}) is None
    assert llm_from_env({"SKILLAB_HUB_LLM": "openai"}) is None
    c = llm_from_env({"SKILLAB_HUB_LLM": "openai", "OPENAI_API_KEY": "k"})
    assert c.provider == "openai" and c.base_url == "https://api.openai.com/v1"
    local = llm_from_env({"SKILLAB_HUB_LLM": "ollama", "OPENAI_BASE_URL": "http://localhost:11434/v1/",
                          "SKILLAB_HUB_MODEL": "llama3.2"})
    assert local.base_url == "http://localhost:11434/v1" and local.model == "llama3.2"
    a = llm_from_env({"SKILLAB_HUB_LLM": "anthropic", "ANTHROPIC_API_KEY": "k"})
    assert a.provider == "anthropic"
    assert llm_from_env({"SKILLAB_HUB_LLM": "anthropic"}) is None
    assert llm_from_env({"SKILLAB_HUB_LLM": "mystery"}) is None


def test_anthropic_request_shape():
    transport, calls = fake_transport('{"action": "list", "args": {}}')
    c = LLMClient("anthropic", "key", "claude-x", "https://api.anthropic.com/v1", transport)
    assert c.intent("show all", ["a"]) == {"action": "list", "args": {}}
    url, headers, body = calls[0]
    assert url.endswith("/messages") and headers["x-api-key"] == "key" and body["model"] == "claude-x"
