# Markdown CI 摘要

`--markdown` 生成适合 GitHub Actions Summary、Pull Request 描述或评审归档的纯文本报告。它不会再次读取工程，内容来自本次比较结果，包含每个案例的结论、变更计数、逐条发现、改版意图结果以及可用的旧版和新版证据行号。

使用 `--watch` 时，摘要会增加接口追踪表。表中包含观察引脚、两版网名、同网端点的减少和新增，以及两版 PCB 原文行号。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --intent examples/swap-intent.json \
  --markdown build/review.md
cat build/review.md >> "$GITHUB_STEP_SUMMARY"
```

接口追踪可以和 Markdown 一起生成。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --watch J1 --details \
  --markdown build/watch.md
```

输出不带时间戳，重复执行同一输入会得到相同文本，便于在提交记录中审查差异。文末的 HTML 注释记录正文摘要。重跑时若正文被人改过、注释缺失或使用了旧版无标记的文件，工具会拒绝覆盖，请另选路径。摘要只用于防止意外覆盖，不验证签发人。

Markdown 摘要是人工可读的辅助结果。CI 需要机器解析时使用 `--sarif`，需要完整数据时使用 `--json`，需要点选器件和网络时使用 `--html`。接口追踪的 HTML 交互和板图跳转见[单个器件接口追踪](watch.md)。
