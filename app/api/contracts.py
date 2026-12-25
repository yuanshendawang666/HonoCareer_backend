"""接口契约与数据模型定义：供 FastAPI 自动生成 OpenAPI 文档，并在服务边界执行严格输入输出校验。"""
from typing import Annotated, Generic, Literal, TypeVar
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# 通用短字符串类型（1~120 字符）
Short = Annotated[str, Field(min_length=1, max_length=120)]
# 通用长文本类型（1~10,000 字符）
Text = Annotated[str, Field(min_length=1, max_length=10000)]
# 密码字段类型（保留首尾空格，长度 8~128 字符）
Password = Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=8,max_length=128)]
# 全部支持的训练场景枚举（面试 3 场景 + 答辩 3 场景）
Scene = Literal['employment','volunteer','club','thesis','research','course']
# 画像类型枚举
ProfileType = Literal['employment','volunteer','club','defense']
# 训练模式枚举（模拟面试 / 模拟答辩）
Mode = Literal['interview','defense']
# 面试与答辩全部合法阶段枚举
Stage = Literal['opening','self_introduction','experience_followup','situational_questions','candidate_questions','review','presentation','questioning','summary']
# 面试与答辩全部合法评分维度键枚举
DimensionKey = Literal['expression_clarity','logic','role_match','adaptability','topic_value','research_depth','expression']
# 泛型响应数据占位类型变量
T = TypeVar('T')

class Contract(BaseModel):
    """契约基类：禁止未声明的额外字段，并自动去除普通字符串首尾空白。"""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class R(BaseModel, Generic[T]):
    """统一成功响应信封模型。"""
    code: int | str = 0  # 业务状态码，0 表示成功
    message: str = 'ok'  # 人类可读提示文案
    data: T  # 业务负载数据
    requestId: str  # 服务端生成的请求追踪 ID

class Page(BaseModel, Generic[T]):
    """通用游标分页列表模型。"""
    items: list[T]  # 当前页数据条目列表
    nextCursor: str | None  # 下一页签名游标，无更多数据时为 None
    hasMore: bool  # 是否还有下一页数据

class RegisterDTO(Contract):
    """用户注册请求体。"""
    account: Annotated[str, Field(min_length=3, max_length=120)]  # 登录账号（用户名或邮箱）
    password: Password  # 登录密码（保留首尾空格）
    nickname: Annotated[str, Field(min_length=1, max_length=40)] = '新同学'  # 展示昵称

class LoginDTO(Contract):
    """用户登录请求体。"""
    account: Short  # 登录账号
    password: Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=1,max_length=128)]  # 登录密码
    clientType: Literal['harmonyos','android','ios','web'] = 'harmonyos'  # 客户端平台标识

class RefreshDTO(Contract):
    """刷新访问令牌请求体。"""
    refreshToken: Annotated[str, Field(min_length=20, max_length=256)]  # 刷新令牌原文

class ChangePasswordDTO(Contract):
    """修改密码请求体。"""
    oldPassword: Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=1, max_length=128)]  # 当前原密码
    newPassword: Password  # 新密码（至少 8 位）

class NonEmptyPatch(Contract):
    """增量更新请求基类：校验除 version 外至少提供一个非空的可修改字段。"""
    @model_validator(mode='after')
    def not_empty(self):
        """拒绝空 PATCH 或把可修改字段显式置空为 None 的请求。"""
        fields = self.model_fields_set - {'version'}
        if not fields or any(getattr(self, x) is None for x in fields):
            raise ValueError('至少提供一个非空的可修改字段')
        return self

class UserPatchDTO(NonEmptyPatch):
    """当前用户资料更新请求体。"""
    nickname: Annotated[str, Field(min_length=1, max_length=40)] | None = None  # 新昵称
    avatarUrl: Annotated[str, Field(max_length=2048, pattern=r'^https://')] | None = None  # HTTPS 头像地址

class BaseInfo(Contract):
    """用户画像通用教育背景与基础信息。"""
    name: Annotated[str, Field(max_length=60)] | None = None  # 姓名
    school: Annotated[str, Field(max_length=120)] | None = None  # 学校名称
    department: Annotated[str, Field(max_length=120)] | None = None  # 院系名称
    major: Annotated[str, Field(max_length=120)] | None = None  # 专业名称
    degree: Annotated[str, Field(max_length=40)] | None = None  # 学历/学位
    grade: Annotated[str, Field(max_length=40)] | None = None  # 年级
    enrollmentYear: Annotated[int, Field(ge=1950, le=2100)] | None = None  # 入学年份
    expectedGraduationYear: Annotated[int, Field(ge=1950, le=2100)] | None = None  # 预计毕业年份

