"""图片引用改写测试"""
from app.tasks.pipeline import _rewrite_image_refs


def test_rewrite_image_refs():
    """相对图片引用改写为 API 绝对地址"""
    base = "/api/documents/2/images/"
    text = "见图：\n\n![](images/page_7_image_4.jpg)\n\n图 1 阀体颈部"

    result = _rewrite_image_refs(text, base)

    assert "](/api/documents/2/images/page_7_image_4.jpg)" in result
    assert "](images/" not in result


def test_rewrite_image_refs_keeps_other_content():
    """非图片内容不受影响，尖括号形式一并改写"""
    base = "/api/documents/2/images/"
    text = "普通文本 images/ 不改写，图片 ![](<images/a.png>) 改写"

    result = _rewrite_image_refs(text, base)

    assert "普通文本 images/ 不改写" in result
    assert "](/api/documents/2/images/a.png)" in result
