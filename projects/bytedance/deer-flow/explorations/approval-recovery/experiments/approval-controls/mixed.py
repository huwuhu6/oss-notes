"""Two local write calls, no network model. Run with backend interpreter."""

import concurrent.futures, os, sys, tempfile, subprocess, json
from pathlib import Path


def child(root, phase, selected):
    import pytest, asyncio
    from types import SimpleNamespace
    import test_hitl_approval_api as h
    from deerflow.approvals.runtime import ApprovalRuntime
    from deerflow.sandbox.tools import write_file_tool

    mp = pytest.MonkeyPatch()
    home = root / "deer-flow-home"
    initial = phase in ("normal", "crash", "settled", "both")
    if initial:
        h.isolated_deer_flow_home.__wrapped__(root, mp)
    else:
        for key, value in dict(
            DEER_FLOW_HOME=home,
            DEER_FLOW_CONFIG_PATH=root / "config.yaml",
            DEER_FLOW_EXTENSIONS_CONFIG_PATH=root / "extensions_config.json",
            OPENAI_API_KEY="offline",
            OPENAI_API_BASE="https://example.invalid",
        ).items():
            mp.setenv(key, str(value))
    app = h.isolated_app.__wrapped__(
        SimpleNamespace(param=root.name if initial else "full"), home, mp
    )
    h._enable_approval()

    def log(**data):
        with (root / "trace").open("a") as f:
            print(json.dumps(data), file=f, flush=True)
            os.fsync(f.fileno())

    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    saved = asyncio.Event()
    decided = False
    put = AsyncSqliteSaver.aput_writes

    async def observe_writes(self, config, items, *a, **kw):
        items = list(items)
        result = await put(self, config, items, *a, **kw)
        if decided and any(
            k == "messages"
            and f"call_hitl_{3 - selected}" in str(v)
            for k, v in items
        ):
            saved.set()
        return result

    if phase in ("settled", "both"):
        mp.setattr(AsyncSqliteSaver, "aput_writes", observe_writes)
    original = ApprovalRuntime.record_decision

    async def observe(self, plan, decision, **kwargs):
        nonlocal decided
        i = int(plan["tool_call_id"][-1])
        if phase == "crash" and i != selected:
            await asyncio.sleep(60)
        if phase in ("settled", "both") and i == selected:
            await asyncio.wait_for(saved.wait(), 20)
            log(sibling_saved=True)
        result = await original(self, plan, decision, **kwargs)
        if i != selected:
            decided = True
        log(phase=phase, i=i, decision=decision)
        if phase == "repeat" and i == selected:
            os._exit(73)
        return result

    mp.setattr(ApprovalRuntime, "record_decision", observe)
    write = write_file_tool.func

    def wrapped(*args, **kwargs):
        before = set(home.rglob("hitl-test-*.txt"))
        result = write(*args, **kwargs)
        (path,) = set(home.rglob("hitl-test-*.txt")) - before
        index = int(path.stem[-1])
        with path.open("rb") as f:
            os.fsync(f.fileno())
        log(write=index)
        if phase in ("crash", "settled", "both") and index == selected:
            os._exit(72)
        return result

    mp.setattr(write_file_tool, "func", wrapped)
    gen = h._StateAwareModel._generate

    def generate(self, messages, *a, **kw):
        results = []
        for m in messages:
            if isinstance(m, h.ToolMessage):
                content = m.content
                if isinstance(content, str) and content.startswith("{"):
                    payload = json.loads(content)
                    if payload.get("deerflow_tool_meta", {}).get("status") == "success":
                        content = payload["content"]
                category = (
                    "ok"
                    if content == "OK" and m.status == "success"
                    else "unknown"
                    if "execution is unknown" in m.content
                    else "denied"
                    if "was not executed" in m.content
                    else "other"
                )
                results.append([int(m.tool_call_id[-1]), category])
        if results:
            log(model=sorted(results))
        result = gen(self, messages, *a, **kw)
        for call in result.generations[0].message.tool_calls:
            call["args"]["append"] = True
        return result

    mp.setattr(h._StateAwareModel, "_generate", generate)
    with h.patch(h._MODEL_PATCH, new=h._fake_two_target_model), h.TestClient(app) as c:
        if initial:
            csrf = h._register_user(c)
            tid = h._create_thread(c, csrf)
            rid = h._run(
                c,
                csrf,
                tid,
                h._run_body(
                    input={"messages": [{"role": "user", "content": "write twice"}]}
                ),
            ).json()["run_id"]
            h._wait_run_status(c, tid, rid, "waiting_for_input")
            (root / "state").write_text(json.dumps([dict(c.cookies), csrf, tid]))
        else:
            cookies, csrf, tid = json.loads((root / "state").read_text())
            c.cookies.update(cookies)

        def runs():
            return {r["run_id"] for r in c.get(f"/api/threads/{tid}/runs").json()}

        def actions():
            s = c.get(f"/api/threads/{tid}").json()
            return {
                int(a["tool_call_id"][-1]): a["request_id"]
                for g in s["interrupts"].values()
                for item in g
                for a in item["value"]["actions"]
            }

        ids = actions()
        log(phase=phase, pending=sorted(ids))

        def submit(items):
            return h._run(c, csrf, tid, {"command": {"resume": {"responses": items}}})

        replies = [
            dict(
                option_id="approve"
                if initial and (i == selected or phase == "both")
                else "reject",
                tool_call_id=f"call_hitl_{i}",
                request_id=ids[i],
            )
            for i in sorted(ids, reverse=True)
        ]
        if initial:
            assert len(ids) == 2
            for item in replies:
                r = submit([item])
                log(single=item["option_id"], http=r.status_code)
                assert r.status_code == 422 and runs() == {rid} and actions() == ids
            bad = [
                dict(x, request_id=y["request_id"])
                for x, y in zip(replies, reversed(replies))
            ]
            assert submit(bad).status_code == 422 and runs() == {rid}
        out = submit(replies)
        assert out.status_code == 200, (out.status_code, out.json().get("detail"))
        status = h._wait_run_terminal(c, tid, out.json()["run_id"])["status"]
        assert status == "success", status


