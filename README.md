# HonoCareer 面试与答辩后端

基于 FastAPI、SQLite 和 DeepSeek 的面试模拟后端。已实现求职、志愿者、社团三场景的完整文字面试：画像与已确认简历上下文、六阶段推进、动态追问、真实题库检索、持久化 SSE、四维评分及证据、历史、弱项与可控长期记忆。

本仓库提供面试与答辩共用的 SQLite 后端服务。master 的答辩材料、课题陈述、评委提问、总结和四维评分已迁入根目录 `app/`，统一使用 main 的账号、持久化任务、SSE、鉴权和报告接口。修改密码后撤销所有设备会话的功能保留。

答辩支持论文（thesis）、科研（research）、课程（course）场景，材料支持 PDF、DOCX、PPTX。合并后的唯一启动入口是根目录 `app.main:app`；不再保留第二套 MySQL 的 `backend/app` 启动入口。master 的原始实现仍可从 Git 历史查阅。

## 快速启动

使用 Python 3.12：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
Copy-Item .env.example .env
```

编辑 `.env`，配置 `DEEPSEEK_API_KEY` 和至少32字符的 `JWT_SECRET`，然后：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

没有模型Key时，可以明确使用本地演示模式验证流程：

```powershell
.\start.ps1 -Demo
```

本地演示的报告会标注“规则演示”，不会声称生成了真实云端AI评价。默认配置始终是 DeepSeek；缺少Key时返回明确错误。模型Key只存在服务端。

| 地址 | 内容 |
| --- | --- |
| http://127.0.0.1:8000/docs | 可直接调试的 Swagger 接口文档 |
| http://127.0.0.1:8000/redoc | ReDoc 阅读版 |
| http://127.0.0.1:8000/openapi.json | 完整类型定义 |
| http://127.0.0.1:8000/health | 数据库和模型配置状态 |

通过注册接口创建账号即可开始；可通过 `REGISTRATION_ENABLED=false` 关闭自注册。未接入验证码渠道，因此不要求不存在的验证码。

## 接入约定

基础路径 `/api/v1`，除注册、登录、刷新令牌外使用 `Authorization: Bearer <accessToken>`。所有JSON成功响应为 `{code,message,data,requestId}`，列表为 `data:{items,nextCursor,hasMore}`。SSE为 `text/event-stream`，支持 `Last-Event-ID` 续传，重新订阅不会重复请求模型。

会话流程：开场 → 自我介绍 → 经历追问 → 情景提问 → 反问 → 复盘。服务端决定推进，经历与情景阶段可对证据不足追加一次追问。会话创建以 Idempotency-Key / clientSessionId 幂等；消息以 clientMessageId 幂等。后台任务独立于订阅运行，报告异步生成并校验评分证据。

语音按仓库原有分工由设备端完成 ASR/TTS。后端接收经用户确认的转写文本，并保留 inputMode=voice 与 modality=voice。

## 简历解析

按 requirements.lock.txt 安装依赖后，JPG、JPEG、PNG 和疑似扫描的 PDF 页面自动在本地运行 RapidOCR。DOCX 读取正文和表格。每份文件最多识别 5 个疑似扫描页，单张图片最多 1600 万像素，OCR 子进程超时 45 秒。请展示解析结果中的 warnings 并允许用户修改。

默认通过本地规则提取字段。若需云端结构化，在服务端 .env 中设置 `RESUME_AI_ENABLED=true`、`LLM_PROVIDER=deepseek` 和有效的 `DEEPSEEK_API_KEY` 后重启。开启后，后台在用户确认前向 DeepSeek 发送最多 2 万字符的简历文本，过滤常见大陆手机号和邮箱，仍可能含姓名等个人信息。此开关只控制简历解析。模型失败时回退到本地规则，确认后才能用于面试。现有用户可直接使用原数据库。

## 目录与职责

```text
app/
  api/          HTTP、鉴权入口、DTO/VO与统一响应
  services/     账号、画像、简历、会话、消息、报告、弱项、记忆
  db/           SQLite模型、短事务、外键和唯一索引
  agent/        阶段状态机、上下文编排、真实工具、评分校验
  llm/          DeepSeek流适配与显式演示provider
  parsers/      PDF、Word 文本提取与本地图片 OCR
