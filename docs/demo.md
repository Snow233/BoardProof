# BoardProof 操作实录 · 换脚都对了，能打样了吗？

**[观看或下载 1080p 视频](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4)** · [仓库内的 MP4](BoardProof.mp4) · [完整终端记录](session.cast) · [目标验收表](../README.md#目标验收表)

## 视频简介

#嘉立创EDA AI生态热身赛

温度记录板准备打样，变更单只批准调换 U2 的两个引脚。两项都匹配，为什么还要停下来？跟着 BoardProof 选板、读审批单、切换前后版本，在两版 PCB 第 39 行找到计划外换型。再从接口追到改变的同网引脚，把需要对照手册的证据交给同事或 AI 复核。后半段展示图板不一致、预留脚失效、接口移位，以及用嘉立创 EDA 专业版 CLI 检查临时副本的结果。

时长 **2 分 48 秒**，中文画内字幕，静音，H.264，1920 × 1080，24 帧/秒。GitHub 如直接下载文件，保存后用本地播放器打开。已解压仓库时可双击 [index.html](../index.html)，保留同级 `docs` 目录。

录制后新增了两个案例，可在解压后的首页直接打开。第 10 例从 37 项图板差异中找出需要先查的 14 项，第 11 例在 37 脚都没改的情况下，查出未获批准的厂家料号变化。详见[图板分组](sync.md#大批网名不一致时先查哪里)和[料号复核](bom.md#显示型号相同也能发现选料变化)。

| 时间 | 操作和结果 | 对应材料 |
| --- | --- | --- |
| 00:00 | 查看审批 CSV。给两侧载入同一份双板 ZIP，漏选 PCB 时保留输入，补选后生成报告。 | [双板样例](zip.md#先列出板名再选板) |
| 00:21 | 两项换脚都匹配。U2 的型号从 TS-06A 变成 TS-06B，属于计划外改动。 | [审批表](../examples/swap-plan.csv) |
| 00:32 | 换成两份独立 PCB。追踪不存在的位号，退出 2。改为 J1 重试，退出 1 并生成报告。 | [工作台](workbench.md#跑一遍换型审查) |
| 00:41 | 对照 U2.1 和 U2.2 的清单行与 PCB 行。J1.3 仍叫 SDA，同网端点从 U2.1 变成 U2.2。 | [接口追踪](watch.md) |
| 00:58 | 只选换型证据，保存问题。手写反向引文测试拦截，改正后保存回复，在新生成的同版报告中恢复。 | [复核单与回读](brief.md) |
| 01:27 | 原理图网表与 PCB 有 2 脚不一致。再用同一份预留清单核对已接电和真正留空的两块板。 | [图板核对](sync.md) · [预留脚](lint.md) |
| 01:48 | 37 脚网络未变，J1 锚点却移动 2.54 mm、转了 90° 并翻面。 | [位置核对](placement.md) |
| 02:00 | 用专业版 CLI 做原版和故障副本对照，24 脚中分别有 0 和 2 处差异。再检验编辑器位置读数。 | [桌面实测](editor.md) |
| 02:24 | 离线首页跳入案例，展开复现命令。终端运行 16 项公开验收，退出 0。 | [验收脚本](../tests/test_acceptance.py) |
| 02:39 | 已完成功能、检查边界和复现入口。 | [中文说明](../README.md) |

## 按片中流程复现

使用 Python 3.10 或更新版本，在仓库根目录执行下列命令。核心流程不需要额外依赖。第三条会打印本机地址，复制到浏览器。完成后在终端按 Ctrl+C 结束。

```sh
python3 -B tests/test_acceptance.py
python3 -B examples/generate.py --multiboard build/two-boards.zip
python3 -B tools/workbench.py
```

1. 「两版比较」的左右输入都选 `build/two-boards.zip`。先不选 PCB 点生成，确认出现选板提示。左选原型板，右选试制板，附加 `examples/swap-plan.csv`，追踪 `J1`。生成后看「已匹配 2/2」「计划外 1」和第 39 行。
2. 返回输入页点「传感器换型」。把追踪位号改为 `Missing`，重试时改回 `J1`。点 U2.1，再点「查看互换脚」和接口追踪的 J1.3。两版第 33、34 行分别对应审批表第 2、3 行。
3. 选 U2 型号变化并加入复核单，填写「替换为 TS-06B 后，如何核对第 1、2 脚的定义？」。保存 Markdown。展开「核对同事或 AI 的回复」填入空模板，保留编号，第三列填「核对手册」，第四列填具体核对步骤。先交换第二列中的新旧型号，再恢复原文。前者应提示引用不符，后者可以保存回复。重新生成同版报告，导入保存的回复，点「定位 E01」。
4. 在「图板核对」点「空网与错接」，查 C1.1、J1.5。切到「单板检查」，点「预留脚接电」，保留清单并把板换为 `examples/spare.json`，应从退出 1 变为 0。最后在「两版比较」点「接口移位」。

若只想在终端重做首个结果，先生成上述双板 ZIP，再运行以下命令，预期退出 1。报告写到 `build/review.html`。

```sh
python3 -B boardproof.py build/two-boards.zip build/two-boards.zip --before-pcb 原型板 --after-pcb 试制板 --watch J1 --intent examples/swap-plan.csv --impact --bom --strict --details --html build/review.html
```

### 可选的专业版核验

按[桌面实测](editor.md#一条命令复现)准备指定版本的官方样例并设置 `SAMPLE` 与 `EDA`。这里换用了有 3 页原理图、12 个器件、24 个逻辑引脚的官方示例，与前面的 37 脚自建样例分开。只对可信样例执行。

```sh
python3 -B boardproof.py --sync "$SAMPLE" --eda "$EDA"
python3 -B tools/verify_reference_editor.py "$SAMPLE" --eda "$EDA" --with-schematic --with-placement
```

第一条预期 24 脚一致、7 个输入文件未变。第二条自动创建副本并注入故障，验证两版焊盘、原理图和指定器件的位置，预期两条命令都退出 0。片中 `$FAULT` 是专门为展示错误输出建立的临时副本。要重现其退出 1 和两处行号，可在设置好上述变量的 POSIX shell 里执行以下命令。脚本只改临时副本，结束后自动清理。

```sh
python3 -B - "$SAMPLE" "$EDA" <<'PY'
import shutil, subprocess, sys, tempfile
from pathlib import Path
from tools.verify_reference_editor import modify
from tools.check_reference import fingerprint
sample = Path(sys.argv[1])
if sample.is_symlink() or any(p.is_symlink() for p in sample.rglob("*")):
    raise SystemExit("示例目录不能含链接")
before = fingerprint(sample)
with tempfile.TemporaryDirectory() as work:
    fault = Path(work) / "fault"
    shutil.copytree(sample, fault)
    pcb, = (fault / "pcb").glob("*.epcb2")
    modify(pcb)
    result = subprocess.run([sys.executable, "-B", "boardproof.py", "--sync",
                             str(fault), "--eda", sys.argv[2], "--details"])
if fingerprint(sample) != before:
    raise SystemExit("请检查示例文件")
raise SystemExit(result.returncode)
PY
```

![专业版从临时副本导出，C1.1 第 358 行为空，R2.2 第 399 行从 VCC 改接 GND](checklist.png)

## 录制和检查范围

- 录于 2026-12-31，代码为 [889ad89949f4](https://github.com/Snow233/BoardProof/tree/889ad89949f4b6b1bdc7f1ade7a45ddb7ad63041)，macOS arm64、Python 3.11.15、嘉立创 EDA 专业版 4.1.148.7025a4ca。后续版本可按当前 README 再跑验收。
- 浏览器画面取自本机实际操作的网页录屏。仅捕获页面区域，系统选文件窗口不入镜。选取片段、变速、停帧、放大和中文说明用于读数。复核示例的回复是手写测试数据，未调用在线模型。实际模型复核过程见 [AI 复核记录](agent.md)。
- 终端在伪终端中运行真实 shell，脚本逐字输入命令并读取 `echo $?`。视频按事件重放并缩短等待，长行折行显示。`session.cast` 保留原速的 9 组命令、输出及返回码，包括视频未展开的选错板、改选 Main 和位置命令。可用支持 asciicast v2 的播放器查看。
- 工具核对文件声明、器件属性、同网关系和指定锚点。引文一致不保证建议正确。装配、实际导通、封装兼容性、电气安全、DRC 和可制造性仍须单独验证。

| 文件 | SHA-256 |
| --- | --- |
| `BoardProof.mp4` | `275862f013d63d49f09828137a26e7a9fcd95aac3b52ea4dbe690ffddb24d2a5` |
| `session.cast` | `d163c3aecd12612a818334de7e24de006047dbc9fd29b5bbcbb9ec3bc385a063` |
