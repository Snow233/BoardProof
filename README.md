# BoardProof · 嘉立创 EDA 板级改版审查

**BoardProof 帮硬件工程师在打样前找出 PCB 上漏改和多改的地方。** 放入嘉立创 EDA 专业版的两版工程或 PCB，再附上变更单，即可逐项核对预期和实际改动。还可以对照原理图网表检查 PCB，或单独检查一块板的预留脚。

例如，变更单只批准了传感器 U2 的数据脚和时钟脚互换。两项都改对了，报告仍提示「清单不符」。点「计划外 · 型号变化」，就能查到两版 PCB 第 39 行，型号从 TS-06A 换成了 TS-06B。

检查在本机完成，无需联网或调用模型。需要同事或 AI 协助时，可单独选取证据和问题，导出复核单，再检查回复是否漏项或引错原文。

**[观看或下载 2 分 48 秒操作实录](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4)** · [视频章节与复现](docs/demo.md) · [目标验收表](#目标验收表) · [桌面版实测](docs/editor.md) · [AI 复核示例](docs/agent.md)

#嘉立创EDA AI生态热身赛

## 先试一个案例

看视频和试用 11 个交互案例都无需安装 Python、EDA 或模型。

- **看完整演示**。在 GitHub 仓库首页选 `Code → Download ZIP`。解压后双击根目录的 [index.html](index.html)，保留同级 `docs` 文件夹。点「查看两版差异」进入第一例。
- **只下载交互报告**。GitHub 的 [docs/BoardProof.html](docs/BoardProof.html) 文件页会显示源码。点文件右上方的向下箭头 `Download raw file`，再双击下载的 `BoardProof.html`。
- **检查自己的设计**。按[安装和首次运行](#安装和首次运行)启动本地工作台。离线案例只展示示例数据。

打开第一例后，沿着清单找到计划外的改动。

1. 先看 U2 的新旧型号和 PCB 第 39 行。点 U2.1，核对变更单第 2 行与 PCB 第 33 行。
2. 切换改版前后，查看同网器件。点「加入复核单」，可为所选证据附上要查的问题。
3. 点「下一例」看原理图和 PCB 的差异。展开「复现命令」查看输入、命令和预期退出码。

![离线报告中两项换脚已匹配，U2 型号变化在第 39 行](docs/walkthrough.jpg)

## 安装和首次运行

准备 Python 3.10 或更新版本。运行 `python3 --version` 确认版本。核心工具只用标准库。Windows 可将下方 `python3` 换为 `py -3 -X utf8`。使用 Git 的读者可执行前两行获取源码，已解压仓库的读者直接在含 `boardproof.py` 的目录执行后两行。

```sh
git clone https://github.com/Snow233/BoardProof.git
cd BoardProof
python3 -B tests/test_acceptance.py
python3 -B tools/workbench.py
```

验收脚本打印 16 行 `PASS` 后退出 0。工作台会打印本机地址。复制到浏览器，点「试用换型示例」再点「生成审查报告」。预期显示「退出 1 · 清单不符」。可保存 HTML、JSON、Markdown 和 SARIF。用完在终端按 Ctrl+C 关闭。详见[工作台操作与异常恢复](docs/workbench.md)。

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
| 离线演示可复现 | `python3 -B tools/showcase.py --check` | 11 例报告与仓库文件逐字节相同 |
| 万件板基准 | `python3 -B tools/benchmark.py` | 2 万脚中 100 脚改接，同网引脚对减少 990000、新增 800，反向对称 |
| 官方工程独立对照 | [桌面命令与实测记录](docs/editor.md) | 50 个基础案例与 15 个选料案例通过，编辑器同版差异 0、交叉差异 2 |
| 模型解释与事实核对 | [Codex Skill 的两次独立试验及三次补充复核](docs/agent.md) | 从问题追溯到位号、脚号、端点、UID 和源文件 |

## 从报告到工程复核

- **核对计划**。`--intent` 支持[绑定解析摘要的 JSON](docs/intent.md)和[五列 CSV 审批表](docs/csv.md)。计划外改动和未执行计划分别列出。第 13 项展示计划值与实际值的区别。
- **从大批网名差异中找到接线线索**。图板核对会把缺件、空网、同网端点变化和网名复用排在前面。[第十例](docs/sync.md#大批网名不一致时先查哪里)从 37 条差异中先看 14 项，再核对 6 组端点相同的网络。每个差异仍会阻止通过。
- **追一条线**。在[全板查找](docs/explorer.md)里搜 `J1.3`，查看两侧的同网端点。用 [`--watch J1`](docs/watch.md) 跟踪旧版接口，用 [`--impact`](docs/impact.md) 检查网络拆分、合并与影响范围。
- **检查结构关键件**。在两版比较时加 [`--placement J1`](docs/placement.md)。按旧版位号指定需要保持位置的连接器、按键或其他带脚元件。报告标出两侧的锚点坐标、角度、板面与毫米位移。
- **核对物料**。两版显示名称相同也会核对厂家料号、供应商料号和 BOM 收录标记。[`--bom`](docs/bom.md) 按器件和物料组汇总变化。旧审批表绑定了摘要时，先确认新解析出的选料字段。
- **发起复核**。点「加入复核单」，附上问题，预览[只含所选证据与整体计数的 Markdown](docs/brief.md)。贴回同事或 AI 的答复，可以检查漏项、重复和引文是否与本次证据一致。建议的正确性仍需人工判断。工具不会主动把设计交给模型，分享前请检查保密范围，HTML 内嵌完整的已解析板数据。
- **继续上次的审查**。在同版报告中[恢复已保存的复核单或回复](docs/brief.md#隔天继续复核)。导入时会从当前报告重新匹配证据，点击「定位 E01」可回到原始变更。
- **接入代码评审**。可把 [Markdown 摘要](docs/markdown.md)和 [SARIF 2.1.0](docs/sarif.md)接入 CI。
- **交付与校验**。`python3 -B tools/package_release.py` 从干净的 Git 提交生成[可重复生成的公开交付包](docs/release.md)。交付 ZIP 解压后可用 `python3 -B tools/package_release.py --verify .` 核对清单。GitHub 自带的源码 ZIP 不含清单。

## 方法与边界

按持久元件 ID 全局匹配，剩余器件再按位号匹配。相同位号对应不同非空 ID 时提示人工复核。网络改名要求两版名称互不占用、成员完全一致且至少两个共同端点。单端网络改名和仅有多数重叠的候选网络进入待核。改名还应检查外部脚本或线束是否依赖旧名称。

有 n 个端点的非空网络含 n(n−1)/2 个同网引脚对。对两版网络的交集做相同计数，可得到保留关系数，再从两侧总数中扣除。这样无需展开大地网上的千万对组合。随机测试还用逐对枚举双向核实。

[输入和解析范围](docs/formats.md)限定在声明的网络和已解析的器件属性。板图按器件锚点定位，虚线仅示意同网关系。仅对 `--placement` 指定的器件检查位置。实际布线、导通、电气安全、封装兼容性、DRC 与可制造性仍需独立核验。
