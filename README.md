<<<<<<< HEAD
# 论文阅读助手（read_paper）

面向 **Windows** 的桌面应用：使用 **OpenAI 兼容接口** 调用多个大模型，对 **PDF 论文** 做并行分析与总结，或对 **Office/纯文本类文档** 做多模型校对与修订批注。

界面基于 **CustomTkinter**，配置与账户数据保存在本机用户目录。

**源码仓库**：[github.com/maxin-nk/Read_paper_or_Check_word](https://github.com/maxin-nk/Read_paper_or_Check_word)

## 功能概览

| 任务类型 | 说明 |
|----------|------|
| **论文阅读** | 从 PDF 抽取正文 → 多个模型并行流式分析 → 指定模型流式生成总结；支持分析侧重（全面 / 方法 / 实验 / 文献矩阵等）。 |
| **文档校对** | 从支持的文档抽取正文 → 多模型并行校对 → 汇总模型输出校对意见与结构化修订；左侧原文与批注联动，可接受/拒绝修订并 **导出已修订文档**（保留版式依赖本机 Word）。 |

其他能力包括：**术语表**（参与提示词拼接）、**本地多用户登录**（管理员可管理用户）、流式输出时合并刷新以降低界面卡顿。

## 环境要求

- **操作系统**：Windows 10/11（主要开发与测试环境）
- **Python**：建议 3.10+
- **文档校对导出 `.doc` / `.wps` / `.rtf` 等**：本机安装 **Microsoft Word**（通过 `pywin32` COM 调用）

## 安装

```bash
cd read_paper
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

说明：

- PDF 解析依赖 **PyMuPDF**（包名 `pymupdf`）。若曾误装 PyPI 上名为 `fitz` 的无关包，请先：`pip uninstall fitz -y`，再安装 `pymupdf`。
- 可选：在项目根目录放置 `.env`，供 `python-dotenv` 加载环境变量（若代码中有使用）。

## 运行

```bash
python main.py
```

首次运行会弹出**登录窗口**。若无用户数据，会自动创建默认管理员：

- 用户名：`admin`
- 密码：`admin123`

登录成功后进入主界面。请在 **「API 设置」** 中为参与并行与总结的模型填写 **API Key**、**Base URL**、**模型名**（与厂商 OpenAI 兼容文档一致）。

## 配置存储位置

| 内容 | 路径（示例） |
|------|----------------|
| 应用配置（模型列表、并行勾选、总结模型、字数上限等） | `%LOCALAPPDATA%\PaperReaderApp\config.json` |
| 用户与密码哈希 | `%LOCALAPPDATA%\PaperReaderApp\users.json` |

## 项目结构（核心）

```
read_paper/
├── main.py              # 入口：加载 .env 后启动 GUI
├── requirements.txt
├── src/
│   ├── gui_app.py       # 主窗口与任务流程
│   ├── pipeline.py      # PDF/文档 编排：并行与总结
│   ├── llm_clients.py   # 流式 Chat Completions
│   ├── config.py        # 配置读写
│   ├── pdf_extract.py   # PDF 正文抽取
│   ├── proofread_extract.py  # 校对用多格式抽取
│   ├── markdown_view.py # 分析/总结区 Markdown 展示
│   └── ...
└── paper-burner/        # 仓库内其他前端/Worker 相关资源（与 Python 桌面主程序独立）
```

## 依赖摘要

- `customtkinter`：界面  
- `openai`：OpenAI 兼容客户端  
- `pymupdf`、`pdfplumber`：PDF 处理  
- `python-docx`、`striprtf`、`olefile` 等：文档正文抽取  
- `pywin32`：Windows 下 Word COM（校对导出等）

## 常见问题

- **401 / API Key 无效**：检查对应模型的 Key、Base URL 是否与服务商文档一致，勿混入多余空格或引号。  
- **未勾选并行模型或缺少 Key**：需在设置中勾选「参与并行分析」并填写有效 Key。  
- **总结模型**：需单独指定「用作最终总结」的模型并填写 Key。  
- **长文档**：可在配置中调整 `max_paper_chars` 等上限（仍可能受模型上下文限制）。

## 许可证

本项目采用 [MIT License](LICENSE)（见仓库根目录 `LICENSE`）。
=======
# Read_paper_or_Check_word
读论文或校验文章
>>>>>>> e6ce8ae47fee4ec952c6128863a6108e562cebe0
