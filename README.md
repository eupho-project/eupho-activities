# 活动时间线 · 0.3.0

一个只读 Eupho 应用。它按设备自然日查询已有记录，综合判断当时可能发生的活动。可以切换日期和时段、按活动筛选、展开查看依据。默认隐藏原话。0.3.0 支持自定义 OpenAI 兼容的模型服务，未配置时使用规则。远程模型只在用户主动点击并获授权后调用。页面显示实际推断方式和本次读到的记录类型。

## 安装

使用 Linux Tenon、App 3.0、Context 3.0。自动选择类型并关闭定位时需要 Core 支持 `exclude_type`（[d17bd6a](https://github.com/eupho-project/eupho-server/commit/d17bd6a) 或后续版本）。旧版 Core 可手动列出允许的类型，应用不会在排除筛选失败后放宽查询。当前本地修改请使用源码安装或升级，远端包含 0.3.0 后再使用 Git 安装。私有仓库需要部署机的 SSH Agent 已加载有读取权限的密钥，并已核验主机密钥。不要在 URL 里放令牌。

在宿主停机时，进入 Tenon 运行根。若已审阅来源及匹配的服务许可，可一行安装并启用。建议用已审阅的完整提交号替代可变的 `dev`。

```bash
tenon install --git ssh://git@github.com/eupho-project/eupho-activities.git --ref dev --yes --grant-all --enable
```

`--yes` 跳过交互确认。希望先核对安装预览时去掉它。在已运行的 Tenon 控制台里，从 `install` 开始输入即可。若从本地源码包根交互安装，`ROOT` 指向已初始化的运行根。

```bash
tenon --root "${ROOT:?}" install . --grant-all --enable
```

交互安装时请确认预览中的来源、指纹、模块和授权变更。应只有 `soundlog.activities.timeline` 这一个新模块。若看到旧的 extract 或 App 2.0，取消并核对版本。

- `--grant-all` 一次性匹配服务，可能给已有模块增加许可。此包需 timeline 提供 eupho.app、消费 eupho.context，Core 反向授权。外发还需账号单独批准。若有额外匹配，取消后按[官方指南](https://github.com/eupho-project/tenon-host/blob/c504205/docs/reference/cli.md#install)逐项授权。
- `--enable` 在线时安排启动，离线安装后需正常启动宿主。首次启动随包 uv 准备 Python 3.14.8 和锁定的 Tenon SDK、h11，需要 Git、基础 GNU 工具、flock、系统 CA、访问公共依赖源的网络。无需 FFmpeg、GPU、转写模型或模型密钥。
- 已装 0.1.0 或 0.2.0 时不要重复 install。先核对宿主和 Core 兼容性、备份运行根，如仍启用旧的 `soundlog.activities.extract`，先停用它，按 Tenon 的升级流程对本包执行 `upgrade .`，复核服务许可与 timeline 的启用状态。被删除模块仍启用时宿主会拒绝升级。应用不删除历史记录。升级后请复核来源范围和个人设置。

## 使用与权限

1. 由管理员安装所需的官方处理器，用户在 Desktop 的「设置 → 模块设置」核对范围、配置并按需授权。ASR 和环境音由 [eupho-audio](https://github.com/eupho-project/eupho-audio) 提供，定位点由 [eupho-location](https://github.com/eupho-project/eupho-location) 提供。已有记录可以直接分析。只有原件没有相应记录时，须先完成处理，安装 App 不会补跑原件。
2. 使用支持[通用 WebView 宿主](https://github.com/eupho-project/eupho-desktop/pull/29) 的 Desktop。目前内测版只允许默认的 20003 实例分发应用，自建实例上成功安装不代表桌面端能加载页面。在「添加应用」中选择「活动时间线」，再到「详情与权限」允许读取记录。安装、个人设置、处理器授权、App 读记录授权各自独立。
3. 选择日期和时段，点击活动展开依据。修改个人偏好后点击页面内的刷新。应用设置由宿主渲染，可控制显示摘录、使用定位、合并相邻同类活动的间隔（0–15 分钟，默认 3）。
4. `records.read` 覆盖该账号全部记录。个人设置中的「参与推断的记录类型」留空时不传 `type`，直接按时间分页，新类型自动加入。可填 `speech,ambient,motion,note` 等实际类型名，最多 100 个，支持中英文逗号。关闭定位优先于类型选择，始终排除 `location`。过滤只缩小查询范围，不改变授权。
5. 新类型使用通用正文和可选的 `data.label`。已识别的转写、环境音和定位格式有专用处理。标记为 assistant、system、tool、developer 的消息不参与判断。页面的读取类型和扫描计数包含未采纳的记录。

## 配置 OpenAI 兼容模型

管理员在 [Tenon 运行根](https://github.com/eupho-project/tenon-host/blob/27dee49/docs/reference/configuration.md) 下的 `config/soundlog.activities.timeline.toml` 保存实际配置。文件只允许运行用户读取和写入，Linux 下使用权限 0600。更新后重启该模块。不要把真实密钥放入代码、Git、个人设置或前端。配置缺省时使用规则，非法配置会阻止模块启动。

[DeepSeek 示例](https://api-docs.deepseek.com/zh-cn/)中的密钥需要替换为实际值。

```toml
[llm]
base_url = "https://api.deepseek.com"
api_key = "REPLACE_WITH_PRIVATE_KEY"
model = "deepseek-flash"
```

- `base_url` 支持 API 前缀（例如 `https://gateway.example/v1`）或完整的 `/chat/completions` 地址。远程服务必须使用 HTTPS 并通过证书校验。地址不含用户名、密码、查询参数或片段。应用不读取代理，不跟随重定向，不自动重试。
- `api_key` 作为 Bearer 凭据发送。免鉴权的服务可省略此字段。`model` 使用服务端真实的模型 ID。服务需支持非流式 Chat Completions 和 `response_format={"type":"json_object"}`。对 `api.deepseek.com` 显式关闭[思考模式](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)，其他服务不传该参数。
- 原有的 `[llm]` 下 `port` 和 `model` 配置仍可使用，相当于 `http://127.0.0.1:端口/v1`。本机服务必须受信任，不能作为外发代理。

### 使用和授权

普通浏览、切换日期和刷新只调用 `browse`，要求 `records.read`。配置回环模型时，浏览可自动使用本机模型。配置远程模型时，浏览先展示规则结果与外发目标，点击「使用远程模型分析本时段」才调用 `browse_remote`。Core 需批准 `records.read`、`model.invoke`、`data.egress` 和对应的目标范围。更换目标或模型后须重新核对授权。个人设置「允许使用模型推断活动」关闭后不调用任何模型。

### 本地检查

在源码根运行 `uv run --locked python -B check_llm.py` 仅校验配置。Windows 默认读取 `%LOCALAPPDATA%\Eupho\activities\config\soundlog.activities.timeline.toml`，其他系统默认读取当前目录下的 `config/soundlog.activities.timeline.toml`。可通过 `--config` 传入文件路径。追加 `--live` 会向已配置的服务发送两条合成样例，可能产生费用。检查工具不读取用户记录。Windows 检查配置不会自动同步到 Linux，实际运行以 Tenon 启动配置为准。

### 模型输入与输出

- 输入仅含批次内编号、相对秒数、类型、正文前 384 字和标签前 48 字。定位记录只生成移动或停留线索，不传定位原文和坐标。账号、调用句柄、记录 ID 和原件不进入请求。其他记录的正文仍可能含敏感信息；隐藏摘录只控制页面显示。
- 模型只返回活动分类与证据编号。应用校验可选分类和编号，按原记录还原时间与依据。有效的空列表表示没有足够证据。模型无法添加时间、摘录或自由文本标签。
- 按时间分批，每批最多 128 条线索、请求 32 KiB，总计最多 512 条、8 批。模型总预算最多 6 秒，受父调用剩余时间限制。超限、服务失败、超时或响应不合法时整次改用规则，不拼接半份结果。可缩短时段或筛选来源。Core 授权失败时直接停止。

## 推断边界

在记录边界上分段，组合同时有效的线索。咀嚼声与停留或餐具声重合时可提示用餐。短通话或项目讨论优先于持续的编程活动，结束后恢复底层活动。相邻同类片段可跨原件合并，但不跨越其他已识别活动。点事件用 1 秒表示。无可靠线索的时间不补全，合并片段的跨度包含间隙。

规则和模型都可能误判，无法确认说话人身份，也无法仅凭安静或固定位置识别三小时编程。重叠行为每段只显示优先级最高者。一次查询不超过 26 小时、256 页，每页最多 20 条，结果超过容量或回调失败时不显示不完整的时间线。可改选 6 小时时段。

## 验证

在源码根用 Python 3.14.8 运行 `uv run --locked python -B -m unittest discover -s tests -v`。模型测试在本机启动临时 HTTP 服务，使用合成响应，不需要权重或外部模型。端到端验收在配套 Server 源码根、已同步开发依赖的环境运行。PKG 为本包绝对路径，TENON 为宿主二进制。检查输出指纹并核对源码后再执行第二条命令。

```bash
python -B -m tools.eupho_check package "$PKG" --tenon "$TENON"
PYTHONPATH=. python -B "$PKG/tests/integration.py" --tenon "$TENON" --approve "${FP:?}"
```

联调创建临时宿主、私有 PostgreSQL、回环 HTTP 与合成账号。测试从 Server 合成样本夹具创建临时随记生产者，验证两个来源、前端 Pipe、个人设置和撤权。该夹具不交付，测试不需要真实音频。官方结构化记录匹配由单测覆盖。

前端使用固定文件列表、次序、权限和 ZIP 元数据。0.3.0 default 包 12569 字节，SHA-256 为 `b834734af850d35752f03cf827bc34a382f17bdd026990bf78b3a7d3345e08d9`。固定摘要只用于复核此版本和桌面端回归测试。通用宿主根据受信实例提供的目录和应用声明校验前端包。
