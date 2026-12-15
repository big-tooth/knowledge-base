"""多域分类配置测试"""
from app.services.domains import DEFAULT_DOMAINS, load_domains


def test_default_domains():
    domains = load_domains(None)
    assert set(domains) == {"iso", "admin_system", "dept_rule"}
    assert domains["dept_rule"]["ops"]["download"] is False


def test_custom_domains_override():
    raw = '{"iso": {"name": "国际标准", "ops": {"download": false}, "categories": ["质量"]}, "hr": {"name": "人事制度"}}'
    domains = load_domains(raw)
    assert domains["iso"]["name"] == "国际标准"
    assert domains["iso"]["ops"]["download"] is False
    assert domains["iso"]["categories"] == ["质量"]
    assert domains["hr"]["name"] == "人事制度"


def test_invalid_json_falls_back():
    assert load_domains("not json") == DEFAULT_DOMAINS
