#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件 _bridge_run_gen 队列/取消/工作流分派测试（AST 提取方法源码 + 桩替身，不依赖 AstrBot）。

覆盖：
  1. 带 workflow 的命令：直接分派给 _bridge_run_workflow，不走 _run_generate_image
  2. 队列排队：前面的任务未出队时等待；轮到自己后执行
  3. 等待期间被停止：从队列移除、回执 gen_error「已取消」
  4. 已排到队首但被停止：同样取消，不执行
  5. 普通文本生成路径：完成后回执 gen_done 并清空 _running_cmd
  6. 生成异常：回执 gen_error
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
m = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_bridge_run_gen")
method_src = ast.get_source_segment(src, m)

tmp = tempfile.mkdtemp(prefix="cqplugq_")
emitted = []


class _Ev:
    def __init__(self, text, on_text=None):
        self.text = text
        self.texts = []
        self.images = []
        self.on_text = on_text


ns = {"asyncio": asyncio, "logger": types.SimpleNamespace(info=lambda *a: None, error=lambda *a: None), "_BridgeGenEvent": _Ev}
exec(method_src, ns)


class Fake:
    BRIDGE_DIR = tmp

    def __init__(self, queue=None):
        self.config = {}
        self._stop_ids = set()
        self._running_cmd = ""
        self._client_queue = list(queue or [])
        self.queue_emits = 0
        self.wf_calls = []
        self.gen_calls = []
        self.fail = False

    def _bridge_emit(self, payload):
        emitted.append(payload)

    def _emit_client_queue(self):
        self.queue_emits += 1

    async def _bridge_run_workflow(self, wf, cid, emit_progress):
        self.wf_calls.append((cid, wf))
        await asyncio.sleep(0)
        self._running_cmd = ""

    async def _run_generate_image(self, ev, text, *a):
        self.gen_calls.append(text)
        if self.fail:
            raise RuntimeError("boom")
        ev.texts.append("done " + text)
        ev.images = []
        yield None


Fake._bridge_run_gen = ns["_bridge_run_gen"]
ok = True


def check(name, cond, extra=""):
    global ok
    ok = ok and bool(cond)
    print(("PASS " if cond else "FAIL ") + name, str(extra)[:170])


def entry(cid, seq=1):
    return {"seq": seq, "cmd_id": cid, "text": cid, "ts": 0.0}


WF = {"3": {"class_type": "KSampler", "inputs": {"seed": 1}}}


async def scenario():
    # 1. workflow command dispatched directly
    emitted.clear()
    f = Fake()
    await f._bridge_run_gen("", "cid-wf", wf=WF)
    check("workflow command dispatched to _bridge_run_workflow", len(f.wf_calls) == 1 and f.wf_calls[0][0] == "cid-wf" and f.wf_calls[0][1] == WF, f.wf_calls)
    check("workflow command never calls _run_generate_image", f.gen_calls == [], f.gen_calls)

    # 2. queue ordering: q2 waits until q1 leaves the front
    emitted.clear()
    q1, q2 = entry("cid-q1", 1), entry("cid-q2", 2)
    f = Fake([q1, q2])
    t2 = asyncio.create_task(f._bridge_run_gen("", "cid-q2", wf=WF))
    await asyncio.sleep(0.5)
    check("second entry waits while first is still at queue front", not t2.done() and f.wf_calls == [], {"done": t2.done(), "calls": f.wf_calls})
    f._client_queue.remove(q1)
    await asyncio.wait_for(t2, 5)
    check("second entry runs after it reaches the front", len(f.wf_calls) == 1 and f.wf_calls[0][0] == "cid-q2", f.wf_calls)
    check("queue change emitted when entry taken", f.queue_emits >= 1, f.queue_emits)

    # 3. stop while waiting -> removed + cancelled
    emitted.clear()
    q1, q2 = entry("cid-w1", 1), entry("cid-w2", 2)
    f = Fake([q1, q2])
    t = asyncio.create_task(f._bridge_run_gen("", "cid-w2", wf=WF))
    await asyncio.sleep(0.45)
    f._stop_ids.add("cid-w2")
    await asyncio.wait_for(t, 5)
    errs = [e for e in emitted if e.get("kind") == "gen_error"]
    check("stop while waiting -> cancelled, entry removed", len(errs) == 1 and "取消" in errs[0].get("text", "") and all(e["cmd_id"] != "cid-w2" for e in f._client_queue) and f.wf_calls == [], {"emitted": emitted, "queue": f._client_queue})

    # 4. stop when already at front -> cancelled, no execution
    emitted.clear()
    q1 = entry("cid-f1", 1)
    f = Fake([q1])
    f._stop_ids.add("cid-f1")
    await asyncio.wait_for(f._bridge_run_gen("", "cid-f1", wf=WF), 5)
    errs = [e for e in emitted if e.get("kind") == "gen_error"]
    check("stop at front -> cancelled without running", len(errs) == 1 and "取消" in errs[0].get("text", "") and f.wf_calls == [] and f._client_queue == [], {"emitted": emitted, "calls": f.wf_calls})

    # 5. plain text generation path -> gen_done, running cleared
    emitted.clear()
    f = Fake()
    await f._bridge_run_gen("a cat", "cid-plain")
    done = [e for e in emitted if e.get("kind") == "gen_done"]
    check("plain text generation emits gen_done and clears running", len(done) == 1 and done[0].get("cmd_id") == "cid-plain" and "done a cat" in done[0].get("text", "") and f._running_cmd == "", {"emitted": emitted, "running": f._running_cmd})

    # 6. generation error -> gen_error
    emitted.clear()
    f = Fake()
    f.fail = True
    await f._bridge_run_gen("bad", "cid-err")
    errs = [e for e in emitted if e.get("kind") == "gen_error"]
    check("generation exception -> gen_error", len(errs) == 1 and "boom" in errs[0].get("text", ""), emitted)


asyncio.run(scenario())
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
