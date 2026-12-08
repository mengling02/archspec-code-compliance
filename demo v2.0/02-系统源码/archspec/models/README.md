# 语义模型（可选）

本目录存放可选的中文句向量模型。**系统默认不依赖它**：不装模型时用内置
字符 n-gram TF-IDF，零依赖、可离线复现。

## bge-small-zh/

Qdrant/bge-small-zh-v1.5 的 ONNX 量化版，约 95MB。

| 文件 | 说明 |
|---|---|
| model_optimized.onnx | 量化后的 BERT 主干（512 维输出） |
| tokenizer.json / vocab.txt | 分词器词表 |
| config.json | 模型结构配置（4 层、8 头、hidden 512） |

来源：https://hf-mirror.com/Qdrant/bge-small-zh-v1.5

## 启用方式

    from archspec.service import AppService
    svc = AppService(session_factory, db_path=db, semantic_encoder="bge")

首次建索引约 130 秒（722 条条文），向量缓存到 `data/vector-cache/`，
之后启动直接加载缓存约 0.5 秒。

## 效果（现有规范库 722 条、10 个有效问题）

| 编码器 | 向量单路 MRR | BM25 MRR | RRF 融合 MRR |
|---|---|---|---|
| ngram（默认） | 0.618 | 0.539 | 0.608 |
| lexicon（词典增强） | 0.460 | 0.539 | 0.553 |
| bge-small-zh | 0.460 | 0.539 | **0.684** |

换上真语义后 RRF 融合 MRR 提升 0.076，首次明显高于两个单路。
复现：`python scripts/ablation_semantic.py`

## 为什么不做成默认

1. 体积：95MB 模型会显著增加仓库与分发成本。
2. 启动：首次建索引 130 秒，演示场景不可接受。
3. 可复现：他人无模型时系统仍应完整可用。

因此设计为**显式选配**，接口保留、随时可切。
