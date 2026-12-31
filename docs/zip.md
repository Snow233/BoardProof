# ZIP 工程输入

BoardProof 可以直接读取嘉立创 EDA Pro 的文件夹工程 ZIP。压缩包必须保留工程目录结构，包含且只包含一份 `.eprj3` 索引，以及索引同目录下的 `pcb/<板名>.epcb2`。支持压缩包位于任意子目录、中文路径、Deflate 和未压缩条目。读取只在内存中完成，不会解压或修改源文件。

```sh
python3 -B boardproof.py old.zip new.zip --details
python3 -B boardproof.py old.zip new.zip --before-pcb Main --after-pcb Main
```

## 先列出板名，再选板

运行下列命令可生成一个含两套 PCB 的最小示例。重复运行会核实已有内容，遇到其他同名文件则停止。此例用于复现选板、换型和同网端点变化，不能用于生产。

```sh
python3 -B examples/generate.py --multiboard build/two-boards.zip
python3 -B boardproof.py build/two-boards.zip --list-pcbs
python3 -B boardproof.py build/two-boards.zip build/two-boards.zip \
  --before-pcb 原型板 --after-pcb 试制板 --watch J1 --strict --details
```

第二条命令应列出原型板和试制板的名称及 UUID，仅检查索引。第三条命令应退出 1。U2.1 从 SDA 改到 SCL，型号由 TS-06A 换成 TS-06B。报告标题带板名，两侧证据分别指向 `原型板.epcb2` 和 `试制板.epcb2`。交换两个选板参数可复查方向。

在[工作台](workbench.md)的「改版前」和「改版后」都选该 ZIP，再分别选择原型板和试制板。也可以在图板核对中用 `examples/schematic.net` 配这份 ZIP，选原型板应有 37 脚一致，改选试制板则有 2 脚不同。

`--list-pcbs` 也支持目录和 `.eprj3`。多 PCB 工程需用 `--before-pcb` 或 `--after-pcb` 指定板名或 UUID。未指定时仅当索引只列出一块 PCB 才能读取。若某块板名恰好是另一块板的 UUID，请采用列表中给出的唯一选板参数。两种标识都冲突时应先检查工程。能列出板名只证明索引可读，实际审查还会检查选中板的文件、文档 UUID 和引脚。

## 支持范围

ZIP 中的路径必须是相对 POSIX 路径，不允许点点、反斜杠、绝对路径、链接和特殊文件。会忽略 macOS `__MACOSX` 和 `._` 元数据。命令行接受最大 512 MiB ZIP、10,000 个条目，索引和所选 PCB 解压后分别不超过 8 和 256 MiB。工作台另限总输入 128 MiB。超限、加密、损坏或缺文件会给出错误。

不支持旧版 `.epro` 数据库、散装 `.epcb2`、嵌套压缩包和将多份工程放在同一个 ZIP 的情形。ZIP 输入和目录输入返回相同的 `format`、元件、网络及 PCB 行号，可直接用于比较和离线报告。
