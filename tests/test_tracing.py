import asyncio
import json
import httpx
from fastapi.testclient import TestClient
from langsmith import tracing_context

from app.agent import tracing
from app.agent.tracing import _normalize_usage, flush_traces, tracing_enabled
from app.llm.deepseek import DeepSeekProvider
from app.main import create_app
from tests.conftest import account, events, send, session, wait_for
from tests.test_defense_flow import create_defense, material


class RecordingClient:
    """In-memory LangSmith client double so tracing tests never hit the network."""

    otel_exporter = None

    def __init__(self):
        self.created = []
        self.updated = []
        self.flushed = 0

    def create_run(self, **kwargs):
        self.created.append(kwargs)

    def update_run(self, run_id, **kwargs):
        self.updated.append((run_id, kwargs))

    def flush(self):
        self.flushed += 1


def test_normalize_usage_env_flag_and_cached_flush(monkeypatch):
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    assert tracing_enabled() is False

    recorder = RecordingClient()
    monkeypatch.setattr(tracing, "_get_cached_client", lambda: recorder)
    flush_traces()
    assert recorder.flushed == 0

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    assert tracing_enabled() is True
    flush_traces()
    assert recorder.flushed == 1

    assert _normalize_usage({"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}) == {
        "input_tokens": 12,
        "output_tokens": 8,
        "total_tokens": 20,
    }
    assert _normalize_usage(None) is None


def test_deepseek_provider_tracing_captures_inputs_outputs_and_usage(settings, monkeypatch):
    settings.deepseek_api_key = "synthetic-test-key"
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    captured_bodies = []

    async def transport(request):
        body = json.loads(request.content)
        captured_bodies.append(body)
        if body.get("stream"):
            sse = (
                "data: " + json.dumps({"choices": [{"delta": {"content": "你好"}}]}, ensure_ascii=False) + "\n\n"
                "data: " + json.dumps({"choices": [{"delta": {"content": "，请举例说明"}}]}, ensure_ascii=False) + "\n\n"
                "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 25, "total_tokens": 125}}) + "\n\n"
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        if body.get("temperature") == 0:
            content = json.dumps(
                {
                    "topic": "测试课题",
                    "outline": ["背景"],
                    "keyPoints": ["核心点"],
                    "methods": ["实验"],
                    "results": ["提升10%"],
                    "possibleQuestions": ["为什么选该方法？"],
                    "warnings": [],
                },
                ensure_ascii=False,
            )
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120}},
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"dimensions": []}'}}],
                "usage": {"prompt_tokens": 60, "completion_tokens": 15, "total_tokens": 75},
            },
        )

    recorder = RecordingClient()

    async def run():
        provider = DeepSeekProvider(settings, httpx.MockTransport(transport))
        with tracing_context(enabled=True, client=recorder, project_name="honocareer-test"):
            chunks = [c async for c in provider.stream([{"role": "user", "content": "hi"}], {})]
            assert "".join(chunks) == "你好，请举例说明"
            scored = await provider.score({"scene": "employment", "sceneConfig": {}, "messages": []})
            assert scored == {"dimensions": []}
            mat = await provider.structure_material("一段论文文本")
            assert mat["topic"] == "测试课题"
        await provider.close()

    asyncio.run(run())

    assert captured_bodies[0].get("stream_options") == {"include_usage": True}

    names = [r["name"] for r in recorder.created]
    assert names == ["deepseek.stream", "deepseek.score", "deepseek.structure_material"]

    updates_by_id = {run_id: data for run_id, data in recorder.updated}
    stream_update = updates_by_id[recorder.created[0]["id"]]
    assert stream_update["outputs"] == {"content": "你好，请举例说明"}
    stream_meta = stream_update["extra"]["metadata"]
    assert stream_meta["model"] == settings.deepseek_model
    assert "ttft_ms" in stream_meta
    assert stream_meta["usage_metadata"] == {"input_tokens": 100, "output_tokens": 25, "total_tokens": 125}

    score_update = updates_by_id[recorder.created[1]["id"]]
    assert score_update["inputs"] and "messages" in score_update["inputs"]
    assert score_update["extra"]["metadata"]["usage_metadata"] == {"input_tokens": 60, "output_tokens": 15, "total_tokens": 75}

    material_update = updates_by_id[recorder.created[2]["id"]]
    assert material_update["inputs"] and material_update["inputs"]["messages"][1]["content"] == "一段论文文本"
    assert material_update["extra"]["metadata"]["usage_metadata"] == {"input_tokens": 80, "output_tokens": 40, "total_tokens": 120}


def test_stream_omits_stream_options_when_disabled_and_ignores_bad_usage(settings, monkeypatch):
    settings.deepseek_api_key = "synthetic-test-key"
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    captured_bodies = []

    async def transport(request):
        body = json.loads(request.content)
        captured_bodies.append(body)
        if body.get("stream"):
            sse = (
                "data: " + json.dumps({"choices": [{"delta": {"content": "ok"}}]}) + "\n\n"
                "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": "bad-int"}}) + "\n\n"
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"dimensions": []}'}}], "usage": {"prompt_tokens": "bad-int"}},
        )

    recorder = RecordingClient()

    async def run():
        provider = DeepSeekProvider(settings, httpx.MockTransport(transport))
        with tracing_context(enabled=True, client=recorder, project_name="honocareer-test"):
            chunks = [c async for c in provider.stream([{"role": "user", "content": "hi"}], {})]
            assert "".join(chunks) == "ok"
            scored = await provider.score({"scene": "employment", "sceneConfig": {}, "messages": []})
            assert scored == {"dimensions": []}
        await provider.close()

    asyncio.run(run())
    assert "stream_options" not in captured_bodies[0]


