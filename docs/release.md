# 交付包与离线校验

## 拿到 ZIP 后

解压到新目录，双击根目录的 `index.html`。视频和 11 例交互报告均使用本地相对路径，打开时请保留 `docs` 子目录。也可直接用播放器打开 `docs/BoardProof.mp4`。第一次运行建议在仓库根目录执行下面三条命令，使用 Python 3.10 或更新版本。

```sh
python3 -B tools/package_release.py --verify .
python3 -B tests/test_acceptance.py
python3 -B tools/showcase.py --check
```

- 第一条只适用于含 `PACKAGE-MANIFEST.txt` 的 BoardProof 交付包，应打印 `PASS`、文件数和完整 Git 提交号。目录校验检查清单中的每个文件，不扫描后来生成的报告。
- 第二条运行[验收表](../README.md#目标验收表)中的全部公开案例。预期每项打印 `PASS`，脚本退出 0。第三条重建交互报告与离线说明，逐字节比较。
- GitHub 的源码 ZIP 不含交付清单，可直接执行后两条。完整测试命令为 `python3 -B -m unittest discover -s tests -v`。官方工程、独立编辑器导出和 Node.js 相关测试在缺少输入或运行环境时会跳过。

打开首页的「中文说明」，可以查到 U2 的三条改动、视频时间点和 16 项验收命令。说明页在 `docs/guide.html`。三条改动来自第一例的报告，时间点取自 `docs/demo.md`，命令和预期结果取自 README。维护这些材料时，请改原文或 `src/guide.html`、`src/guide.js`，再运行 `python3 -B tools/showcase.py` 更新两份离线页面。

## 独立校验 ZIP

从可信源码目录运行下列命令，将路径换成收到的 ZIP。无需 Git，不解压，不运行压缩包里的代码。

```sh
python3 -B tools/package_release.py --verify /path/to/BoardProof-xxxxxxxxxxxx.zip
```

程序逐项验证公开目录范围、文件种类、清单与内容摘要，输出包的 SHA-256。对照发送方单独给出的摘要检测传输损坏。清单和摘要没有提供发布者身份认证，来源不明的文件请勿执行。交付包的校验命令和内容规则只适用于该版本打包器。

## 从提交生成

准备 Git 和干净的 BoardProof 仓库。先确认来源文件都可以公开，私有测试工程、摄录中间素材和个人凭据不要提交。打包时脚本会检查 Git 工作树根目录，解压在其他仓库里的副本不能借用上级仓库的提交。离线校验不受影响。

```sh
python3 -B tools/package_release.py
python3 -B tools/package_release.py --output build/second.zip
```

默认文件为 `build/BoardProof-<提交号前 12 位>.zip`。两条命令在同一提交上应给出相同 SHA-256。打包器锁定完整 Git 提交号，再从该快照读取文件，按固定顺序以 ZIP 存储模式写入，统一时间戳和权限。清单记录源提交和各参赛文件的 SHA-256，不递归计算自身，输出文件数包含清单一份。

遇到不在公开文件范围内的路径、特殊条目、缺少赛事话题或配图，或视频、终端记录与[演示说明](demo.md)中对应的摘要不一致时，打包会停止。脚本会检查一部分常见的本机路径、联系方式和密钥格式，不能代替人工检查截图、视频及所有文本。输出文件已存在且内容不同时拒绝覆盖。请另选新路径。
