# 单板静态电气检查

`--lint` 检查一块已经解析的工程或网表，适合在比较两个版本之前先发现新版自身的问题。

```sh
python3 -B boardproof.py examples/broken --lint --details \
  --json build/lint.json --sarif build/lint.sarif \
  --markdown build/lint.md --html build/lint.html
```

打开 `build/lint.html`，选中 C1.1，查看器件坐标、UID 和 `Main.epcb2` 第 75 行。单板只能发现该脚未分配网络。要判断它之前连接什么、J1.5 是否被误接，还需与旧版比较或提供独立清单。

离线报告可按位号、规则、网络或留空理由搜索。待核、提示和已确认分开筛选。点同网引脚会展开相应器件的引脚表。详细面板最多列出 12 个同网引脚，图中最多画出 48 条同网示意线，无坐标或定位器件超过 1800 件时改用位号列表。图中仅展示声明的网络关系。

当前规则只使用网表中可靠存在的信息。

- `unassigned-pin` 报告没有网络名的引脚。它是警告，因为有些器件确实有意保留 NC 引脚。API 调用可以通过 `ignore_unconnected=[("J1", "5")]` 豁免已记录的例外。
- `singleton-net` 报告只有一个逻辑引脚的命名网络。测试点、连接器引出或器件内部节点可能是合理情况，因此它也是警告。同号同网的多个焊盘按一个逻辑引脚计算。
- `shared-nc-net` 提醒复核共用同名 NC 网络的多个逻辑引脚。单独的 `NC`、`N.C.`、`NO_CONNECT` 等标记不报单端警告。两个名为 `NC` 的端点会报警，分别名为 `NC` 和 `nc` 的端点不会合并。请在编辑器中确认是否有意让这些引脚同网，工具无法据此判断实际短路。
- `local-net` 提示一个网络的所有端点都在同一器件上，帮助复核器件内部短接或局部网络。
- 通过命令行加载时，重复位号、重复 UID、缺少引脚等无效输入会先被加载器拒绝，退出 2。用 Python 直接传入未规范化的对象时，扫描器还会报告缺少引脚声明、非法网络和重复声明等问题。

结果中的 `source` 会在加载 EasyEDA Pro PCB 时带出原始文件和记录行号。局部网络及共用 NC 网络会列出涉及的全部引脚 `endpoints` 及对应的焊盘行号。SARIF 定位首行，完整行号在 `properties.lines`。Markdown 适合贴进 CI Summary 或 Pull Request。

命令默认在完成检查后返回 0。JSON 的 `lint.ok` 表示能否通过严格检查，存在错误或警告即为 `false`。加上 `--lint-strict` 时会在写完报告后用退出码 1 表示未通过，信息提示不会阻断构建。静态检查不替代原理图 ERC、PCB DRC 或实际电气验证。

## 备用脚反复报警怎么办

探头线束只用 J1 的前三脚，第四脚必须留空。第一次运行看到空网警告时，先对照线束定义和器件手册。确认留空后，记录位号、脚号、器件 UID 和理由。用同一张清单复查每次改版，能发现原本应该留空的引脚何时被接入网络。

在仓库根目录依次单独运行以下命令。预期退出码为 1、0、1。

```sh
python3 boardproof.py examples/spare.json --lint --lint-strict --details
python3 boardproof.py examples/spare.json --lint --nc examples/spare-nc.csv --lint-strict --details
python3 boardproof.py examples/spare-wired.json --lint --nc examples/spare-nc.csv --lint-strict --details --json build/nc.json --markdown build/nc.md --html build/nc.html
```

1. 第一次显示 `J1.4` 空网和 `UID connector-1`，严格检查要求人工确认。
2. 第二次显示确认依据，清单第 2 行与仍然留空的 J1.4 匹配。
3. 第三次报告 `stale-nc`，指出该脚已接入 `+3V3`。即使电源网上有许多其他引脚，清单失效也会触发警告。此时应对照设计意图复核接线，切勿为了消警直接删除记录。

[示例 CSV](../examples/spare-nc.csv) 使用 UTF-8 编码，允许 BOM，首行固定为下列四个字段。标识按文本原样比较，`04` 与 `4` 不同。每项占一行，含英文逗号的理由需要双引号。空字段、重复引脚、标识中出现通配符或首尾空白都会报出行号并退出 2。

```csv
ref,pin,uid,reason
J1,4,connector-1,探头线束仅使用前三脚，第四脚预留且不得接电源
```

- `--nc` 仅可与 `--lint` 合用，每项只能确认一个明确的空网警告。位号、引脚或 UID 变化，或器件缺失，都会使原记录失效。UID 缺失时不能通过该清单确认。其他告警不会被消除。
- UID 标识器件实例。同一实例即使换了型号也可能沿用 UID，换型后请重新核对引脚定义。清单只适用于对应项目和板，跨工程复用前要核实身份。
- JSON 的 `lint.nc.accepted` 与 `lint.nc.stale` 保留理由、清单行号和可用的 PCB 行号。Markdown 分别显示两类记录。SARIF 只发布仍需复核的发现，清单失效时优先定位 PCB 记录，无相应记录时定位到 CSV。清单和报告可能含内部设计信息，分享前请核查。