class EmploymentDetail(Contract):
    """求职面试画像详情模型。"""
    targetRole: Annotated[str, Field(max_length=120)] = ''  # 目标岗位
    roleDirection: Annotated[str, Field(max_length=120)] = ''  # 岗位方向
    targetCompany: Annotated[str, Field(max_length=120)] = ''  # 目标公司
    targetIndustry: Annotated[str, Field(max_length=120)] = ''  # 目标行业
    expectedSalary: Annotated[str, Field(max_length=80)] = ''  # 期望薪资
    availableStartDate: Annotated[str, Field(max_length=30)] = ''  # 可到岗日期
    skills: list[Short] = Field(default_factory=list, max_length=50)  # 技能标签列表
    certificates: list[Short] = Field(default_factory=list, max_length=50)  # 证书列表
    projectExperience: list[Text] = Field(default_factory=list, max_length=20)  # 项目经历描述列表
    internshipExperience: list[Text] = Field(default_factory=list, max_length=20)  # 实习经历描述列表

class VolunteerDetail(Contract):
    """志愿者面试画像详情模型。"""
    activityType: Annotated[str, Field(max_length=120)] = ''  # 志愿活动类型
    availableTime: Annotated[str, Field(max_length=120)] = ''  # 可参与服务时间
    volunteerExperience: list[Text] = Field(default_factory=list, max_length=20)  # 过往志愿经历
    relevantSkills: list[Short] = Field(default_factory=list, max_length=50)  # 相关服务技能
    motivation: Annotated[str, Field(max_length=2000)] = ''  # 参与动机

class ClubDetail(Contract):
    """社团面试画像详情模型。"""
    targetClub: Annotated[str, Field(max_length=120)] = ''  # 目标社团名称
    clubDescription: Annotated[str, Field(max_length=2000)] = ''  # 社团简介
    requirements: Annotated[str, Field(max_length=2000)] = ''  # 招新要求
    interests: list[Short] = Field(default_factory=list, max_length=50)  # 兴趣方向列表
    relevantExperience: list[Text] = Field(default_factory=list, max_length=20)  # 相关实践经历
    motivation: Annotated[str, Field(max_length=2000)] = ''  # 加入动机

class DefenseDetail(Contract):
    """模拟答辩画像详情模型。"""
    topic: Annotated[str, Field(max_length=500)] = ''  # 答辩课题名称
    researchField: Annotated[str, Field(max_length=500)] = ''  # 研究领域
    methods: list[Short] = Field(default_factory=list, max_length=50)  # 核心研究方法列表
    results: list[Text] = Field(default_factory=list, max_length=30)  # 主要成果列表

# 画像类型到对应详情校验模型的映射表
DETAILS = {'employment':EmploymentDetail,'volunteer':VolunteerDetail,'club':ClubDetail,'defense':DefenseDetail}

class ProfileCreateDTO(Contract):
    """创建画像请求体，按 type 动态选择对应 detail 子模型执行校验。"""
    type: ProfileType  # 画像类型
    displayName: Short  # 画像展示名称
    baseInfo: BaseInfo = Field(default_factory=BaseInfo)  # 通用基础信息
    detail: EmploymentDetail | VolunteerDetail | ClubDetail | DefenseDetail  # 场景专属详情
    @model_validator(mode='before')
    @classmethod
    def select_detail(cls, values):
        """在字段校验前依据 type 将 detail 字典转换为对应的强类型子模型。"""
        if isinstance(values, dict) and values.get('type') in DETAILS:
            values = dict(values)
            values['detail'] = DETAILS[values['type']].model_validate(values.get('detail', {}))
        return values

class ProfilePatchDTO(NonEmptyPatch):
    """增量更新画像请求体（携带乐观锁版本号）。"""
    version: Annotated[int, Field(ge=1)]  # 乐观锁版本号
    displayName: Short | None = None  # 新展示名称
    baseInfo: BaseInfo | None = None  # 增量基础信息
    detail: dict | None = Field(default=None, description='按既有 type 校验并合并 detail')  # 增量详情字典

