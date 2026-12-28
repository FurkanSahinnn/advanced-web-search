"""Stands in for `claude`, `codex` and `opencode` in the tests.

    python agent_cli.py <cli> <scenario> <log folder> [the arguments the app passes]

It speaks just enough of each protocol to replay a scenario, and writes down what it was
given (arguments, environment, messages, pid). The texts are made up; only the message
shapes come from the real programs.
"""

import json
import os
import signal
import subprocess
import sys
import time

CLI, SCENARIO, LOG = sys.argv[1:4]
ARGS = sys.argv[4:]
VERSIONS = {
    "claude": "2.1.358 (Claude Code)",
    "codex": "codex-cli 0.180.0",
    "opencode1": "1.19.6",
    "opencode2": "opencode v2.6.7",
}
RESET = 4102444800  # 2100-01-01


def record(name, value):
    with open(os.path.join(LOG, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(value) + "\n")


def raw(data):
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def send(message, ascii_only=False):
    raw(json.dumps(message, ensure_ascii=ascii_only).encode("utf-8") + b"\n")


def receive():
    line = sys.stdin.buffer.readline()
    if not line:
        sys.exit(0)
    message = json.loads(line)
    record("stdin", message)
    return message


def misbehave():
    """What any program may do instead of answering. Returns when it did nothing."""
    if SCENARIO == "hang":
        time.sleep(600)
    elif SCENARIO == "exit":
        print("fatal: something broke", file=sys.stderr)
        sys.exit(3)
    elif SCENARIO == "killed":
        os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))
    elif SCENARIO == "old_option":
        print("error: unknown option '--safe-mode'", file=sys.stderr)
        sys.exit(1)
    elif SCENARIO == "stderr_flood":
        for _ in range(2000):
            sys.stderr.write("noise " * 100 + "\n")
    elif SCENARIO == "malformed":
        raw(b"Update available!\n\n{\"type\": \n[1, 2]\n\"text\"\n\xff\xfe\n" + b"[" * 100_000 + b"\n")
    elif SCENARIO == "children":
        # One in our process group and one that left it, like OpenCode 2's server.
        for new_session in (False, True):
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(600)"],
                start_new_session=new_session, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            )
            record("pids", child.pid)


def pieces():
    """The answer as the CLI would stream it."""
    if SCENARIO == "big":
        return ["x" * 300_000, "y" * 300_000]
    if SCENARIO == "json":
        return ['{"queries": [', '"a", "b"]}']
    return ["Hel", "lo ", "dünya 🌍"]


def after_first_piece():
    if SCENARIO in ("hang_midway", "children"):
        time.sleep(600)
    if SCENARIO == "slow":
        time.sleep(0.3)


# --------------------------------------------------------------------------- #
# claude
# --------------------------------------------------------------------------- #

def claude():
    if ARGS[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": SCENARIO == "token_login"}))
        return
    message = receive()
    while message["type"] == "control_request":
        misbehave()
        claude_control(message)
        message = receive()

    record("system", open(ARGS[ARGS.index("--system-prompt-file") + 1], encoding="utf-8").read())
    misbehave()
    send({"type": "system", "subtype": "init", "tools": []})
    if SCENARIO == "retries":
        while True:
            send({"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": 529,
                  "error": "overloaded"})
            time.sleep(0.05)
    windows = {"five_hour": {"utilization": 0.25, "resetsAt": RESET},
               "seven_day": {"utilization": 0.5, "resetsAt": RESET}}
    if SCENARIO == "rate_limit":
        windows["five_hour"]["utilization"] = 1
        send({"type": "rate_limit_event", "rate_limit_info": {
            "status": "rejected", "resetsAt": RESET, "unifiedWindows": windows}})
        return claude_failure(429, "You've hit your limit")
    if SCENARIO == "signed_out":
        return claude_failure(None, "Not logged in · Please run /login")
    if SCENARIO == "bad_model":
        return claude_failure(404, "There's an issue with the selected model")
    send({"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed", "resetsAt": RESET, "unifiedWindows": windows}})
    parts = pieces()
    if SCENARIO == "split":
        # One line that arrives in pieces, cut inside a multi-byte character.
        line = json.dumps(claude_delta("text_delta", "text", "".join(parts)), ensure_ascii=False)
        data = line.encode("utf-8") + b"\n"
        for i in range(0, len(data), 7):
            raw(data[i:i + 7])
            time.sleep(0.001)
    elif SCENARIO != "not_streamed":
        send(claude_delta("thinking_delta", "thinking", "SECRET THOUGHTS"))
        for part in parts:
            send(claude_delta("text_delta", "text", part))
            after_first_piece()
    send({"type": "result", "subtype": "success", "is_error": False, "result": "".join(parts),
          "usage": {"input_tokens": 10, "cache_creation_input_tokens": 200,
                    "cache_read_input_tokens": 3000, "output_tokens": 40,
                    "output_tokens_details": {"thinking_tokens": 25}}})