def test_orchestrator_emits_nested_trace_tree_with_inputs_and_outputs(settings):
    recorder = RecordingClient()
    with tracing_context(enabled=True, client=recorder, project_name="honocareer-test"):
        with TestClient(create_app(settings)) as client:
            auth, _ = account(client)
            s = session(client, auth)["sessionId"]
            accepted = send(client, auth, s, content="我主导了后端查询优化，将延迟从800毫秒降到120毫秒。")
            journal = events(client, auth, s, accepted["responseId"])
            assert journal[-1]["event"] == "done"
            client.post(f"/api/v1/sessions/{s}/finish", headers=auth, json={"reason": "user_end"})
            assert wait_for(client, auth, s)["status"] == "completed"

    by_name = {r["name"]: r for r in recorder.created}
    updates_by_id = {run_id: data for run_id, data in recorder.updated}
    assert "agent.process_response" in by_name
    assert "agent.route_subagent" in by_name
    assert "tool.question_bank.search" in by_name
    assert "tool.job_description.retrieve" in by_name
    assert "agent.process_report" in by_name
    assert "tool.scorecard.generate" in by_name

    resp_id = by_name["agent.process_response"]["id"]
    assert by_name["agent.route_subagent"]["parent_run_id"] == resp_id
    assert by_name["tool.question_bank.search"]["parent_run_id"] == resp_id
    assert by_name["tool.job_description.retrieve"]["parent_run_id"] == resp_id
    resp_update = updates_by_id[resp_id]
    assert list(resp_update["inputs"].keys())[0] == "user_answer"
    assert list(resp_update["outputs"].keys())[0] == "content"
    assert resp_update["inputs"]["user_answer"] == "我主导了后端查询优化，将延迟从800毫秒降到120毫秒。"
    assert resp_update["outputs"]["content"]
    assert resp_update["outputs"]["agent_id"] == "interview_host"
    assert resp_update["extra"]["metadata"]["subagent_id"] == "interview_host"

    rep_id = by_name["agent.process_report"]["id"]
    assert by_name["tool.scorecard.generate"]["parent_run_id"] == rep_id
    rep_update = updates_by_id[rep_id]
    assert list(rep_update["outputs"].keys())[0] == "summary"
    assert rep_update["inputs"]["session_id"] == s
    assert isinstance(rep_update["outputs"]["overallScore"], int)


def test_defense_mode_traces_defense_tool_without_question_bank(settings):
    recorder = RecordingClient()
    with tracing_context(enabled=True, client=recorder, project_name="honocareer-test"):
        with TestClient(create_app(settings)) as client:
            auth, _ = account(client)
            mat_id = material(client, auth)
            resp = create_defense(client, auth, mat_id)
            assert resp.status_code == 200, resp.text
            s = resp.json()["data"]["sessionId"]
            accepted = send(client, auth, s, content="本课题针对校园能耗预测问题建立了对比实验模型。")
            journal = events(client, auth, s, accepted["responseId"])
            assert journal[-1]["event"] == "done"

    by_name = {r["name"]: r for r in recorder.created}
    updates_by_id = {run_id: data for run_id, data in recorder.updated}
    assert "agent.process_material" in by_name
    mat_update = updates_by_id[by_name["agent.process_material"]["id"]]
    assert mat_update["inputs"]["file_name"] == "论文.docx"
    assert mat_update["outputs"]["topic"] == "校园能耗预测研究"

    assert "tool.defense_material.questions" in by_name
    assert "tool.question_bank.search" not in by_name


def test_deepseek_json_fence_tolerance_and_scorecard_auto_retry(settings):
    from app.agent.tools import scorecard
    from app.llm.demo import DemoProvider

    settings.deepseek_api_key = "synthetic-test-key"
    calls = {"count": 0}

    async def transport(request):
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n{\"dimensions\": []}\n```"}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "以下为抽取结果：{\"topic\": \"缓存优化\"} 完毕"}}]})

    async def run_parse():
        provider = DeepSeekProvider(settings, httpx.MockTransport(transport))
        assert await provider.score({"scene": "employment", "sceneConfig": {}, "messages": []}) == {"dimensions": []}
        assert await provider.structure_material("原文") == {"topic": "缓存优化"}
        await provider.close()

    asyncio.run(run_parse())

    class FlakyScoreProvider(DemoProvider):
        def __init__(self):
            self.attempts = 0

        async def score(self, context):
            self.attempts += 1
            if self.attempts == 1:
                from app.services.common import ServiceError
                raise ServiceError(503, "AGENT_UNAVAILABLE", "评分响应无效，请重新生成报告")
            return await super().score(context)

    flaky = FlakyScoreProvider()
    ctx = {
        "session": {"mode": "interview"},
        "scene": "employment",
        "sceneConfig": {},
        "messages": [{"id": "msg_1", "role": "user", "stage": "self_introduction", "content": "我主导了查询优化，延迟从800ms降到120ms。"}],
    }
    report = asyncio.run(scorecard.generate(flaky, ctx))
    assert flaky.attempts == 2
    assert report["overallScore"] > 0
