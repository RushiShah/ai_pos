"""The one place a language model plugs in.

A model is only asked which approved tool answers a question and for what period. It never sees the business's
records and cannot call anything itself, so nothing written in a product name or a note can steer it.
The mock stands in until a real provider is configured.
"""
import re

PROMPT_VERSION = "2026-12-1"

TOOLS = {  # tool: patterns that call for it
    "declining_products": r"declin|falling|dropping|slow(ing)? down|selling less",
    "margin_change": r"margin|profit",
    "branches_vs_target": r"target|branch(es)? .*(below|behind|under)",
    "reorder": r"re-?order|restock|running (out|low)|order more",
    "business_summary": r"how .*(business|we) .*(doing|performing)|summari[sz]e|performance",
    "lapsed_customers": r"(not|n't) (returned|come back|visited|been)|lapsed|lost customers|churn",
    "top_products": r"best[- ]?sell|top (selling )?(products|items)|most (sold|popular)",
    "sales_summary": r"\b(sales|sell|sold|revenue|turnover|takings)\b",
}
# anything that asks for a change is refused here: changes go through previewed actions
CHANGES = r"\b(delete|remove|refund|void|cancel|change|set|update|pay|approve|create|add|transfer)\b"
PERIODS = ("today", "yesterday", "this_week", "last_week", "this_month", "last_month")


class MockModel:
    name = "mock"
    simulated = True

    def plan(self, question: str) -> dict:
        q = question.lower()
        period = next((p for p in PERIODS if p.replace("_", " ") in q), "")
        tool = "unsupported"
        if not re.search(CHANGES, q):
            tool = next((name for name, pattern in TOOLS.items() if re.search(pattern, q)), "unsupported")
        if tool == "sales_summary" and not period:
            tool = "clarify"  # guessing a period would answer a question that was not asked
        return {"tool": tool, "period": period or ("this_month" if tool == "top_products" else ""),
                "tokens": len(question.split()) * 2 + 20}


def model() -> MockModel:
    return MockModel()
