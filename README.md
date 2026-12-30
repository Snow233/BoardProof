# BoardProof · 板级改版审查与变更清单核验

改版单只批准了交换传感器的两根总线引脚。新版 PCB 确实交换了这两根线，还换了传感器型号。评审人如何在一大批重排的位号和网名中找出这条漏写的变化？

BoardProof 读取嘉立创 EDA 专业版的两个文件夹工程，按器件和引脚核对网络归属，把改名、改接和物料变化分开。可用一份独立的变更清单检查计划外改动和遗漏。每条引脚证据都能回到对应版本的 PCB 文件行号。

**[观看或下载演示视频](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.mp4)** · 中文字幕，静音。[视频简介、章节和原始终端记录](docs/demo.md) · [目标验收表](#目标验收表) · [桌面版实测](docs/editor.md)

**无需安装即可试用。** [下载八个交互案例](https://raw.githubusercontent.com/Snow233/BoardProof/main/docs/BoardProof.html)，或在解压后的仓库双击 [docs/BoardProof.html](docs/BoardProof.html)。从「只批准了换脚」开始，点 U2.1 查看同网端点，再点「下一例」核对图纸和 PCB。每例的「复现命令」会显示生成方法与预期退出码。无需登录、联网或安装 EDA。

![实际离线报告中两项换脚已匹配，U2 型号变化为计划外，第 39 行可核实](docs/walkthrough.jpg)

## 安装和首次运行

安装 Python 3.10 或更新版本，运行 `python3 --version` 核对版本。核心工具只用标准库，无需安装依赖、登录或配置模型。Windows 可把 `python3` 换成 `py -3 -X utf8`。下载仓库 ZIP 后解压，在含 `boardproof.py` 的目录执行下面最后两行。已安装 Git 也可以直接运行整段。

```sh
git clone https://github.com/Snow233/BoardProof.git
cd BoardProof
python3 -B tests/test_acceptance.py
python3 -B boardproof.py --demo --html build/demo.html --json build/demo.json
python3 -B tools/workbench.py
```

验收脚本在临时目录调用命令行，逐项核对退出码、具体变更、同网关系、原理图核对、预留脚清单、全板影响及 HTML 与 JSON 的一致性。看到 12 行 `PASS` 且脚本退出 0 表示通过。第 6 例选错板时，脚本要求有明确提示且不能生成报告。工作台命令会打印一个只监听本机的地址，详见[本地文件工作台](docs/workbench.md)。

本地双击 `build/demo.html`。从右上角切换三个案例，点选 U2.1，切换改版前后，查看同网端点、互换脚及原文行号。点板图上的任意器件查看它的引脚。板图按中心坐标定位，虚线表示声明的同网关系。无坐标时改为按位号查看。

还可以在[全板查找](docs/explorer.md)里搜 `J1.3`。这个接口脚自身没改，点开后能看到同网的传感器脚从 U2.1 换成了 U2.2。所有引脚均可往下追踪，大网支持分页筛选。

需要请同事或 AI 看其中几项时，在详情里点「加入复核单」。可逐条附问题、预览并保存一份[只含选中证据和整体计数的 Markdown](docs/brief.md)。页面不会主动发送数据。

接口追踪的交互报告可以这样复现。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --watch J1 --details \
  --markdown build/watch.md \
  --html build/watch.html
```

打开 `build/watch.html` 后点击 `J1.3` 或 `J1.4`，可查看两版移除和新增的同网端点，并切换改版前后的板图。接口追踪同时出现在 `build/watch.md`，其中包含两版 PCB 原文行号。

要复现上图的清单核验，运行以下命令。退出码 **1** 是预期结果。打开 `build/intent.html`，点击“计划外 U2”定位型号变化。

```sh
python3 -B boardproof.py examples/base examples/swap --details --intent examples/swap-intent.json --html build/intent.html --json build/intent.json
```

要生成与当前 Git 提交对应的公开交付包，先保持工作区干净，再运行 `python3 -B tools/package_release.py`。脚本只从 `HEAD` 打包公开文件，输出带短提交号的 ZIP，并打印 SHA-256。包内包含源码、中文说明、示例、测试、离线 HTML 和演示视频，不包含本机工程或 `.private/`。

### 只有一块板，如何复核预留脚

探头线束只用前三脚，第四脚必须留空。用下一条命令检查单板，预期退出 **1**。打开 `build/nc.html`，在 “J1.4” 下方对照清单的留空理由与当前的 `+3V3` 网络，点 “U1.3” 查看传感器上的其他引脚。把输入换为 `examples/spare.json` 重跑，预期退出 **0**，在“已确认”中仍能看到这条记录。

```sh
python3 -B boardproof.py examples/spare-wired.json --lint --nc examples/spare-nc.csv --lint-strict --html build/nc.html
```

## 目标验收表

以下命令均在仓库根目录独立执行。前六行对应[一键验收脚本](tests/test_acceptance.py)。逐项运行时请核对各行列出的退出码。用 `--details` 可在终端直接查看位号、网络、型号和可追溯的 PCB 行号，省略时只显示汇总。原始端点见[示例工程说明](examples/README.md)。

| 验收任务 | 可执行命令 | 预期结果 |
| --- | --- | --- |
| 无变化对照 | `python3 boardproof.py examples/base examples/base --strict` | 退出 0，没有差异 |
| 只改名称 | `python3 boardproof.py examples/base examples/rename --strict --details` | 退出 0，8 个网络、1 个位号改名，同网引脚对增减均为 0 |
| 换脚及换型 | `python3 boardproof.py examples/base examples/swap --strict --details` | 退出 1，U2.1 与 U2.2 对调，另列型号变化和位号变化，同网引脚对减少、新增各 6 |
| 计划外物料 | `python3 boardproof.py examples/base examples/swap --intent examples/swap-intent.json --details` | 退出 1，2 项匹配，1 项计划外，0 遗漏 |
| 空网与误接电源 | `python3 boardproof.py examples/base examples/broken --strict --details` | 退出 1，C1.1 失去 +3V3，J1.5 从 ALERT 改接 +3V3，同网引脚对减少 12、新增 9 |
| 选错板 | `python3 boardproof.py examples/base examples/swap --after-pcb Wrong` | 退出 2，提示可选板名 Main，停止判定 |
| 连接器接口追踪 | `python3 -B boardproof.py examples/base examples/swap --watch J1 --details --markdown build/watch.md --html build/watch.html` | 退出 0，报告列出 J1.3 与 J1.4 的移除、新增端点及两版 PCB 行号，HTML 可切换改版前后板图 |
| 原理图与 PCB 一致 | `python3 -B boardproof.py --sync examples/schematic.net examples/base` | 退出 0，11 个位号、37 脚一致 |
| PCB 漏接与误接 | `python3 -B boardproof.py --sync examples/schematic.net examples/broken --details --html build/sync.html` | 退出 1，35 脚一致，C1.1 为空网，J1.5 接入电源 |
| 备用脚按约定留空 | `python3 boardproof.py examples/spare.json --lint --nc examples/spare-nc.csv --lint-strict --details` | 退出 0，确认 J1.4 留空，显示线束要求 |
| 备用脚误接电源 | `python3 boardproof.py examples/spare-wired.json --lint --nc examples/spare-nc.csv --lint-strict --details` | 退出 1，清单第 2 行失效，J1.4 已接入 +3V3 |
| 多板、冲突记录、空网与缺脚等边界 | `python3 -B -m unittest discover -s tests -v` | 必测全部通过。未放置官方工程或桌面导出时跳过相应可选测试 |
| 示例可复现 | `python3 examples/generate.py --check` | 四份文件夹工程与生成器结果一致 |
| 离线交互演示可复现 | `python3 -B tools/showcase.py --check` | 八例结果和界面与仓库内的单文件演示逐字节一致 |
| 万件板性能与正确性 | `python3 -B tools/benchmark.py` | 2 万脚中 100 脚改接，减少 990000 对、新增 800 对，反向对称 |
| 官方样例与编辑器读数 | [桌面实测命令和验收记录](docs/editor.md) | 文件读取器 50 个案例通过，编辑器同版差异 0、交叉差异 2 |
| 模型解释与事实核对 | [Codex Skill 的五次独立试验](docs/agent.md) | 覆盖换脚、误接电源、预留脚清单、接口对端变化和 UID 失效，结论均回到结构化证据 |

选错板时先查提示中的可选板名。将上例的 `Wrong` 改成 `Main` 再运行，工具会输出换脚与换型的汇总。若要据此拦截待核项，需加 `--strict`。

## 用自己的工程

```sh
python3 boardproof.py old/project.eprj3 new/project.eprj3 --before-pcb Main --after-pcb Main --strict --details --html build/review.html --json build/review.json
```

- 单板可省略两个选板参数。支持工程目录、索引、单个 `.epcb2`、嘉立创原理图 JSON 网表及规范化网表。详见[输入与验证边界](docs/formats.md)。
- 也支持保留目录结构的 `.zip` 工程包，不会解压到磁盘。详见[ZIP 工程输入](docs/zip.md)。
- 默认成功生成结果返回 0。使用 `--strict` 时，有待核项返回 1。使用 `--intent` 时，清单不符也返回 1。二者同时启用时任一触发即返回 1。输入或输出异常返回 2，此时不要沿用旧报告。详见[改版意图](docs/intent.md)。
- `--intent` 也接受五列 CSV 审批表，先按旧板逐项模拟，再核对新版结果。详见[CSV 审批表](docs/csv.md)。[接口追踪](docs/watch.md)可把 `--watch J1` 的同网端点增删写入 JSON、Markdown 与 HTML。
- 原理图改完后，用 `--sync` 按位号、脚号核对 [原理图网表与 PCB](docs/sync.md)，无需两边的器件 ID 相同。此命令只读，分歧时退出 1。
- 已安装桌面专业版时，用 `python3 boardproof.py --sync "$PROJECT" --eda "$EDA" --html build/live.html` 可以[直接核对同一工程的原理图与 PCB](docs/sync.md#用桌面版直接核对一个工程)。只打开独立副本，须使用可信客户端和可信工程。
- `--impact` 可从全板视角汇总网络改名、改接、拆分、合并和端点增删，优先标出高扇出及疑似电源网络。详见[全板网络影响摘要](docs/impact.md)。
- `--sarif build/review.sarif` 可输出 SARIF 2.1.0，接入 CI 或代码扫描平台，把每条变更定位到 PCB 原始行号。详见[SARIF CI 报告](docs/sarif.md)。
- `--markdown build/review.md` 可输出适合 GitHub Actions Summary 或 Pull Request 的 Markdown 摘要，包含逐条变更和 PCB 证据行号。详见[Markdown CI 摘要](docs/markdown.md)。
- `--bom` 可汇总型号、参数和封装的物料影响，区分同一器件替换与整件增删，并列出物料组数量变化。详见[BOM 影响摘要](docs/bom.md)。
- 只有一份工程时，用 `--lint` 检查空网引脚、单端网络及多个引脚共用的同名 NC 网络。`--nc` 按位号、脚号和器件 UID 核对预留脚清单，原本应留空的脚被接线时会报警。`--lint-strict` 会在错误或警告时返回 1。详见[单板检查与备用脚复核](docs/lint.md)。
- 本地脚本不会上传工程。HTML 嵌入所选板的解析数据，其他报告也含设计信息及清单内容，请把输出放到工程目录之外。分享前请核查保密要求。若使用可选模型复核，请先确认数据可交给相应模型宿主。

## 方法与边界

先按持久元件 ID 全局匹配，剩余器件再用位号。相同位号对应不同非空 ID 时提示人工核对。网络改名的判定要求两版网名互不占用、成员一致且至少两个共同端点。单端网络改名、仅有多数重叠的候选网络进入待核。位号或网络名可能关联外部脚本和接口，改名后仍应检查这些引用。

含 n 个引脚的非空网有 n(n−1)/2 个同网引脚对。对旧网与新网的每个交集做相同计数，就得到保留下来的关系数。分别从两侧总数中扣除它，可算出减少和新增的关系，无需显式生成大地网上的千万对组合。随机测试还用逐对枚举做双向对照。

只比较声明的网络和已解析的器件属性。新增、删除整件时按器件计入待核，同网引脚对仍计入总数。器件摆放变化不单独报警。板图不还原实际走线。实际导通、电气安全、封装兼容性和可制造性需要独立核验。

#嘉立创EDA AI生态热身赛
