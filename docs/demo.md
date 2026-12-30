# BoardProof 演示视频 · 两项换脚都匹配，为什么还要复核？

#嘉立创EDA AI生态热身赛

[观看或下载 1080p 视频](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4) · [仓库中的 MP4 文件](BoardProof.mp4) · [原始终端记录](session.cast)

时长 1 分 52 秒，H.264，24 帧/秒，中文图文解说，静音。若浏览器直接下载文件，或仓库页未提供内嵌播放，请用本地播放器打开仓库内的 `docs/BoardProof.mp4`。

## 视频简介

评审温度记录板时，硬件工程师需要确认实际改版是否符合变更单。变更单只批准了调换 U2 的数据脚和时钟脚。BoardProof 比较两版嘉立创 EDA 工程，定位到换脚之外的型号变化，并列出两版引脚的同网端点和原文行号。片中还演示了选板出错后如何恢复、纯改名和误接电源的不同结果，以及桌面 CLI 的独立交叉验证。

| 时间 | 操作与复核依据 |
| --- | --- |
| 00:00 | 温度记录板的审查任务。高亮 U2.1 的同网器件，虚线仅示意网络关系。 |
| 00:07 | 检查 Python、示例目录和[换脚清单](../examples/swap-intent.json)。 |
| 00:19 | 将新版板名指定为 `Wrong`，读取错误提示和退出码 2。 |
| 00:28 | 改成 `Main` 重新核对。两项换脚匹配，U2 从 TS-06A 换成 TS-06B 未列入清单，返回 1。 |
| 00:41 | 从[旧版](../examples/base/pcb/Main.epcb2#L33)和[新版](../examples/swap/pcb/Main.epcb2#L33)第 33 行核对 U2.1，接口同网端点从 J1.3 变为 J1.4。 |
| 00:50 | 纯改名在严格模式下返回 0。切到故障版，检查 C1.1 空网与 J1.5 改接电源，返回 1。 |
| 01:06 | 用嘉立创 EDA 专业版 4.1.148 读出官方示例两份副本的焊盘，与磁盘读数做四组对照。详见[复现步骤和故障处理](editor.md)。 |
| 01:25 | 在仓库根目录运行 `python3 -B tests/test_acceptance.py`，复核六例。 |
| 01:32 | 导出离线 HTML 和 JSON。默认模式下，报告写入成功可返回 0，报告中仍可包含待核项。 |
| 01:40 | 总结已实现功能、暂缓放行的原因、核验边界与复现方法。 |

## 如何复现

下载仓库后进入含 `boardproof.py` 的目录，使用 Python 3.10 或更新版本。前两条命令复现六例及离线报告，最后一条复现视频中的清单审查，预期退出 1。

```sh
python3 -B tests/test_acceptance.py
python3 boardproof.py --demo --html build/demo.html --json build/demo.json
python3 boardproof.py examples/base examples/swap --after-pcb Main --intent examples/swap-intent.json --details --html build/intent.html
```

通过浏览器打开 `build/intent.html`，点击“计划外 U2”检查换型，再点 U2.1 切换改版前后。工具比较文件中声明的网络、器件和属性，不能代替物理导通、电气安全、封装兼容性和可制造性检查。

## 录制说明

2026 年 12 月 30 日在 macOS 上使用仓库版本 [6f88f50](https://github.com/Snow233/BoardProof/commit/6f88f50) 录制。通过脚本把命令逐字送入交互式终端，记录回显、实际输出、退出码及时间戳。片中按章节重排终端显示区域，另加说明字幕与按报告数据绘制的示意图。终端记录采用 asciicast v2 格式，只记录输出流。可用兼容播放器离线回看，或把文件当作逐行 JSON 阅读。片头、示意图与片尾不在终端记录里。

视频文件 SHA-256 为 `5934722ee97027123c4380871cee943f0985dc1c876cf2bda6b250066a4e327f`。