class Education(Contract):
    """简历解析出的单条教育经历模型。"""
    school: Short  # 学校名称
    major: Annotated[str, Field(max_length=120)] = ''  # 专业
    degree: Annotated[str, Field(max_length=60)] = ''  # 学位
    startDate: Annotated[str, Field(max_length=30)] = ''  # 开始时间
    endDate: Annotated[str, Field(max_length=30)] = ''  # 结束时间

class Project(Contract):
    """简历解析出的单条项目经历模型。"""
    name: Short  # 项目名称
    role: Annotated[str, Field(max_length=120)] = ''  # 担任角色
    description: Annotated[str, Field(max_length=5000)] = ''  # 项目描述

    startDate: Annotated[str, Field(max_length=30)] = ''
    endDate: Annotated[str, Field(max_length=30)] = ''
    techStack: list[Short] = Field(default_factory=list, max_length=20)
    responsibilities: list[Short] = Field(default_factory=list, max_length=20)
    achievements: list[Short] = Field(default_factory=list, max_length=20)

class ResumeEvidence(Contract):
    page: int = Field(ge=1, le=100)
    text: Annotated[str, Field(min_length=1,max_length=1500)]

class ParsedContent(Contract):
    evidence: dict[str, ResumeEvidence] = Field(default_factory=dict)
    internships: list[Short] = Field(default_factory=list, max_length=20)
    workExperience: list[Short] = Field(default_factory=list, max_length=20)
    campusExperience: list[Short] = Field(default_factory=list, max_length=20)
    volunteerExperience: list[Short] = Field(default_factory=list, max_length=20)
    awards: list[Short] = Field(default_factory=list, max_length=20)
    competitions: list[Short] = Field(default_factory=list, max_length=20)
    education: list[Education] = Field(default_factory=list, max_length=20)
    projects: list[Project] = Field(default_factory=list, max_length=30)
    skills: list[Short] = Field(default_factory=list, max_length=100)
    certificates: list[Short] = Field(default_factory=list, max_length=50)
    warnings: list[Short] = Field(default_factory=list, max_length=30)

class ParsedPatchDTO(NonEmptyPatch):
    internships: list[Short] | None = Field(default=None, max_length=20)
    workExperience: list[Short] | None = Field(default=None, max_length=20)
    campusExperience: list[Short] | None = Field(default=None, max_length=20)
    volunteerExperience: list[Short] | None = Field(default=None, max_length=20)
    awards: list[Short] | None = Field(default=None, max_length=20)
    competitions: list[Short] | None = Field(default=None, max_length=20)
    education: list[Education] | None = Field(default=None, max_length=20)
    projects: list[Project] | None = Field(default=None, max_length=30)
    skills: list[Short] | None = Field(default=None, max_length=100)
    certificates: list[Short] | None = Field(default=None, max_length=50)

class ResumeImportDTO(Contract):
    resumeId: Short
    selectedFields: list[Literal['education','projects','skills','certificates','internships']] = Field(min_length=1, max_length=5)

class SceneConfig(Contract):
    """训练会话的场景配置参数（兼容面试与答辩六种场景）。"""
    topic: Annotated[str, Field(max_length=500)] = ''  # 答辩课题名称
    targetRole: Annotated[str, Field(max_length=120)] = ''  # 求职目标岗位
    jobDescription: Annotated[str, Field(max_length=12000)] = ''  # 求职岗位描述（JD）
    activityType: Annotated[str, Field(max_length=120)] = ''  # 志愿活动类型
    targetClub: Annotated[str, Field(max_length=120)] = ''  # 目标社团名称
    clubDescription: Annotated[str, Field(max_length=2000)] = ''  # 社团简介
    requirements: Annotated[str, Field(max_length=2000)] = ''  # 活动或社团要求

