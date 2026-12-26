#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件 _bridge_handle 的 gen 命令入口测试（AST 提取方法源码 + 桩替身，不依赖 AstrBot）。

覆盖：
  1. 只带 workflow、没有 text 的 gen 命令：正常入队并创建执行任务（wf 透传），回执 gen_queued
  2. 既没有 text 也没有 workflow：拒绝并回执 empty_text，不入队
  3. 纯文本 gen 命令：入队，wf 为 None
  4. 同一 cmd_id 重复投递：第二次被 bridge_seen 去重忽略
  5. gen 命令入队前清空提示词缓存（_last_final/_last_gen 中的 bridge:tf）
"""
import ast
import asyncio
import io
import os
import sys
import tempfile
import types

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(REPO, "plugins", "astrbot_plugin_SDGen", "main.py")
src = io.open(SRC, encoding="utf-8").read()
tree = ast.parse(src)
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SDGenerator")
m = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_bridge_handle")
method_src = ast.get_source_segment(src, m)

tmp = tempfile.mkdtemp(prefix="cqhandle_")
emitted = []


def run_handle(cmd, fake=None):
    ns = {"asyncio": asyncio, "os": os, "logger": types.SimpleNamespace(info=lambda *a: None, error=lambda *a: None, warning=lambda *a: None)}
    exec(method_src, ns)
    Fake._bridge_handle = ns["_bridge_handle"]
    f = fake or Fake()
    asyncio.run(f._bridge_handle(cmd))
    return f


class Fake:
    BRIDGE_DIR = tmp

    def __init__(self):
        self._last_final = {"bridge:tf": "old final", "other": "keep"}
        self._last_gen = {"bridge:tf": "old gen"}
        self._client_seq = 0
        self._client_queue = []
        self.created = []
        self.queue_emits = 0
        self._stop_ids = set()
        self._running_cmd = ''
        self.config = {}

    def _bridge_emit(self, payload):
        emitted.append(payload)

    def _emit_client_queue(self):
        self.queue_emits += 1

    async def _bridge_run_gen(self, text, cid, wf=None):
        self.created.append((text, cid, wf))

ok = True


def check(name, cond, extra=""):
    global ok
    ok = ok and bool(cond)
    print(("PASS " if cond else "FAIL ") + name, str(extra)[:170])


WF = {"3": {"class_type": "KSampler", "inputs": {"seed": 1}}, "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}}}

# 1. workflow-only command is queued and dispatched
emitted.clear()
f = run_handle({"id": "h-wf-1", "kind": "gen", "text": "", "workflow": WF})
check("workflow-only gen command is queued (not rejected)", len(f._client_queue) == 1 and f._client_queue[0]["cmd_id"] == "h-wf-1" and f._client_queue[0]["text"] == "客户端工作流", f._client_queue)
check("workflow-only command creates run task with workflow forwarded", len(f.created) == 1 and f.created[0][0] == "" and f.created[0][1] == "h-wf-1" and f.created[0][2] == WF, f.created)
check("gen_queued acknowledgement emitted", any(e.get("kind") == "gen_queued" and e.get("cmd_id") == "h-wf-1" and e.get("ok") for e in emitted), emitted)

# 2. no text and no workflow -> rejected
emitted.clear()
f = run_handle({"id": "h-empty-1", "kind": "gen", "text": "   "})
check("empty gen command rejected with empty_text", f._client_queue == [] and f.created == [] and any(e.get("error") == "empty_text" for e in emitted), emitted)

# 2b. empty dict workflow also rejected
emitted.clear()
f = run_handle({"id": "h-empty-2", "kind": "gen", "text": "", "workflow": {}})
check("empty dict workflow rejected like missing", f._client_queue == [] and any(e.get("error") == "empty_text" for e in emitted), emitted)

# 3. plain text command -> wf None
emitted.clear()
f = run_handle({"id": "h-text-1", "kind": "gen", "text": "a cat"})
check("plain text command queued with wf=None", len(f.created) == 1 and f.created[0][0] == "a cat" and f.created[0][2] is None and f._client_queue[0]["text"] == "a cat", f.created)

# 4. duplicate cmd id ignored by bridge_seen
emitted.clear()
f1 = run_handle({"id": "h-dup-1", "kind": "gen", "text": "dup"})
f2 = run_handle({"id": "h-dup-1", "kind": "gen", "text": "dup"})
check("duplicate cmd_id processed only once", len(f1.created) == 1 and len(f2.created) == 0 and f2._client_queue == [], {"first": len(f1.created), "second": len(f2.created)})

# 5. prompt caches cleared for bridge:tf only
emitted.clear()
f = run_handle({"id": "h-cache-1", "kind": "gen", "text": "cache test"})
check("gen clears bridge:tf prompt caches, keeps others", "bridge:tf" not in f._last_final and "bridge:tf" not in f._last_gen and f._last_final.get("other") == "keep", {"final": f._last_final, "gen": f._last_gen})

# 6. stop command: clears queued entries (each gets gen_error 已取消) and marks running command in _stop_ids
emitted.clear()
f = Fake()
f._client_queue = [{"cmd_id": "q1", "seq": 1}, {"cmd_id": "q2", "seq": 2}]
f._running_cmd = "run-1"
f = run_handle({"id": "h-stop-1", "kind": "stop"}, fake=f)
cancelled = [e for e in emitted if e.get("kind") == "gen_error" and "已取消" in str(e.get("text", ""))]
check("stop command clears queue and cancels every queued entry", f._client_queue == [] and len(cancelled) == 2 and {e["cmd_id"] for e in cancelled} == {"q1", "q2"}, emitted)
check("stop command marks running command in _stop_ids", "run-1" in f._stop_ids and f.queue_emits >= 1, {"stop_ids": sorted(f._stop_ids), "queue_emits": f.queue_emits})
# 7. stop with nothing running: queue cleared, _stop_ids stays empty, no cancellation emitted
emitted.clear()
f = Fake()
f = run_handle({"id": "h-stop-2", "kind": "stop"}, fake=f)
check("stop when idle: no cancellation emitted, nothing added to _stop_ids", emitted == [] and f._stop_ids == set() and f._client_queue == [], emitted)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
