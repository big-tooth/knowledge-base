"""安全服务：敏感词检测与脱敏（词库与策略后台可配）"""
import re


def load_sensitive_words(raw: str | None) -> list[str]:
    """解析词库：逗号/分号/换行分隔，去空白去重保序"""
    if not raw:
        return []
    parts = re.split(r"[,，;；\n\r]+", raw)
    seen: set[str] = set()
    words = []
    for part in parts:
        word = part.strip()
        if word and word not in seen:
            seen.add(word)
            words.append(word)
    return words


def find_sensitive(text: str, words: list[str]) -> list[str]:
    return [w for w in words if w and w in (text or "")]


def apply_sensitive_policy(answer: str, words: list[str], action: str = "mask") -> dict:
    """按策略处理回答：mask 脱敏 / block 拦截 / warn 仅提示

    返回 {"output", "action_taken", "hits"}
    """
    hits = find_sensitive(answer, words)
    if not hits:
        return {"output": answer, "action_taken": "none", "hits": []}
    if action == "block":
        return {
            "output": f"⚠ 回答包含 {len(hits)} 处敏感内容，已按安全策略拦截，请联系管理员核实。",
            "action_taken": "block",
            "hits": hits,
        }
    if action == "warn":
        listed = ", ".join(hits[:5])
        return {
            "output": answer + f"\n\n> ⚠ 提示：回答包含敏感词（{listed}），请谨慎使用。",
            "action_taken": "warn",
            "hits": hits,
        }
    masked = answer
    for word in hits:
        masked = masked.replace(word, "*" * min(len(word), 6))
    return {"output": masked, "action_taken": "mask", "hits": hits}
