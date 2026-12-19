"""DE-GEO: dual-evidence Diagnose-then-Repair for 见引.

Independent implementation of AgentGEO-style diagnose-then-repair *ideas*
(Tian et al., arXiv:2603.09296, NeurIPS 2026 poster). This package does **not**
copy https://github.com/zhihuat/AgentGEO_Code (no LICENSE) or MAGEO / S2G-RAG /
SAGEO source.

V8.0 first stage: rules + existing BGE. GEO_SKIP_EMBED=1 still skips embed.
Diagnosis `jianyin-geo-tech-v1` is a read-only tool input. No auto-publish.
This is not a full AgentGEO reproduction (no MIMIQ, no CR=79.52, no HTML tools).
"""

ENGINE_VERSION = "jianyin-degeo-v8.0"
PAPER_NOTE = (
    "改编 Diagnose-then-Repair 接到见引双层证据与 sufficiency 门控；"
    "不是 AgentGEO Table 1 复现，也不是 S2G-RAG LoRA 复现。"
)
