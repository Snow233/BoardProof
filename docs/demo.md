# BoardProof 演示视频 · 两项换脚都匹配，为什么还要复核？

#嘉立创EDA AI生态热身赛

[观看或下载 1080p 视频](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4) · [仓库中的 MP4 文件](BoardProof.mp4) · [命令输出摘录](session.cast)

时长 2 分钟，H.264，24 帧/秒，静态图文剪辑，静音。若浏览器直接下载文件，或仓库页未提供内嵌播放，请用本地播放器打开仓库内的 `docs/BoardProof.mp4`。

## 视频简介

评审温度记录板时，硬件工程师需要确认实际改版是否符合变更单。变更单只批准了调换 U2 的数据脚和时钟脚。BoardProof 比较两版嘉立创 EDA 工程，定位到换脚之外的型号变化，并列出两版引脚的同网端点和原文行号。片中展示离线报告截图和命令输出摘录，涵盖图板核对、预留脚清单和接口追踪。片中提到的工作台功能请按[操作指南](workbench.md)另行试用，画面未展示工作台的选文件过程。部分终端画面中文字显示不全，可读[输出摘录](session.cast)。

| 时间 | 内容 |
| --- | --- |
| 00:00 | 换脚清单、计划外换型和离线报告。 |
| 00:36 | C1.1 空网、J1.5 接入 +3V3、预留脚清单和接口追踪。 |
| 01:12 | 12 例验收和工作台边界测试的命令输出。 |
| 01:36 | 复核单、检查范围和复现命令。 |

## 如何复现

下载仓库后进入含 `boardproof.py` 的目录，使用 Python 3.10 或更新版本。前两条命令复现十二例验收及离线报告，最后一条复现视频中的清单审查，预期退出 1。

```sh
python3 -B tests/test_acceptance.py
python3 boardproof.py --demo --html build/demo.html --json build/demo.json
python3 boardproof.py examples/base examples/swap --after-pcb Main --intent examples/swap-intent.json --details --html build/intent.html
```

通过浏览器打开 `build/intent.html`，点击“计划外 U2”检查换型，再点 U2.1 切换改版前后。工具比较文件中声明的网络、器件和属性，不能代替物理导通、电气安全、封装兼容性和可制造性检查。

## 素材说明

本版视频用 10 张静态画面编排。仓库中的 `session.cast` 按播放顺序汇集四段命令输出，时间为编排时间。若要查看真实终端操作、选错板后的恢复和当时的桌面交叉验证，见[较早版本的视频、终端记录和对应说明](https://github.com/Snow233/BoardProof/blob/cbdf6aa/docs/demo.md)，其中的验收脚本为当时的六例版本。

视频文件 SHA-256 为 `6ac7378d6c8e197944323a55e9efeeab480826f25bb2654c14f3a1899b0cb1af`。
