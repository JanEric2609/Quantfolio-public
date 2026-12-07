"""Shared sampling constants for local llama.cpp LLM calls.

Qwen non-thinking preset: temperature 0.7, top-p 0.8, top-k 20 — per the
Qwen3 technical report's non-thinking sampling guidance (arXiv 2505.09388,
p.13) and Unsloth's Qwen3 serving documentation.

Penalty parameters are deliberately absent (plan D3): the llama-server
process owns ``--presence-penalty 1.5``; sending penalties client-side would
double-apply.
"""

QWEN_SAMPLING: dict[str, float | int] = {"temperature": 0.7, "top_p": 0.8, "top_k": 20}

#: Per-request override for calls that return a label, not prose (headline rating, news tone): greedy
#: decoding and no presence penalty. The server's ``--presence-penalty 1.5`` suits long answers; on a
#: 60-token JSON label it pushes the model off its first choice. The benchmark of 7 Dec 2026 found the same
#: headline rated twice at temperature 0.7 changed materiality 1 time in 5 and direction 1 in 6.
CLASSIFIER_SAMPLING: dict[str, float | int] = {"temperature": 0.0, "top_k": 1, "presence_penalty": 0.0, "seed": 7}
