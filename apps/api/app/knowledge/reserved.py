"""后续研究的边界。这些类型现在不能返回知识或生成内容。"""


class KnowledgeRetriever:
    """向量检索仍未实现。关键词检索在 retrieval 模块，不在这里生成回答。"""

    def search(self, library_id: str, query: str) -> list[str]:
        raise NotImplementedError("向量检索尚未实现。")


class KnowledgeGraphBuilder:
    def build(self, library_id: str) -> None:
        raise NotImplementedError("知识图谱尚未实现。")


class SourceTrustModel:
    def score(self, item_id: str) -> float:
        raise NotImplementedError("多源可信度模型尚未实现。")


class AdaptiveKnowledgeSearch:
    def route(self, query: str) -> str:
        raise NotImplementedError("自适应检索尚未实现。")


class KnowledgeWriter:
    def draft(self, library_id: str, topic: str) -> str:
        raise NotImplementedError("基于知识库的内容生成尚未实现。")


class MerchantUnderstandingModel:
    def predict(self, text: str) -> dict[str, str]:
        raise NotImplementedError("商家信息理解模型尚未训练。")
