# 构建脚本

本目录存放答辩材料的生成脚本，供需要修改内容时重跑。

## PPT

    python build_demo_ppt.py

生成「系统演示答辩-建筑规范检索与合规辅助系统.pptx」（17 页）。
脚本由 build_demo_ppt_head.py（helper 函数）+ ppt_part1~6.py（页面内容）
拼接而成；修改内容后需先重新拼接：

    cat build_demo_ppt_head.py ppt_part1.py ppt_part2.py ppt_part3.py ppt_part4.py ppt_part5.py ppt_part6.py > build_demo_ppt.py

## Word

    python _make_docs.py

把四份 Markdown 文档转成 docx（需求分析 / 系统设计 / 实现与测试 / 用户手册）。

## 注意

- 生成 PPT 需要 python-pptx；转换 Word 需要 python-docx。
- PPT 的 PDF 版本通过 office 转换工具生成，不在此脚本内。
