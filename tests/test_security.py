"""敏感内容识别测试"""
from app.services.security import apply_sensitive_policy, load_sensitive_words


def test_load_words_splits_and_dedupes():
    words = load_sensitive_words("机密, 商密；机密\n内部资料")
    assert words == ["机密", "商密", "内部资料"]


def test_mask_policy():
    result = apply_sensitive_policy("这是机密内容", ["机密"], "mask")
    assert result["action_taken"] == "mask"
    assert "机密" not in result["output"]
    assert result["hits"] == ["机密"]


def test_block_policy():
    result = apply_sensitive_policy("机密内容", ["机密"], "block")
    assert result["action_taken"] == "block"
    assert "拦截" in result["output"]


def test_warn_and_clean():
    warned = apply_sensitive_policy("含商密", ["商密"], "warn")
    assert warned["action_taken"] == "warn"
    assert "提示" in warned["output"]
    clean = apply_sensitive_policy("普通内容", ["商密"], "mask")
    assert clean["action_taken"] == "none"
