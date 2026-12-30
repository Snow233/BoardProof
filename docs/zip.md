# ZIP 工程输入

BoardProof 可以直接读取嘉立创 EDA Pro 的文件夹工程 ZIP。压缩包必须保留工程目录结构，包含且只包含一份 `.eprj3` 索引，以及索引同目录下的 `pcb/<板名>.epcb2`。支持压缩包位于任意子目录、中文路径、Deflate 和未压缩条目。读取只在内存中完成，不会解压或修改源文件。

```sh
python3 -B boardproof.py old.zip new.zip --details
python3 -B boardproof.py old.zip new.zip --before-pcb Main --after-pcb Main
```

多 PCB 工程仍需用 `--before-pcb` 或 `--after-pcb` 指定板名或 UUID。未指定时仅当索引只列出一块 PCB 才能读取。ZIP 中的路径必须是相对 POSIX 路径，不允许点点、反斜杠、绝对路径、链接和特殊文件。会忽略 macOS `__MACOSX` 和 `._` 元数据。压缩包、索引和选中板文件有体积及条目数上限，超限、加密、损坏或缺文件会给出 `ValueError`。

不支持旧版 `.epro` 数据库、散装 `.epcb2`、嵌套压缩包和将多份工程放在同一个 ZIP 的情形。ZIP 输入和目录输入返回相同的 `format`、元件、网络及 PCB 行号，可直接用于比较和离线报告。
