# 中文译文维护

`zh-CN/*.json` 是 41 个网页版页面的中文翻译源，共 8,363 个文本单元。英文正文仍由 `book/*.md` 和原有 Dart 工具维护；`site/*.html` 与 `site/language-data/*.js` 是可重新生成的输出。

每个文本单元包含 `source`（英文原文）、`translation`（中文译文）和 `placeholders`（原有标签、行内代码、图片或编号）。修改译文时只编辑 `translation`。`§0§` 等占位标记必须各出现一次，并保持原顺序。代码标识符、示例代码、链接目标、图片和章节结构保持原样。`attributes` 保存标题提示与图片替代文本的译文。

```sh
python tool/generate_language_data.py
python tool/check_translation.py
python tool/test_translation.py
```

网页构建完成后，Dart 构建器会调用生成器，从译文源恢复中文 HTML，同时更新中英文切换数据。需要 Python 3.10 或更新版本；可以通过 `PYTHON` 环境变量指定解释器。开发服务器重建页面时执行同样的检查。也可以对已有英文 HTML 手动执行：

```sh
python tool/generate_language_data.py --english-dir <英文页面目录>
```

生成器先验证全部页面再写入输出。英文文本、行内标记、标签或代码示例变化时会报错，提示重新审校相关译文。经审校后，应更新对应的原文记录、占位内容和代码指纹；需要整体重新导入时，可使用明确的导入命令：

```sh
python tool/generate_language_data.py --english-dir <英文页面目录> --chinese-dir <已审校中文页面目录>
```

`source_revision` 记录初始英文版本，`code_sha256` 校验代码示例。普通生成不会从生成后的 HTML 反向覆盖译文源。

术语按 [glossary.csv](glossary.csv) 维护。同一技术概念保持统一译名，多义词结合语境处理：assignment 是赋值，allocation 是内存分配；词素与词法单元区分；文法与语法区分；项目规模中的 scope、论证中的 argument、字符串大小写中的 case 使用对应的普通含义。函数名、类型名与宏名保持英文。

中英文及数字之间使用空格，中文行文使用中文标点，省略号统一为“……”，附录统一采用“附录 I / 附录 II”。技术符号与代码中的标点保持原样。导航的 Previous 为“上一页”，Up 根据目标译为“目录”“首页”或“返回上级”。

本轮审校逐项参考评估并回查英文上下文，重点修复技术概念、条件与否定逻辑、调用和存储的主客体关系及术语漂移。原文中 typing 指输入代码，trie 是 tree 的特例，怪物位于面具下面；这几处保留原文含义。自动检查覆盖源文件和输出一致性、结构与代码保留、常见误译，以及可重新生成性；它不能替代逐句人工审校。
