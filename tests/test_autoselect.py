from nexus.engines.autoselect import rank


def test_rank_prefers_newest_version_and_skips_non_chat():
    names = ["gemini-2.5-pro", "gemini-3.8-flash", "gemini-2.5-flash",
             "gemini-3.8-flash-lite", "gemini-embedding-001"]
    assert rank("gemini", names)[0] == "gemini-3.8-flash"


def test_rank_ignores_date_suffixes():
    names = ["claude-3-5-sonnet-20241022", "claude-opus-4-5-20251101"]
    assert rank("anthropic", names)[0] == "claude-opus-4-5-20251101"