class SessionCreateDTO(Contract):
    """创建训练会话请求体，包含模式与场景交叉必填校验。"""
    mode: Mode  # 训练模式（interview / defense）
    scene: Scene  # 具体场景
    sceneConfig: SceneConfig  # 场景配置参数
    profileId: Short  # 关联画像 ID
    modality: Literal['text','voice'] = 'text'  # 交互模态（文字 / 语音）
    resumeId: Short | None = None  # 面试模式可选关联的已确认简历 ID
    materialIds: list[Short] = Field(default_factory=list, max_length=10)  # 答辩模式关联的已确认材料 ID 列表
    clientSessionId: Short  # 客户端生成的幂等会话标识
    @model_validator(mode='after')
    def scene_required(self):
        """校验 mode 与 scene 的合法配对以及对应场景必填字段和材料约束。"""
        if self.mode == 'defense':
            if self.scene not in ('thesis','research','course'):
                raise ValueError('答辩模式需要 thesis、research 或 course 场景')
            if not self.sceneConfig.topic or not self.materialIds:
                raise ValueError('答辩需要填写 topic 并选择已确认的 materialIds')
            if self.resumeId:
                raise ValueError('答辩不使用 resumeId')
            return self
        if self.scene not in ('employment','volunteer','club') or self.materialIds:
            raise ValueError('面试模式与场景或材料不匹配')
        name = {'employment':'targetRole','volunteer':'activityType','club':'targetClub'}[self.scene]
        if not getattr(self.sceneConfig, name):
            raise ValueError(f'{self.scene} 场景需要填写 {name}')
        return self

class SessionPatchDTO(NonEmptyPatch):
    """更新会话标题或模态请求体。"""
    title: Short | None = None  # 新会话标题
    modality: Literal['text','voice'] | None = None  # 新交互模态

class FinishDTO(Contract):
    """结束会话请求体。"""
    reason: Literal['user_end','flow_complete'] = 'user_end'  # 结束原因（用户主动结束 / 流程自然完成）

class MessageCreateDTO(Contract):
    """提交用户回答消息请求体。"""
    clientMessageId: Short  # 客户端幂等消息标识
    kind: Literal['answer'] = 'answer'  # 消息类型（用户端固定为 answer）
    content: Text  # 用户确认后的回答文本内容
    inputMode: Literal['text','voice'] = 'text'  # 输入方式（文字 / 设备端语音转写）
    audioId: Short | None = None  # 可选语音片段标识

class WeakPointDTO(Contract):
    """创建训练弱项请求体。"""
    dimensionKey: DimensionKey  # 关联评分维度键
    messageIds: list[Short] = Field(default_factory=list, max_length=50)  # 关联的会话消息证据 ID 列表
    note: Annotated[str, Field(max_length=2000)] = ''  # 用户补充复盘笔记

class MemorySettingsDTO(Contract):
    """长期记忆开关配置请求/响应体。"""
    enabled: bool  # 是否启用长期记忆

class Dimension(Contract):
    """单个评分维度的得分、消息证据与改进建议模型。"""
    key: DimensionKey  # 维度英文键
    label: Short  # 维度中文名称
    score: Annotated[int, Field(ge=0, le=100)]  # 0~100 整数评分
    evidence: list[Short] = Field(max_length=100)  # 真实用户消息 messageId 列表
    strengths: list[Short] = Field(min_length=1, max_length=10)  # 优点列表
    issues: list[Short] = Field(min_length=1, max_length=10)  # 问题列表
    suggestions: list[Short] = Field(min_length=1, max_length=10)  # 可执行建议列表

class Scorecard(Contract):
    """模型输出的四维评分卡基础结构（强制刚好 4 个维度）。"""
    dimensions: list[Dimension] = Field(min_length=4, max_length=4)  # 四个维度评估详情
    summary: Annotated[str, Field(min_length=1, max_length=2000)]  # 整体复盘总结
    actionItems: list[Short] = Field(min_length=1, max_length=10)  # 下一次练习行动项

class MessageVO(Contract):
    """单条对话消息响应视图。"""
    messageId: str  # 消息唯一 ID
    sessionId: str  # 所属会话 ID
    seq: int  # 会话内递增消息序号
    role: Literal['user','assistant']  # 发言角色
    kind: Literal['answer','question','review']  # 消息种类
    content: str  # 消息正文内容
    inputMode: Literal['text','voice']  # 输入方式
    stage: Stage  # 产生该消息时所处的训练阶段
    createdAt: str  # 创建时间（UTC ISO 字符串）
    audioId: str | None = None  # 可选音频标识
    agentId: str | None = None  # 发言子智能体唯一标识（用户消息或旧数据为 None）
    agentName: str | None = None  # 发言子智能体中文角色名（如 主面官、技术/专业面官、方法论评委）

