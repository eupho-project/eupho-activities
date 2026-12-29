# 活动时间线 · 0.2.0

一个只读 Eupho 应用。它按设备自然日查询已有记录，综合判断当时可能发生的活动。可以切换日期和时段、按活动筛选、展开查看依据。默认隐藏原话。

## 安装

适用于已经初始化、安装并启用了 Eupho Core 0.17 的 Linux Tenon 实例。联调基线为 Tenon c504205、Core 7109e41、dev0-3、App 3.0、Context 3.0。新装前请核对目标分支包含 0.2.0。私有仓库需要部署机的 SSH Agent 已加载有读取权限的密钥，并已核验主机密钥。不要在 URL 里放令牌。

在宿主停机时，进入 Tenon 运行根。若已审阅来源及匹配的服务许可，可一行安装并启用。建议用已审阅的完整提交号替代可变的 `dev`。

```bash
tenon install --git ssh://git@github.com/eupho-project/eupho-activities.git --ref dev --yes --grant-all --enable
```

`--yes` 跳过交互确认。希望先核对安装预览时去掉它。在已运行的 Tenon 控制台里，从 `install` 开始输入即可。若从本地源码包根交互安装，`ROOT` 指向已初始化的运行根。

```bash
tenon --root "${ROOT:?}" install . --grant-all --enable
```

交互安装时请确认预览中的来源、指纹、模块和授权变更。应只有 `soundlog.activities.timeline` 这一个新模块。若看到旧的 extract 或 App 2.0，取消并核对版本。

- `--grant-all` 一次性匹配服务，可能给已有模块增加许可。此包只需 timeline 提供 eupho.app、消费 eupho.context，Core 反向授权。若有额外匹配，取消后按[官方指南](https://github.com/eupho-project/tenon-host/blob/c504205/docs/reference/cli.md#install)逐项授权。
- `--enable` 在线时安排启动，离线安装后需正常启动宿主。首次启动随包 uv 准备 Python 3.14.8 和锁定的 Tenon SDK，需要 Git、基础 GNU 工具、flock、系统 CA、访问公共依赖源的网络。无需 FFmpeg、GPU、转写模型或模型密钥。
- 已装 0.1.0 时不要重复 install。先核对宿主和 Core 兼容性、备份运行根，停用旧的 `soundlog.activities.extract`，按 Tenon 的升级流程对本包执行 `upgrade .`，复核服务许可与 timeline 的启用状态。被删除模块仍启用时宿主会拒绝升级。旧处理器生成的 recording_activity 不参与推断，应用不删除历史记录。

## 使用与权限

1. 由管理员安装所需的官方处理器，用户在 Desktop 的「设置 → 模块设置」核对范围、配置并按需授权。ASR 和环境音由 [eupho-audio](https://github.com/eupho-project/eupho-audio) 提供，定位点由 [eupho-location](https://github.com/eupho-project/eupho-location) 提供。已有记录可以直接分析。只有原件没有相应记录时，须先完成处理，安装 App 不会补跑原件。
2. 使用支持[通用 WebView 宿主](https://github.com/eupho-project/eupho-desktop/pull/29) 的 Desktop。目前内测版只允许默认的 20003 实例分发应用，自建实例上成功安装不代表桌面端能加载页面。在「添加应用」中选择「活动时间线」，再到「详情与权限」允许读取记录。安装、个人设置、处理器授权、App 读记录授权各自独立。
3. 选择日期和时段，点击活动展开依据。修改个人偏好后点击页面内的刷新。应用设置由宿主渲染，可控制显示摘录、使用定位、合并相邻同类活动的间隔（0–15 分钟，默认 3）。
4. `records.read` 允许读取本账号所有记录及未来类型。此次实现只查询下列类型。关闭定位会从查询中移除 location，隐藏摘录时文本仅在本次服务端推断中使用。应用无外发、后台读取、原件读取或写记录能力，不留存上下文或坐标。

## 推断边界

| 记录 | 用途 |
| --- | --- |
| speech · eupho_audio.speech.v1、note | 判断当下的行动陈述或交互信号，过滤回忆、计划、疑问和否定。 |
| ambient · eupho_audio.ambient.v1 | 使用已有声音标签和分数。键盘声只能说明键盘操作，独立的餐具声也不能判为用餐。 |
| location · eupho_location.point.v1 | 有精度信息的相邻 WGS84 点用于估计移动和停留，不查询地名。 |

在记录边界上分段，组合同时有效的线索。咀嚼声与停留或餐具声重合时可提示用餐。短通话或项目讨论优先于持续的编程活动，结束后恢复底层活动。相邻同类片段可跨原件合并，但不跨越其他已识别活动。点事件用 1 秒表示。无可靠线索的时间不补全，合并片段的跨度包含间隙。

这些是可解释的规则推断，无法确认说话人身份，也无法仅凭安静或固定位置识别三小时编程。重叠行为每段只显示优先级最高者。一次查询不超过 26 小时、256 页，每页最多 20 条，结果超过容量或回调失败时不显示不完整的时间线。可改选 6 小时时段。

## 验证

在源码根用 Python 3.14.8 运行 `python -B -m unittest discover -s tests`。端到端验收在配套 Server 源码根、已同步开发依赖的环境运行。PKG 为本包绝对路径，TENON 为宿主二进制。检查输出指纹并核对源码后再执行第二条命令。

```bash
python -B -m tools.eupho_check package "$PKG" --tenon "$TENON"
PYTHONPATH=. python -B "$PKG/tests/integration.py" --tenon "$TENON" --approve "${FP:?}"
```

联调创建临时宿主、私有 PostgreSQL、回环 HTTP 与合成账号。测试从 Server 合成样本夹具创建临时随记生产者，验证两个来源、前端 Pipe、个人设置和撤权。该夹具不交付，测试不需要真实音频。官方结构化记录匹配由单测覆盖。

前端使用固定文件列表、次序、权限和 ZIP 元数据。0.2.0 default 包 10753 字节，SHA-256 为 `fe12158602d3f365deeb3e057b2030a33155ad67705eb9ad303b88c288315506`。固定摘要只用于复核此版本和桌面端回归测试。通用宿主根据受信实例提供的目录和应用声明校验前端包。
