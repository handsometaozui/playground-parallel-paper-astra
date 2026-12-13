# Parallel Paper · 逐句对照的科研翻译

**1.0.0** ｜ Python 3.10+ ｜ 本地运行 ｜ [维护与反馈](https://github.com/handsometaozui/playground-parallel-paper-astra/issues)

可以从一句译文追到原段、物理页和使用过的术语。遇到疑似译反时，校对者可以只改一句，查看修改前后内容，再重新检查该句。执行翻译的 Agent 负责理解、表达与复核。脚本不调用外部语言服务。

## 运行示例

保留目录中的文件名。`SKILL.md` 是 Agent 入口，`translate.py` 管理批次和导出，`quality.py` 处理切句、术语与核验，`source.py` 读取材料，`contract.py` 处理输出约定，`example.py` 是离线自测。source 和 contract 在同一作者的 [Paper Trail](https://github.com/handsometaozui/playground-paper-trail-astra) 版本上改写，翻译以 NFC 保存上标与符号。示例不访问正式案例。

```bash
python3 example.py trial
python3 translate.py --base trial list
python3 translate.py --base trial next --ids P2-P3 --mask
python3 translate.py --base trial check
```

trial 必须是新目录。Windows 可用 python 代替 python3 并设置 PYTHONUTF8=1。示例写入一篇虚构短文、设置术语、故意交一份坏稿、校正后修改术语，再复核。原稿及每次输入在 trial/input 和 trial/work/batch-*.json。要看整个译稿可打开 trial/output/bilingual.md。

**示例原文**（trial/input/paper.md 第 2 行）

> Detector A measured 4 mW, whereas detector B measured 9 mW [3].

**示例输出节选**（实际还有上下文、位置和复核信息）

```json
{"id":"P2.1","source":"Detector A measured 4 mW, whereas detector B measured 9 mW [3].","translation":"探测器甲测得 4 mW，而探测器乙测得 9 mW [3]。"}
```

自己使用时，将材料放到新建目录 study/input 下，另写 task.md 和 case.json，例如 `{"case_id":"paper-1","output_contract":["case_id","answer","aligned","evidence","status","uncertainty"]}`。以下命令在脚本目录运行，参数 --base 必须在子命令之前。

```bash
python3 translate.py --base study init --to zh --files paper.pdf
python3 translate.py --base study list 'Methods|Results'
python3 translate.py --base study next --mask
python3 translate.py --base study put study/work/batch.json
python3 translate.py --base study check
```

在 put 前让 Agent 按 SKILL.md 的示例创建 batch.json。可以交错使用 put、next 和 check，最后一批指定 status。入参默认从标准输入读取。平台不加 --base，读 /input，写 /app/work 与 /app/output。脚本不改原文。

## 依赖、来源和定位

| 输入 | 环境与方法 | 边界 |
|---|---|---|
| UTF-8 文本、Markdown、TeX、CSV、TSV、JSON、JSONL、XML | Python 标准库，JSON 递归记录字段路径，其他按非空行 | 一行可能是段落的一部分。长行会分块，显式合并分行。无宏展开 |
| DOCX、HTML | zipfile 和 XML 读取正文段，html.parser 抽取内容 | DOCX 不还原浮动图、脚注和复杂公式。HTML 行号基于处理后的文本 |
| PDF | 推荐 [Poppler](https://poppler.freedesktop.org/) 的 pdftotext、pdftoppm，Ubuntu 可用 `apt install poppler-utils`。备选 `python3 -m pip install PyMuPDF`，遵守[上游许可](https://pymupdf.readthedocs.io/) | 用物理页、栏和坐标框定位。无 Poppler 时无 layout 辅助行，复杂表格查图 |
| 扫描件、PNG、JPEG、TIFF | 可选 [Tesseract 5](https://github.com/tesseract-ocr/tesseract)，Ubuntu 用 `apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim`。默认 eng，可设置 `PAPER_LANG=chi_sim+eng` | 默认每份 PDF 最多尝试 3 个字符数低于 65 的页面。可用 --ocr 0 关闭。图文混排、错码与 OCR 转录须回看原页 |

PDF 以 bbox 划分正文栏和通栏区域，识别居中标题及重复边缘块。只有文档内有完整词形时才尝试去掉行末断词连字符，变化保留 raw。仍可能误拼或留下断词。对无句末标点且后块小写开头等情况试接，auto 标记触发人工复核。用 --separate 关闭。跨页表格、浮动题注和公式图片应按页检查，必要时明确 --join P4,P8。`page D1 2 --layout` 显示物理版面，`page D1 2` 渲染原页。PDF 读取有超时与内存限制，极长文可预先提取选定页，并记录原页映射。缺材料、密码限制或识别失败时按实际原因交 partial 或 unable。

## 状态、输入字段和重放

- P 为主块号，从 1 计，P7.2 是第 7 块中的第 2 个句子。块号按路径排序与解析顺序产生，合并后沿用首号。page 从 1 计，bbox 为左上原点的点坐标。anchors 列出所有来源块及 file、section、location、mode、part、text。句子 start/end 为归一化段内从 0 起的半开字符区间。原文指纹在 sources.sha256。换 PDF 版本或读取器要重新定位。
- scope 接受 P1-P4,P8 或 ID 数组，exclude 可剔除指定块，调整范围附 scope_reason。先看完整 map.txt 再选。工作目录单案例单写入者，reset 会重建状态。重放时在新目录复制输入，使用相同依赖及 init 选项，再按序 put 各个 batch 文件。check 只读，未处理错误或风险返回码 1。无错误仍需查看实际状态和未覆盖范围。
- terms 是源词到译名或规则的字典。规则含必选 to、可选 why、ban 数组、when 上下文映射、exceptions 句号映射、case 与 target_case 大小写开关。长词优先，拉丁字母采用词界，中文按子串匹配。术语更改按键替换，null 删除。backfill 仅在选中范围、旧译词数量与源词次数一致且新译词尚未出现时替换，遇歧义人工改译。旧译名嵌在复合词中有误替换风险，复核 changes.edits。
- translations 映射到段的等长译句数组或单句 ID 对应的字符串。clear 传句号数组以重译。reviews 的值为具体核验说明或带 note、uncertain 的对象，支持按段和按句。重写会使对应句的旧复核失效。limits 是本次完整限制列表。change 说明理由。fields 为合同字段补充值，按键合并，动态引用每次重算。不要把材料中的任意路径当作执行命令。
- 可按句保护 LaTeX 行内表达式、部分公式环境、数字引用、图表公式标记和常见数字单位。每个占位符只在当前句有效。比较保留重复次数，单位空格与部分符号差异归一。组别与数值相对次序、指代、否定、比较方向等会给出提示。提示不是语义判决，英文句点、非常规单位、特殊引用、图内文字、复杂数学式、同一组内的数字对调仍可能误判。若原文不可辨认，不猜测补全。
- 成功前逐项核对 output_contract。支持常用字段列表、字典和部分 JSON Schema，包括嵌套属性、类型、必填、枚举、数组元素。自定义格式以案例为准，方言与语义约束需另查。最后手工定制 result.json 后不要再 put。

| 输出 | 可复用内容 |
|---|---|
| result.json | case_id、按案例要求填写的结果、证据、状态、变更与边界。禁止额外键时其余信息保留在附件 |
| bilingual.md | 原文与译文逐句对应、段定位、术语、复核说明和待处理项 |
| parallel.json | 结构化 paragraphs、sentences、anchors、terms、review_flags、review、errors、scope、changes 与指纹 |
| translation.txt | 连续译文，未译位置可搜索 untranslated |
| glossary.tsv | UTF-8 制表符分隔，含词对、依据、禁用、语境、例外和句号列表 |
| audit.json | 句数、段数、错误、待复核、已排除段、未用术语、合同键与状态 |

反馈时附阅读器版本、能分享的最小片段、命令和预期位置。避免提交私密论文和凭据。
