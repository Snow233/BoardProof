# Markdown CI 摘要

`--markdown` 生成适合 GitHub Actions Summary、Pull Request 描述或评审归档的纯文本报告。它不会再次读取工程，内容来自本次比较结果，包含每个案例的结论、变更计数、逐条发现、改版意图结果以及可用的旧版和新版证据行号。

```sh
python3 -B boardproof.py examples/base examples/swap \
  --intent examples/swap-intent.json \
  --markdown build/review.md
cat build/review.md >> "$GITHUB_STEP_SUMMARY"
```

输出不带时间戳，重复执行同一输入会得到相同文本，便于在提交记录中审查差异。输出文件只允许覆盖此前由 BoardProof 生成的 Markdown 摘要，不能覆盖普通手写文件或工程输入。

Markdown 摘要是人工可读的辅助结果。CI 需要机器解析时使用 `--sarif`，需要完整数据时使用 `--json`，需要点选器件和网络时使用 `--html`。
