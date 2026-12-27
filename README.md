# 录音活动

Tenon 独立包 `soundlog.activities`，适配 Eupho Core 0.14.0 的 dev0-2 和 Desktop 只读日期列表。处理器在本机用 FFmpeg 与 SenseVoice 转写录音，按标点、连接词和中文动作规则生成多条带原话的活动线索。时间表示录音证据位置，无法据此判断所述事件何时发生、由谁完成。

## 先在 Linux 或 WSL 试一段

环境需要 FFmpeg、GNU 基础工具、flock、系统 CA 和可执行的 Linux 文件系统。随包 uv 准备 Python 3.14.8、锁定的依赖和约 229 MiB 模型，首次联网。模型与词表按 SHA-256 校验，缓存在 ~/.cache/soundlog-preview 或 XDG_CACHE_HOME 下的同名目录。可按 [prepare.py](modules/extract/prepare.py) 预放文件。使用前请核对 [模型来源与许可](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17)。

```sh
sh local.sh /path/to/recording.m4a
```

输出 JSON，duration、offset_ms、end_ms 单位都是毫秒。只在本机读取文件，不写入 EAR。请只处理已获授权的录音，妥善保管输出。

## 安装到已有的 Tenon 测试实例

在受信源码根运行。先停宿主，ROOT 指向已装好并启用 eupho.core.main 的运行根，TENON 指向可执行文件。检查源码、模型和依赖后手动输入 inspect 的指纹。启用处理器前确认运行账号能访问 /usr/bin/ffmpeg。

```bash
set -eu
host() { "${TENON:?}" --root "${ROOT:?}" "$@"; }
host inspect "$PWD"
read -rp '已审核的完整指纹 ' FP
host install "$PWD" --approve --expected-fingerprint "${FP:?}"
CORE=eupho.core.main
PROC=soundlog.activities.extract
APP=soundlog.activities.timeline
host grant "$CORE" consume eupho.processor
host grant "$PROC" provide eupho.processor
host grant "$CORE" provide eupho.task_context
host grant "$PROC" consume eupho.task_context
host grant "$CORE" consume eupho.app
host grant "$APP" provide eupho.app
host grant "$CORE" provide eupho.context
host grant "$APP" consume eupho.context
host enable "$PROC"
host enable "$APP"
host run
```

首次启动限时 300 秒。慢速网络可在启用前从已安装的包根，以运行用户执行 `TENON_MODULE_CACHE="$ROOT/cache/soundlog.activities.extract" ./launch --prewarm`。需使用该模块独立私有缓存目录。处理器和应用各自启动，不共用运行环境。

1. 用支持处理器授权的客户端确认「录音活动提取」可以处理后续录音。Desktop dev 03309a4 没有处理器授权入口。也可在已认证的 dev0-2 会话中 GET /api/dev0-2/modules，核对该处理器的输入，PUT /api/dev0-2/users/me/module-grants/soundlog.activities.extract，提交 {"base_policy_revision": 当前 policy_revision, "confirm_inputs": true}。不会自动回填历史录音。
2. 桌面端登录相同实例和账号，在「添加应用」中搜索「录音活动」，启用并同意 records.read。该权限覆盖本人全部记录，应用实际只请求本处理器的 recording_activity 和 soundlog.activity.v1。无外发范围，原件仅由处理器读取。
3. 上传新 WAV 或 M4A。任务完成后重新加载录音日期，按北京时间查看原话、录音 ID 后八位和相对位置。可通过应用设置 show_quote 隐藏原话，底层记录仍保留原话。

## 覆盖与限制

- 单段最多 128 MiB、31 分钟，时长声明允许 250 毫秒偏差。按约 20 至 25 秒窗口识别，尽量沿低能量处切分。短静音或没有命中的录音可成功返回零条。
- 面向普通话，涵盖会议、沟通、写作、开发、学习、用餐、运动、出行、家务、购物、休闲、休息、就医及其他动作。会过滤常见计划、疑问和否定。静默活动、纯背景音、隐含语义、跨窗口长句、多人重叠或一句多个动作可能漏识别或误判。结果标记为 inferred。相邻相同原话短间隔合并，不跨录音去重。
- 每页读 20 条，每次最多 256 页。单日最多 1024 条且行数据最多 248 KiB。超限或查询中断报错，避免把部分结果当成完整一天。

## 回归验证

Python 3.14.8 下运行 `python -B -m unittest discover -s tests`。真实链路测试需在 Eupho Server c6160c0 根目录、锁定的开发环境运行。仅用合成样本，启动临时 Tenon、PostgreSQL 和账号，结束时退出。测试句为“上午我们开会讨论了项目进度。然后我写完了报告。中午和同事一起吃午饭。下午去公园跑步。明天打算去看电影。”预期依次为会议、写作、用餐、运动。

```bash
# PKG 是本项目绝对路径，FP 是审阅过的指纹，WAV 是合成音频路径
PYTHONPATH=. python -B "$PKG/tests/integration.py" --tenon "$TENON" --approve "$FP" \
  --input "$WAV" --desktop-fixture /tmp/soundlog-fixture.json
# 可选 Node 24，DESKTOP 指向配套桌面端源码根
node "$PKG/tests/desktop.mjs" "$DESKTOP" /tmp/soundlog-fixture.json
```

M4A 加 --media-type audio/mp4。可用 --assets 指向已核验的模型和词表目录。测试仅保存合成账号的应用描述、页面与列表供本机解析。