class UserVO(Contract):
    """当前用户基础信息响应视图。"""
    userId: str  # 用户唯一 ID
    nickname: str  # 展示昵称
    avatarUrl: str | None = None  # 头像地址
    emailMasked: str  # 脱敏后的账号/邮箱
    createdAt: str  # 注册时间

class UserRef(Contract):
    """登录响应中嵌套的精简用户引用。"""
    userId: str  # 用户 ID
    nickname: str  # 昵称

class RegisterVO(Contract):
    """注册成功响应视图。"""
    userId: str  # 新建用户 ID

class TokensVO(Contract):
    """登录与刷新令牌响应视图。"""
    accessToken: str  # JWT 访问令牌
    refreshToken: str  # 随机刷新令牌
    expiresIn: int  # 访问令牌有效期（秒）
    user: UserRef | None = None  # 登录时附带的用户摘要

class ProfileVO(ProfileCreateDTO):
    """用户画像响应视图（继承创建字段并附带元数据与完成状态）。"""
    profileId: str  # 画像 ID
    completionStatus: Literal['ready','draft']  # 画像完整度状态
    version: int  # 乐观锁当前版本号
    createdAt: str  # 创建时间
    updatedAt: str  # 最近更新时间

class ProfileMatchVO(ProfileVO):
    """场景画像推荐响应视图。"""
    matchReason: str  # 匹配原因说明
    isRecommended: bool  # 是否推荐直接使用

class ResumeVO(Contract):
    """简历摘要及详情响应视图。"""
    resumeId: str  # 简历 ID
    fileName: str  # 原始文件名
    mimeType: str  # 文件 MIME 类型
    status: Literal['uploaded','queued','processing','review_required','confirmed','failed']  # 生命周期状态
    createdAt: str  # 上传时间
    updatedAt: str  # 最近更新时间
    parsedContent: ParsedContent | None = None  # 详情模式下返回的结构化解析内容
    error: str | None = None  # 解析失败原因

class ParseJobVO(Contract):
    """异步解析任务入队响应视图。"""
    jobId: str  # 解析任务 ID
    status: str  # 当前任务状态

class DefenseContent(Contract):
    """答辩材料结构化抽取内容模型。"""
    topic: Annotated[str, Field(max_length=500)] = ''  # 课题主题
    outline: list[Text] = Field(default_factory=list, max_length=50)  # 内容大纲
    keyPoints: list[Text] = Field(default_factory=list, max_length=50)  # 核心论点/要点
    methods: list[Text] = Field(default_factory=list, max_length=50)  # 研究方法
    results: list[Text] = Field(default_factory=list, max_length=50)  # 实验或案例结果
    possibleQuestions: list[Text] = Field(default_factory=list, max_length=30)  # 预设可能评委提问
    warnings: list[Short] = Field(default_factory=list, max_length=30)  # 缺失项或抽取提示

class DefensePatchDTO(NonEmptyPatch):
    """手动编辑答辩材料结构化内容请求体。"""
    topic: Annotated[str, Field(min_length=1, max_length=500)] | None = None  # 课题主题
    outline: list[Text] | None = Field(default=None, max_length=50)  # 内容大纲
    keyPoints: list[Text] | None = Field(default=None, max_length=50)  # 核心要点
    methods: list[Text] | None = Field(default=None, max_length=50)  # 研究方法
    results: list[Text] | None = Field(default=None, max_length=50)  # 研究结果
    possibleQuestions: list[Text] | None = Field(default=None, max_length=30)  # 可能提问列表

class DefenseMaterialVO(Contract):
    """答辩材料摘要与详情响应视图。"""
    materialId: str  # 答辩材料 ID
    fileName: str  # 原始文件名
    mimeType: str  # 文件 MIME 类型
    status: Literal['uploaded','queued','processing','review_required','confirmed','failed']  # 生命周期状态
    createdAt: str  # 上传时间
    updatedAt: str  # 最近更新时间
    parsedContent: DefenseContent | None = None  # 详情模式下返回的结构化内容
    error: str | None = None  # 解析失败信息

class DefenseParseVO(DefenseContent):
    """答辩材料解析结果轮询响应视图。"""
    status: str  # 解析任务状态
    jobId: str | None  # 任务 ID
    error: str | None  # 失败原因

