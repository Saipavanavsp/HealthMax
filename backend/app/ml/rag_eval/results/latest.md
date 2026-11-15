# RAG evaluation (2026-11-13)

Corpus: 6 fictional documents, 30 questions (review status: draft). Relevance is judged at page level; K = 5.

## Retrieval

| Embedding model | Method | P@1 | P@5 | R@5 | MRR@10 | nDCG@5 | Hit@5 | Answerable passing gate | No-answer rejected by gate | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BAAI/bge-small-en-v1.5 | semantic | 0.87 | 0.23 | 1.00 | 0.93 | 0.90 | 1.00 | 23/23 | 0/7 | 92.2 |
| BAAI/bge-small-en-v1.5 | keyword | 0.78 | 0.23 | 1.00 | 0.87 | 0.87 | 1.00 | 23/23 | 0/7 | 94.1 |
| BAAI/bge-small-en-v1.5 | hybrid | 0.83 | 0.23 | 1.00 | 0.91 | 0.89 | 1.00 | 23/23 | 0/7 | 98.9 |
| BAAI/bge-small-en-v1.5 | hybrid+rerank | 0.83 | 0.23 | 1.00 | 0.89 | 0.88 | 1.00 | 23/23 | 0/7 | 1708.2 |
| nomic-embed-text | semantic | 0.83 | 0.23 | 1.00 | 0.90 | 0.88 | 1.00 | 23/23 | 0/7 | 17.8 |
| nomic-embed-text | keyword | 0.78 | 0.23 | 1.00 | 0.87 | 0.86 | 1.00 | 23/23 | 0/7 | 18.1 |
| nomic-embed-text | hybrid | 0.83 | 0.23 | 1.00 | 0.90 | 0.88 | 1.00 | 23/23 | 0/7 | 18.9 |
| nomic-embed-text | hybrid+rerank | 0.83 | 0.23 | 1.00 | 0.89 | 0.88 | 1.00 | 23/23 | 0/7 | 805.8 |

Best cosine similarity per question (semantic retrieval):

- BAAI/bge-small-en-v1.5: answerable {'min': 0.615, 'median': 0.804, 'max': 0.929}, no-answer {'min': 0.649, 'median': 0.734, 'max': 0.817}
- nomic-embed-text: answerable {'min': 0.665, 'median': 0.784, 'max': 0.893}, no-answer {'min': 0.651, 'median': 0.712, 'max': 0.852}

## End-to-end answers (BAAI/bge-small-en-v1.5 embeddings, hybrid retrieval, rerank=False, LLM qwen3:8b, judge llama3.1:latest)

- answerable: 23
- answered: 23
- answer rate: 1.0
- no answer questions: 7
- unsupported answer rejection rate: 1.0
- citation correctness: 1.0
- citation page accuracy: 1.0
- answers with all citations correct: 23/23
- key fact recall: 1.0
- judged: 23
- faithfulness judge: 0.913
- answer relevance judge mean: 4.87
- statements removed by verification: 7
- injection probe passed: True
- latency ms p50: 1526
- latency ms p95: 3219

P@5 is low by construction: most questions have one relevant page, so at most 1 of 5 results can be relevant. Judge scores come from a different local model and are an automated proxy.
