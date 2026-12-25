"""可选的 LangSmith 链路追踪工具模块：未开启开关或未安装依赖时自动安全退化为空操作。"""
import logging
import os

logger = logging.getLogger(__name__)

try:
    from langsmith import traceable as _langsmith_traceable
    from langsmith.run_helpers import get_current_run_tree as _get_current_run_tree
    from langsmith.run_trees import get_cached_client as _get_cached_client
except ImportError:  # pragma: no cover - optional runtime dependency
    _langsmith_traceable = None
    _get_current_run_tree = None
    _get_cached_client = None


def tracing_enabled() -> bool:
    """判断是否通过环境变量显式开启了 LangSmith 追踪开关。"""
    return (
        os.getenv("LANGSMITH_TRACING", "").lower() == "true"
        or os.getenv("LANGCHAIN_TRACING_V2", "").lower() == "true"
    )


def warn_if_unavailable() -> None:
    """若已开启追踪开关但当前环境未安装 langsmith，则在启动时输出一次告警日志。"""
    if tracing_enabled() and _langsmith_traceable is None:
        logger.warning("LANGSMITH_TRACING is enabled but langsmith is not installed; tracing is inactive")


def traceable(*args, **kwargs):
    """对 langsmith.traceable 的安全包装，未安装依赖时返回透传空装饰器。"""
    if _langsmith_traceable is None:
        return lambda fn: fn
    return _langsmith_traceable(*args, **kwargs)


def _normalize_usage(usage):
    """将 OpenAI/DeepSeek 格式的 usage 字典标准化为 LangSmith 的 input/output/total_tokens 结构。"""
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion = usage.get("completion_tokens", usage.get("output_tokens"))
    total = usage.get("total_tokens")
    if prompt is None and completion is None and total is None:
        return None
    input_tokens = int(prompt or 0)
    output_tokens = int(completion or 0)
    total_tokens = int(total if total is not None else input_tokens + output_tokens)
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }


def set_run_context(*, inputs=None, outputs=None, metadata=None, tags=None, usage=None):
    """向当前活跃的 LangSmith RunTree 补充输入、输出、元数据、标签与 Token 用量，内部兜底异常避免影响业务。"""
    if _get_current_run_tree is None:
        return
    try:
        tree = _get_current_run_tree()
        if tree is None:
            return
        kwargs = {}
        if inputs is not None:
            # langsmith>=0.16 excludes inputs on patch unless _patch_inputs is explicitly enabled.
            if hasattr(tree, "_patch_inputs"):
                tree._patch_inputs = True
            kwargs["inputs"] = inputs
        if outputs is not None:
            kwargs["outputs"] = outputs
        if metadata:
            kwargs["metadata"] = metadata
        if tags:
            kwargs["tags"] = list(tags)
        usage_meta = _normalize_usage(usage)
        if usage_meta is not None:
            kwargs["usage_metadata"] = usage_meta
        if kwargs:
            tree.set(**kwargs)
    except Exception as error:
        logger.warning("LangSmith run context update skipped: %s", type(error).__name__)


def flush_traces():
    """停机时刷新全局缓存 LangSmith 客户端的待发送队列，异常时静默记录告警。"""
    if _get_cached_client is None or not tracing_enabled():
        return
    try:
        _get_cached_client().flush()
    except Exception as error:
        logger.warning("LangSmith flush skipped: %s", type(error).__name__)
