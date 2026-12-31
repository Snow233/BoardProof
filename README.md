# BoardProof · 嘉立创 EDA 改版审查

<img align="right" width="305" src="docs/sensor.png" alt="温度记录板示意图，右上方是传感器 U2">

BoardProof 在本机对比嘉立创 EDA 专业版的两份 PCB。附上变更单，报告会按位号列出哪些改动没写进单子，哪些写了却没改。

[温度记录板的变更单](examples/swap-plan.csv)只列了两项改动。U2 的 1 脚从 SDA 换到 SCL，2 脚从 SCL 换到 SDA。两项都改对了，**传感器的型号也换了**。

- [改版前，第 39 行](examples/base/pcb/Main.epcb2#L39)　`TS-06A`
- [改版后，第 39 行](examples/swap/pcb/Main.epcb2#L39)　`TS-06B`

打样前还得查两份器件手册，确认新型号的脚序和额定值。这一步由工程师判断。

<br clear="both">

**[看操作实录 · 2 分 48 秒](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4)**　[按章节复现](docs/demo.md)　[目标验收表](#目标验收表)　[专业版实测](docs/editor.md)　[AI 复核记录](docs/agent.md)

#嘉立创EDA AI生态热身赛

## 先试一个案例

在 GitHub 点 `Code → Download ZIP`，解压后双击 [index.html](index.html)。11 个案例、视频和「中文说明」都能离线打开，无需安装 Python 或 EDA。说明页可按时间看实录，也可以展开验收表的任一项来复制命令。

只想试报告，也可以打开 [BoardProof.html 文件页](docs/BoardProof.html)，点右上角的 `Download raw file`，双击下载的文件。

1. 点「查看两版差异」。先看 U2 换型的两条原始记录。板图上用橙色标出 U2 的位置。
2. 点「已匹配 2」。选 U2.1，对照 PCB 第 33 行和变更单第 2 行。点「下一项」看 U2.2。
3. 选第 3 例，在「接口追踪」中点 J1.3。两版都叫 SDA，另一端从 U2.1 换成了 U2.2。

![U2 换型没有写进变更单。浅蓝底的一栏显示新版型号和 PCB 行号。](docs/walkthrough.jpg)

## 安装和首次运行

用 `python3 --version` 确认 Python 版本不低于 3.10。核心工具只用标准库。Windows 可把 `python3` 换成 `py -3 -X utf8`。

已经解压 ZIP 的话，在含 `boardproof.py` 的目录执行最后两行。

```sh
git clone https://github.com/Snow233/BoardProof.git
cd BoardProof
python3 -B tests/test_acceptance.py
python3 -B tools/workbench.py
```

验收脚本应打印 16 行 `PASS`，退出码为 0。打开工作台打印的第一个本机地址，依次点「传感器换型」「生成审查报告」。这里会看到 **退出 1 · 清单不符**，原因就是上面的换型。报告可另存为 HTML、JSON、Markdown 和 SARIF。按 Ctrl+C 关闭工作台。

工程只在本机处理。检查自己的板子时，可先看[工作台操作与报错示例](docs/workbench.md)。

### 用自己的文件

| 手上的资料 | 操作 | 重点看什么 |
| --- | --- | --- |
| 前后两版工程 | 选「两版比较」，每版单独打包为 [ZIP](docs/zip.md)，也可直接选 `.epcb2` | 多板时先从列表选板，查看换脚、空网、改名、换型和计划遗漏 |
| 原理图导出的 JLCEDA 网表和 PCB | 选「图板核对」，左侧放网表，右侧放 PCB | 按位号和脚号核对网名，区分缺件、缺脚和空网 |
| 一个可信的本机工程，已安装专业版 | 终端执行 `python3 -B boardproof.py --sync "$PROJECT" --eda "$EDA" --html build/live.html` | [桌面端只打开临时副本](docs/sync.md#用桌面版直接核对一个工程)，导出原理图和焊盘，先核实焊盘与磁盘一致 |
| 一块板和预留脚要求 | 选「单板检查」，可添加[预留脚清单](docs/lint.md) | 检查空网和可疑网络。预留脚接入电源、缺脚或 UID 不符时原确认会失效 |

终端也支持工程目录和 `.eprj3` 索引。下例先列板名，再核对两版。请替换示例路径，把输出放在源工程目录之外。

```sh
python3 -B boardproof.py old/project.eprj3 --list-pcbs
python3 -B boardproof.py old/project.eprj3 new/project.eprj3 --before-pcb Main --after-pcb Main --strict --details --html build/review.html --json build/review.json
```

## 目标验收表

以下 16 项在仓库根目录独立运行。按编号可在[验收脚本](tests/test_acceptance.py)中找到对应断言。脚本在临时目录调用真实命令行，额外生成四种报告，核对每个成功生成的 HTML 与 JSON 是否给出相同结果。第 06 项必须报错且不生成任何报告。[原始引脚和预期变化](examples/README.md)可逐项复算。

- **退出 0** 表示本次选项未触发拦截。未开启严格检查时，仍可能有待核项。
- **退出 1** 表示清单不符、关键件位置待核、图板有差异，或严格检查触发。报告可继续查看。清单是否符合以 `intent.ok` 为准。
- **退出 2** 表示输入、配置或输出错误。先修正再运行，不能沿用旧报告。可从第 06 项接着做第 15 项。

| 编号与目标 | 可执行命令 | 预期结果 |
| --- | --- | --- |
| 01 原版对照 | `python3 -B boardproof.py examples/base examples/base --strict` | 退出 0，11 个器件匹配，无差异 |
| 02 只改名称 | `python3 -B boardproof.py examples/base examples/rename --strict --details` | 退出 0，8 个网络、1 个位号改名，同网引脚对增减均为 0 |
| 03 换脚换型 | `python3 -B boardproof.py examples/base examples/swap --strict --details` | 退出 1，U2.1 与 U2.2 互换，另有型号和位号变化 |
| 04 计划外物料 | `python3 -B boardproof.py examples/base examples/swap --intent examples/swap-intent.json --details` | 退出 1，2 项匹配，U2 换型未获批准，0 项遗漏 |
| 05 空网误接 | `python3 -B boardproof.py examples/base examples/broken --strict --details` | 退出 1，C1.1 失去 +3V3，J1.5 从 ALERT 改接 +3V3 |
| 06 选错板 | `python3 -B boardproof.py examples/base examples/swap --after-pcb Wrong` | 退出 2，提示可选 Main，停止判定 |
| 07 接口追踪 | `python3 -B boardproof.py examples/base examples/swap --watch J1 --strict --details` | 退出 1，J1.3 的对端从 U2.1 变成 U2.2，J1.4 相反 |
| 08 图板一致 | `python3 -B boardproof.py --sync examples/schematic.net examples/base` | 退出 0，匹配 11 个位号，37 脚一致 |
| 09 图板差异 | `python3 -B boardproof.py --sync examples/schematic.net examples/broken --details` | 退出 1，35 脚一致，第 75 行空网、第 16 行改接电源 |
| 10 预留有效 | `python3 -B boardproof.py examples/spare.json --lint --nc examples/spare-nc.csv --lint-strict --details` | 退出 0，J1.4 与清单第 2 行的 UID 及留空要求一致 |
| 11 预留失效 | `python3 -B boardproof.py examples/spare-wired.json --lint --nc examples/spare-nc.csv --lint-strict --details` | 退出 1，清单第 2 行失效，J1.4 已接入 +3V3 |
| 12 全板影响 | `python3 -B boardproof.py examples/base examples/swap --impact --strict --details` | 退出 1，1 个区域改接 2 脚，同网引脚对减少、新增各 6 |
| 13 计划遗漏 | `python3 -B boardproof.py examples/base examples/base --intent examples/swap-plan.csv --details` | 退出 1，两版无差异，清单第 2、3 行的换脚均未执行 |
| 14 物料影响 | `python3 -B boardproof.py examples/base examples/swap --bom --strict --details` | 退出 1，U2 替换 1 件，TS-06A 减 1，TS-06B 加 1 |
| 15 选板恢复 | `python3 -B boardproof.py examples/base examples/swap --after-pcb Main --intent examples/swap-plan.csv --details` | 退出 1，Main 有 2 项换脚匹配，计划外 U2 换型在两版第 39 行 |
| 16 关键件位置 | `python3 -B boardproof.py examples/base examples/shift --watch J1 --placement J1 --placement J2 --details` | 退出 1，37 脚声明未变，J1 锚点移动 2.54 mm、转至 90° 并翻到底面，证据在第 17 行，J2 未动 |

### 补充验证

| 目标 | 运行方式 | 预期结果 |
| --- | --- | --- |
| 料号与审批 | [核对厂家和供应商料号](docs/bom.md#显示型号相同也能发现选料变化) | 37 脚未变，第 44 行供应商料号在审批表内，第 43 行厂家料号在审批表外 |
| 多板选取、反向追踪 | [生成双板 ZIP、列出候选板并比较](docs/zip.md#先列出板名再选板) | 标题区分两块板。交换两侧后换脚、换型和证据方向相反 |
| 单元与集成测试 | `python3 -B -m unittest discover -s tests -v` | 必测全部通过。缺少外部工程、桌面导出或 Node.js 时，相关可选测试会标明跳过 |
| 示例工程可复现 | `python3 -B examples/generate.py --check` | 五份文件夹工程和两份独立 PCB 与生成器一致 |
| 离线演示可复现 | `python3 -B tools/showcase.py --check` | 11 例报告和离线说明与仓库文件逐字节相同 |
| 万件板基准 | `python3 -B tools/benchmark.py` | 2 万脚中 100 脚改接，同网引脚对减少 990000、新增 800，反向对称 |
| 官方工程独立对照 | [桌面命令与实测记录](docs/editor.md) | 50 个基础案例与 15 个选料案例通过，编辑器同版差异 0、交叉差异 2 |
| 模型解释与事实核对 | [Codex Skill 的两次独立试验及三次补充复核](docs/agent.md) | 从问题追溯到位号、脚号、端点、UID 和源文件 |

## 从报告到工程复核

| 要查的事 | 从哪里看 |
| --- | --- |
| 哪项改动没做 | 给 `--intent` 传入[五列 CSV](docs/csv.md)或[绑定版本的 JSON](docs/intent.md)。第 13 项里，两版 PCB 完全一样，变更单上的两项换脚仍会列为「未执行」。 |
| 原理图和 PCB 有几十个网名不同 | [第 10 例](docs/sync.md#大批网名不一致时先查哪里)先列出 14 项缺件、空网、端点变化或网名复用，再把其余 23 脚归为 6 组。每组仍须核对网名。 |
| 接口另一端换到了哪里 | [全板查找](docs/explorer.md)可以搜 `J1.3`。用 [`--watch J1`](docs/watch.md) 看整个接口，用 [`--impact`](docs/impact.md) 查网络拆分和合并。 |
| 连接器还对得上外壳开孔吗 | [`--placement J1`](docs/placement.md) 比较指定器件的锚点坐标、角度和所在板面。要靠尺寸图判断能否装下。 |
| BOM 上的型号没变，买的还是同一颗吗 | 查看厂家和供应商料号。第 11 例里，供应商编号变更已批，厂家订货号变更没批。[`--bom`](docs/bom.md) 另列出物料数量变化。 |

### 请同事或 AI 复核某一项

在第 1 例选 U2 换型，点「加入复核单」，写下「换成 TS-06B 后，1 脚和 2 脚分别该接哪条线？」再打开[复核单](docs/brief.md)预览，只导出所选证据、问题、计数和检查范围摘要。分享前留意位号、网名和备注。完整 HTML 内含板数据。

工具不会自动把工程发给模型。把回复贴回页面，能查出漏项、重复和引错原文。**引文对得上，接法仍要查手册。** 下次打开同版报告，可以[恢复复核单或核对记录](docs/brief.md#隔天继续复核)，点「定位 E01」回到这条改动。

### 代码评审和交付

- 在 CI 中使用 [Markdown 摘要](docs/markdown.md)或 [SARIF 2.1.0](docs/sarif.md)。
- 在干净的 Git 工作区运行 `python3 -B tools/package_release.py`，生成[带校验清单的交付包](docs/release.md)。解压后执行 `python3 -B tools/package_release.py --verify .`。GitHub 自带的源码 ZIP 不含这份清单。

## 方法与边界

按持久元件 ID 全局匹配，剩余器件再按位号匹配。相同位号对应不同非空 ID 时提示人工复核。网络改名要求两版名称互不占用、成员完全一致且至少两个共同端点。单端网络改名和仅有多数重叠的候选网络进入待核。改名还应检查外部脚本或线束是否依赖旧名称。

有 n 个端点的非空网络含 n(n−1)/2 个同网引脚对。对两版网络的交集做相同计数，可得到保留关系数，再从两侧总数中扣除。这样无需展开大地网上的千万对组合。随机测试还用逐对枚举双向核实。

[输入和解析范围](docs/formats.md)限定在声明的网络和已解析的器件属性。板图按器件锚点定位，虚线仅示意同网关系。仅对 `--placement` 指定的器件检查位置。实际布线、导通、电气安全、封装兼容性、DRC 与可制造性仍需独立核验。
