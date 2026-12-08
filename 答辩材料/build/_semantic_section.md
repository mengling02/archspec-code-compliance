### 3.0.1 语义编码器消融（BGE 真模型）

scripts/ablation_semantic.py 只在现有规范库（722 条、10 个有效问题）上跑三组编码器对照：

| 编码器 | 向量单路 MRR | BM25 MRR | RRF 融合 MRR |
|---|---|---|---|
| ngram（基线） | 0.618 | 0.539 | 0.608 |
| lexicon（词典增强代理） | 0.460 | 0.539 | 0.553 |
| bge-small-zh（ONNX 真模型） | 0.460 | 0.539 | 0.684 |

关键结论：换上 BGE 真语义后，RRF 融合 MRR 从 0.608 提升到 0.684（+0.076），首次明显高于两个单路。这验证了设计主张——真语义补上了 BM25 补不了的那一路，融合才真正发挥价值。

工程权衡：BGE 建索引约 65 秒，因此默认仍用零依赖的 n-gram 保证他人可复现；真模型通过 AppService(semantic_encoder="bge") 显式启用，向量缓存到 data/vector-cache/，首次建完后续启动直接加载。模型文件 models/bge-small-zh/ 随项目自包含（95MB，Qdrant/bge-small-zh-v1.5 的 ONNX 量化版）。