def probe(args):
    backend, storage, phase, i = args
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(
            str(backend / d)
            for d in ("packages/harness", "packages/extension-api", ".", "tests")
        ),
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / storage
        root.mkdir()

        def run(step, expected):
            proc = subprocess.run(
                [sys.executable, __file__, str(root), step, str(i)],
                env=env,
                capture_output=True,
                timeout=180,
            )
            if proc.returncode != expected:
                raise RuntimeError(
                    (storage, step, proc.returncode, proc.stderr.decode()[-450:])
                )

        run(phase, 0 if phase == "normal" else 72)
        if phase == "crash":
            run("repeat", 73)
        if phase != "normal":
            run("recover", 0)
        trace = [json.loads(s) for s in (root / "trace").read_text().splitlines()]
        files = list(root.rglob("hitl-test-*.txt"))
        indices = [1, 2] if phase == "both" else [i]
        assert sorted((f.name, f.read_bytes()) for f in files) == [
            (f"hitl-test-{k}.txt", b"ok") for k in indices
        ]
        assert sorted(x["write"] for x in trace if "write" in x) == indices,trace
        expected = [
            [
                j,
                ("ok" if phase == "normal" else "unknown")
                if i == j
                else ("ok" if phase == "both" else "denied"),
            ]
            for j in (1, 2)
        ]
        print(
            json.dumps(
                dict(
                    storage=storage,
                    phase=phase,
                    approved=i,
                    trace=trace,
                    passed=[x["model"] for x in trace if "model" in x] == [expected],
                )
            ),
            flush=True,
        )

        assert [x["model"] for x in trace if "model" in x] == [expected]


if __name__ == "__main__":
    if len(sys.argv) == 4:
        child(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    else:
        backend = Path(sys.argv[1]).resolve() / "backend"
        cases = [
            (backend, m, p, i)
            for m in ("full", "delta")
            for p, i in (("normal", 1), ("crash", 2), ("settled", 1), ("both", 2))
        ]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(probe, cases))
