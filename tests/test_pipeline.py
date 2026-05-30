from backend.pipeline import _fuzzy_score, _merge_results, clean_html


def test_clean_html_removes_noise_and_extracts_contacts() -> None:
    html = """
    <html>
      <header>Ignore this</header>
      <div class="cookie-banner"><p>Remove me</p></div>
      <main>
        <h1>Example Company</h1>
        <p>Build better systems.</p>
        <p>Email hello@example.com or call +123-456-7890.</p>
        <p>Build better systems.</p>
      </main>
    </html>
    """

    result = clean_html(html)

    assert "Ignore this" not in result["text"]
    assert "Remove me" not in result["text"]
    assert result["text"].count("Build better systems.") == 1
    assert "hello@example.com" in result["emails"]
    assert "+123-456-7890" in result["phones"]


def test_fuzzy_score_and_merge_results() -> None:
    assert _fuzzy_score("/company/about-us") >= 70

    result = _merge_results(
        [
            {"text": "First", "emails": ["hi@example.com"], "phones": []},
            {"text": "Second", "emails": ["hi@example.com"], "phones": ["1234567890"]},
        ]
    )

    assert result["combined_text"] == "First Second"
    assert result["emails"] == ["hi@example.com"]
    assert result["phones"] == ["1234567890"]