class ResumeParseVO(ParsedContent):
    """简历解析结果轮询响应视图。"""
    status: str  # 解析任务状态
    jobId: str | None  # 任务 ID
    error: str | None  # 失败原因

class ResumeSnapshot(Contract):
    """固化在会话中的不可变简历快照模型。"""
    resumeId: str  # 原简历 ID
    fileName: str  # 原文件名
    parsedContent: ParsedContent  # 创建会话时的已确认解析内容快照

class SessionVO(Contract):
    """训练会话摘要与详情响应视图。"""
    sessionId: str  # 会话唯一 ID
    title: str  # 会话标题
    mode: Mode  # 训练模式
    scene: Scene  # 训练场景
    status: Literal['active','generating_report','completed','failed','cancelled']  # 会话状态
    stage: Stage  # 当前所处阶段
    isEnded: bool = False  # 会话对话是否已结束（进入复盘或非 active 状态时为 True）
    modality: Literal['text','voice']  # 交互模态
    profileSnapshotVersion: int  # 创建时快照画像的版本号
    createdAt: str  # 创建时间
    startedAt: str  # 开始时间
    updatedAt: str  # 最近更新时间
    endedAt: str | None  # 结束或取消时间
    reportId: str | None  # 关联评分报告 ID
    reportStatus: Literal['pending','ready','failed'] | None  # 报告生成状态
    overallScore: int | None  # 综合总分（报告完成后有值）
    sceneConfig: SceneConfig | None = None  # 详情模式下返回的场景配置
    profileSnapshot: ProfileVO | None = None  # 详情模式下返回的不可变画像快照
    resumeSnapshot: ResumeSnapshot | None = None  # 详情模式下返回的不可变简历快照
    materialSnapshots: list[dict] = Field(default_factory=list)  # 详情模式下返回的不可变答辩材料快照列表
    firstPrompt: str | None = None  # 详情模式下返回的开场白文本
    messagesUrl: str | None = None  # 详情模式下返回的消息列表接口路径
    activeResponseId: str | None = None  # 当前仍在排队/生成/等待报告的活跃回复 ID

class FinishVO(Contract):
    """结束会话响应视图。"""
    status: Literal['generating_report','completed']  # 当前会话状态
    reportId: str  # 关联评分报告 ID

class CancelVO(Contract):
    """取消会话响应视图。"""
    status: Literal['cancelled']  # 取消后的固定状态
    cancelledAt: str  # 取消时间

class MessageAcceptedVO(Contract):
    """提交消息受理响应视图。"""
    userMessageId: str  # 已落盘的用户消息 ID
    responseId: str  # 供 SSE 订阅的后台回复任务 ID
    status: Literal['queued']  # 初始排队状态

class ReportVO(Scorecard):
    """完整评分报告响应视图（在四维评分卡基础上补充报告元数据与弱项标签）。"""
    reportId: str  # 报告 ID
    sessionId: str  # 所属会话 ID
    mode: Mode  # 训练模式
    status: Literal['completed']  # 完成状态
    overallScore: int  # 四维均分四舍五入后的总分
    weakPointTags: list[DimensionKey]  # 得分低于 70 分的弱项维度列表
    evaluationSource: str  # 评分来源（deepseek / demo / insufficient_evidence）
    generatedAt: str  # 报告生成时间

class WeakPointVO(Contract):
    """弱项记录响应视图。"""
    weakPointId: str  # 弱项 ID
    sessionId: str  # 来源会话 ID
    mode: Mode  # 训练模式
    dimensionKey: DimensionKey  # 对应维度键
    messageIds: list[str]  # 关联消息证据 ID 列表
    note: str  # 复盘笔记
    createdAt: str  # 创建时间

class MemorySource(Contract):
    """长期记忆来源追溯对象。"""
    sessionId: str  # 产生该记忆的训练会话 ID

class MemoryVO(Contract):
    """单条长期记忆响应视图。"""
    memoryId: str  # 记忆 ID
    content: str  # 记忆摘要内容
    source: MemorySource  # 来源会话引用
    createdAt: str  # 写入时间

class ErrorVO(BaseModel):
    """统一业务与系统错误响应信封模型。"""
    code: str  # 机器可读业务错误码
    message: str  # 面向用户的中文错误提示
    requestId: str  # 请求追踪 ID
    details: list[dict[str,str]] | None = None  # 字段级校验错误明细列表