def claude_delta(kind, field, text):
    return {"type": "stream_event", "event": {
        "type": "content_block_delta", "delta": {"type": kind, field: text}}}


def claude_failure(status, text):
    # The real one says subtype "success" here, too.
    send({"type": "result", "subtype": "success", "is_error": True, "api_error_status": status,
          "result": text, "usage": {"input_tokens": 0, "output_tokens": 0}})
    sys.exit(1)


def claude_control(message):
    kind = message["request"]["subtype"]
    if kind == "initialize":
        account = {} if SCENARIO in ("signed_out", "token_login") else {
            "email": "user@example.com", "subscriptionType": "Claude Max"}
        effort = {"supportsEffort": True, "supportedEffortLevels": ["low", "medium", "high"]}
        answer = {"account": account, "models": [
            {"value": "default", "resolvedModel": "claude-opus-5-6", "displayName": "Default"},
            {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus", **effort},
            {"value": "sonnet", "resolvedModel": "claude-sonnet-5-6", "displayName": "Sonnet",
             **effort},
            {"value": "haiku", "resolvedModel": "claude-haiku-5-5", "displayName": "Haiku"},
        ]}
    elif SCENARIO == "no_usage":
        return send({"type": "control_response", "response": {
            "subtype": "error", "request_id": message["request_id"], "error": "unknown request"}})
    else:
        answer = {"behavior": "PRIVATE", "rate_limits": {
            "five_hour": {"utilization": 12.5, "resets_at": "2100-01-01T00:00:00Z"},
            "seven_day": {"utilization": 100 if SCENARIO == "full" else 40,
                          "resets_at": "2100-01-02T00:00:00Z"}}}
    send({"type": "control_response", "response": {
        "subtype": "success", "request_id": message["request_id"], "response": answer}})


# --------------------------------------------------------------------------- #
# codex
# --------------------------------------------------------------------------- #

def codex():
    assert ARGS == ["app-server"]
    while True:
        message = receive()
        method, number = message.get("method"), message.get("id")
        if number is None or method is None:
            continue
        params = message["params"]
        if method == "initialize":
            misbehave()
            send({"id": number, "result": {"userAgent": "fake"}})
        elif method == "account/read":
            account = {"type": "chatgpt", "email": "user@example.com", "planType": "plus"}
            send({"id": number, "result": {
                "account": None if SCENARIO in ("signed_out", "own_provider") else account,
                "requiresOpenaiAuth": SCENARIO != "own_provider"}})
        elif method == "model/list":
            codex_models(number, params)
        elif method == "account/rateLimits/read":
            send({"id": number, "result": {"rateLimits": codex_limits()}})
        elif method == "thread/start":
            result = {"thread": {"id": "t1"}}
            if SCENARIO != "not_isolated":
                result["isolatedDynamicTools"] = params["isolatedDynamicTools"]
            send({"id": number, "result": result})
        elif method == "turn/start":
            send({"id": number, "result": {"turn": {"id": "u1", "status": "inProgress"}}})
            codex_turn()


def codex_limits():
    used = 100 if SCENARIO in ("rate_limit", "full") else 30
    return {"limitId": "codex", "planType": "plus",
            "primary": {"usedPercent": used, "resetsAt": RESET, "windowDurationMins": 300},
            "secondary": {"usedPercent": 60, "resetsAt": RESET + 60, "windowDurationMins": 10080}}


def codex_models(number, params):
    def model(name, description, efforts, **more):
        return {"id": name, "model": name, "displayName": name.upper(), "hidden": False,
                "isDefault": False, "defaultReasoningEffort": "medium", "description": description,
                "supportedReasoningEfforts": [{"reasoningEffort": e} for e in efforts], **more}

    if not params.get("cursor"):
        send({"id": number, "result": {"nextCursor": "2", "data": [
            model("big", "Our most capable model.", ["low", "medium", "high", "ultra"],
                  isDefault=True),
            model("old", "Previous generation model.", ["low"]),
            model("secret", "Internal.", ["low"], hidden=True)]}})
    else:
        send({"id": number, "result": {"nextCursor": None, "data": [
            model("daily", "Fast, go-to model for everyday work.", ["low", "medium"]),
            model("tiny", "Fast and affordable model for easier tasks.", ["low"])]}})


def codex_event(method, **params):
    send({"method": method, "params": {"threadId": "t1", "turnId": "u1", **params}})


def codex_turn():
    if SCENARIO == "asks":
        send({"id": 99, "method": "item/commandExecution/requestApproval", "params": {}})
        record("reply", receive())
    if SCENARIO == "retries":
        while True:
            codex_event("error", willRetry=True, error={
                "message": "Reconnecting... 1/5", "additionalDetails": "connection failed",
                "codexErrorInfo": {"responseStreamDisconnected": {"httpStatusCode": None}}})
            time.sleep(0.05)
    failures = {
        "rate_limit": "usageLimitExceeded", "expired": {"httpConnectionFailed": {
            "httpStatusCode": 401}}, "bad_model": "modelNotFound", "overloaded": "serverOverloaded",
    }
    if SCENARIO in failures:
        error = {"message": "It did not work", "codexErrorInfo": failures[SCENARIO]}
        codex_event("error", willRetry=False, error=error)
        return codex_event("turn/completed", turn={"id": "u1", "status": "failed", "error": error})
    send({"method": "account/rateLimits/updated", "params": {"rateLimits": codex_limits()}})
    # Another thread's text must not get into the answer.
    send({"method": "item/agentMessage/delta",
          "params": {"threadId": "other", "itemId": "m9", "delta": "WRONG"}})
    codex_event("item/started", item={"id": "m1", "type": "agentMessage", "phase": "commentary"})
    codex_event("item/agentMessage/delta", itemId="m1", delta="Let me think.")
    codex_event("item/completed", item={
        "id": "m1", "type": "agentMessage", "phase": "commentary", "text": "Let me think."})
    if SCENARIO != "commentary_only":
        codex_event("item/started", item={"id": "m2", "type": "agentMessage"})
        if SCENARIO != "not_streamed":
            for part in pieces():
                codex_event("item/agentMessage/delta", itemId="m2", delta=part)
                after_first_piece()
        codex_event("item/completed", item={
            "id": "m2", "type": "agentMessage", "text": "".join(pieces())})
    codex_event("thread/tokenUsage/updated", tokenUsage={"total": {
        "inputTokens": 3210, "cachedInputTokens": 3000, "outputTokens": 40,
        "reasoningOutputTokens": 25}})
    codex_event("turn/completed", turn={"id": "u1", "status": "completed", "error": None})


# --------------------------------------------------------------------------- #
# opencode 1.x and 2.x
# --------------------------------------------------------------------------- #

def opencode(major):
    config = json.loads(os.environ["OPENCODE_CONFIG_CONTENT"])
    record("config", config)
    agent = config["agent" if major < 2 else "agents"]["aws-text"]
    system = agent["prompt" if major < 2 else "system"]
    if system.startswith("{file:"):
        record("system", open(system[6:-1], encoding="utf-8").read())
    state = {"mode": "build", "model": "free/small", "effort": "default"}
    while True:
        message = receive()
        method, number = message.get("method"), message.get("id")
        if method is None:
            continue
        params = message["params"]
        if method == "initialize":
            misbehave()
            result = {"protocolVersion": 1, "agentInfo": {"name": "OpenCode", "version": "9.9.9"}}
        elif method == "session/new":
            result = {"sessionId": "s1", "configOptions": opencode_options(state)}
        elif method == "session/set_config_option":
            state[params["configId"]] = params["value"]
            result = {"configOptions": opencode_options(state)}
        elif method == "session/prompt":
            result = opencode_turn(major, number)
            if result is None:
                continue
        elif method == "session/delete":
            result = {}
        send({"jsonrpc": "2.0", "id": number, "result": result})


def opencode_options(state):
    def select(name, values):
        return {"id": name, "type": "select", "currentValue": state[name],
                "options": [{"value": v, "name": v.title()} for v in values]}

    modes = ["build", "plan"] + ([] if SCENARIO == "no_agent" else ["aws-text"])
    if SCENARIO == "no_models":
        return [select("mode", modes)]
    model = select("model", ["free/small", "acme/large"])
    # Values may come in groups.
    model["options"] = [{"name": "Group", "options": model["options"]}]
    return [select("mode", modes), model, select("effort", ["default", "low", "high"])]


def opencode_turn(major, number):
    def update(kind, **more):
        send({"jsonrpc": "2.0", "method": "session/update", "params": {
            "sessionId": "s1", "update": {"sessionUpdate": kind, **more}}})

    def fail(code, text, **data):
        send({"jsonrpc": "2.0", "id": number,
              "error": {"code": code, "message": text, "data": data}})

    if SCENARIO == "asks":
        send({"jsonrpc": "2.0", "id": 77, "method": "session/request_permission", "params": {}})
        record("reply", receive())
        send({"jsonrpc": "2.0", "id": 78, "method": "fs/read_text_file", "params": {}})
        record("reply", receive())
    if SCENARIO == "rate_limit":
        if major >= 2:
            return fail(-32603, "Internal error: Free usage limit reached.", status=429,
                        errorName="provider.free-limit", retryAfterMs=3_600_000)
        while True:  # 1.x never tells the client
            print('level=ERROR message="stream error" sessionID=s1 '
                  'error.error="AI_APICallError: Free usage limit reached"',
                  file=sys.stderr, flush=True)
            time.sleep(0.05)
    if SCENARIO == "retries" and major < 2:
        while True:
            print('message="stream error" error.error="AI_APICallError: Overloaded"',
                  file=sys.stderr, flush=True)
            time.sleep(0.05)
    if SCENARIO == "signed_out":
        return fail(-32000, "Authentication required: provider authentication required")
    update("agent_thought_chunk", content={"type": "text", "text": "SECRET THOUGHTS"})
    for part in pieces():
        update("agent_message_chunk", content={"type": "text", "text": part})
        after_first_piece()
    return {"stopReason": "end_turn", "usage": {
        "inputTokens": 210, "outputTokens": 15, "thoughtTokens": 25, "cachedReadTokens": 3000,
        "totalTokens": 3250}}


if ARGS == ["--version"]:
    print("some other program 1.2.3" if SCENARIO == "impostor" else VERSIONS[CLI])
    sys.exit()

record("args", ARGS)
record("env", dict(os.environ))
record("cwd", [os.getcwd(), os.listdir()])
record("pids", os.getpid())
if CLI == "claude":
    claude()
elif CLI == "codex":
    codex()
else:
    opencode(int(CLI[-1]))
