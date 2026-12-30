# BoardProof 演示视频 · 两项换脚都匹配，为什么还要复核？

#嘉立创EDA AI生态热身赛

[观看或下载 1080p 视频](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4) · [仓库中的 MP4 文件](BoardProof.mp4) · [原始终端记录](session.cast)

时长 2 分钟，H.264，24 帧/秒，中文图文解说，静音。若浏览器直接下载文件，或仓库页未提供内嵌播放，请用本地播放器打开仓库内的 `docs/BoardProof.mp4`。

## 视频简介

评审温度记录板时，硬件工程师需要确认实际改版是否符合变更单。变更单只批准了调换 U2 的数据脚和时钟脚。BoardProof 比较两版嘉立创 EDA 工程，定位到换脚之外的型号变化，并列出两版引脚的同网端点和原文行号。片中演示了本地工作台、图板核对、预留脚清单、接口追踪、公开验收和边界测试。

| 时间 | 操作与复核依据 |
| --- | --- |
| 00:00 | 打开本地工作台的公开换型样例，确认文件只在本机处理。 |
| 00:12 | 用真实 CLI 核对换脚清单。两项引脚变化匹配，U2 从 TS-06A 换成 TS-06B，返回 1。 |
| 00:24 | 展示工作台的两版比较、HTML、JSON、Markdown 和 SARIF 下载入口。 |
| 00:36 | 用图板核对演示 C1.1 空网与 J1.5 接入 +3V3，返回待复核。 |
| 00:48 | 用单板检查演示预留脚清单在正常板与误接板上的不同结果。 |
| 01:00 | 追踪 J1.3 / J1.4 的同网端点，确认 U2.1 与 U2.2 对端互换。 |
| 01:12 | 运行 12 例公开验收，覆盖改名、换脚、图板核对、预留脚和全板影响。 |
| 01:24 | 运行工作台边界测试，检查固定临时文件名、路径拒绝、截断输入和三种模式。 |
| 01:36 | 生成离线复核单，只保存选中的证据，最后说明实际导通、DRC 和可制造性边界。 |

## 如何复现

下载仓库后进入含 `boardproof.py` 的目录，使用 Python 3.10 或更新版本。前两条命令复现十二例验收及离线报告，最后一条复现视频中的清单审查，预期退出 1。

```sh
python3 -B tests/test_acceptance.py
python3 boardproof.py --demo --html build/demo.html --json build/demo.json
python3 boardproof.py examples/base examples/swap --after-pcb Main --intent examples/swap-intent.json --details --html build/intent.html
```

通过浏览器打开 `build/intent.html`，点击“计划外 U2”检查换型，再点 U2.1 切换改版前后。工具比较文件中声明的网络、器件和属性，不能代替物理导通、电气安全、封装兼容性和可制造性检查。

## 录制说明

2026 年 12 月 30 日在 macOS 上使用仓库版本 [74219b6](https://github.com/Snow233/BoardProof/commit/74219b6) 录制。通过脚本把命令逐字送入交互式终端，记录回显、实际输出、退出码及时间戳。片中按章节重排终端显示区域，另加说明字幕与按报告数据绘制的示意图。终端记录采用 asciicast v2 格式，只记录输出流。可用兼容播放器离线回看，或把文件当作逐行 JSON 阅读。片头、示意图与片尾不在终端记录里。

视频文件 SHA-256 为 `6ac7378d6c8e197944323a55e9efeeab480826f25bb2654c14f3a1899b0cb1af`。
