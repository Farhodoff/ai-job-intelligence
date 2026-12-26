import pytest

from app.search.semantic import encode_passage, encode_query, semantic_available, semantic_status


@pytest.mark.skipif(not semantic_available(), reason="semantic model unavailable")
def test_real_multilingual_embeddings_are_normalized_and_384d() -> None:
    status = semantic_status()
    assert status["available"] is True
    assert status["dimension"] == 384
    en_q = encode_query("Python backend engineer")
    ja_q = encode_query("バックエンドエンジニア")
    passage = encode_passage("Python backend engineer building APIs")
    assert len(en_q) == 384
    assert len(ja_q) == 384
    assert abs(sum(value * value for value in en_q) - 1.0) < 1e-3
    en_sim = sum(a * b for a, b in zip(en_q, passage))
    ja_sim = sum(a * b for a, b in zip(ja_q, passage))
    assert en_sim > 0.7
    assert ja_sim > 0.5
    assert en_q != passage