tests/          面试端到端、鉴权隔离、幂等、续传和恢复测试
docs/           中文约定、开发说明与生成的OpenAPI
scripts/        Schema导出工具
```

## 测试与文档

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\export_openapi.py
```

- [接口文档](docs/接口文档.md)：路径、参数、类型、错误码、SSE与飞书草案修正。
- [后端开发文档](docs/后端开发文档.md)：分层、队列、模型、存储与客户端接入。
- [OpenAPI](docs/openapi.json)：由实际路由和Pydantic生成，无悬空引用。

## 当前运行边界

采用单实例SQLite和单个uvicorn worker，最多4个并行后台任务。多进程部署前需要任务租约/共享队列与共享限流器。数据库、原文件及本地随机JWT密钥保存在忽略的 `data/`；`.env` 与密钥不提交。生产环境需配置TLS、独立JWT密钥、备份和服务端数据保留策略。

真实云端端到端验收需要项目方DeepSeek Key；测试使用可注入provider及HTTP协议模拟。鸿蒙真机语音以及ArkUI-X三端安装编译尚未在本次实现中验收。答辩流程使用本地演示 provider 做集成测试，云端材料结构化与问答仍需有效 Key 验证。

## 答辩接入

1. 注册并登录，创建 `type=defense` 的画像，`detail.topic` 填写课题。
2. `POST /api/v1/defense-materials` 上传材料（multipart，携带 Idempotency-Key）。
3. 调用 `/{materialId}/parse`（POST 开始解析，GET 查询），校对 `parsedContent`，可通过 `/{materialId}/parsed-content` PATCH 修改，再 POST `/{materialId}/confirm`。
4. `POST /api/v1/sessions`：`mode=defense`，`scene=thesis|research|course`，`sceneConfig.topic`、`profileId`、`materialIds`、`clientSessionId`。材料必须已确认且属于当前账号。
5. 消息、SSE 续传、结束、报告和弱项复用现有接口。会话列表和弱项列表使用 `?mode=defense` 查询；默认仍为面试。

答辩会话保存已确认材料快照，后续修改或删除原材料不会更改历史上下文。评分维度为 `topic_value`、`research_depth`、`expression`、`adaptability`。语音继续按 main 的约定由客户端负责 ASR/TTS，master 中未提交完整的云端语音模块未接入主服务。

## 角色编排与领域本体

更新后请在虚拟环境中安装 requirements.txt。服务启动时 RDFLib 加载本地 app/agent/domain.ttl，无需图数据库。状态机确定阶段，route_subagent 根据场景、阶段和轮次选择一个角色。主面官、专业面官、综合素质面官覆盖面试，主席和方法、数据、价值三位评委覆盖答辩。

app/agent/ontology.py 在经历追问、情景提问及评委提问时使用 RDFS 子类传递关系。系统先查本轮回答，再查确认材料和历史回答。它把概念需要的证据与当前角色负责的证据取交集，排除已提及的证据标记和已问过的原题。比如 Redis 属于缓存，技术面官可以追问一致性。若回答已提到删除缓存，可以转向性能验证。未匹配时沿用题库和材料问题。缺少关键词不等于能力不足，不参与扣分。

SSE thinking 携带 agentId、agentName 和可空的 focus。消息历史保存角色。Demo 使用匹配的候选题，云端模型接收同一建议并结合上下文生成问题。识别基于词表和规则，暂不支持任意同义改写的去重。运行 python -m pytest tests/test_ontology.py 可验证推理、角色分工和完整事件流。

默认关闭 LangSmith。开启追踪可能发送完整对话和材料到外部服务，测试请使用脱敏数据。
