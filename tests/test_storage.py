import json

from backend import storage


def test_initialize_results_file_creates_missing_file(monkeypatch, tmp_path) -> None:
    results_file = tmp_path / "results.json"
    monkeypatch.setattr(storage, "RESULTS_FILE", results_file)

    storage.initialize_results_file()

    assert json.loads(results_file.read_text(encoding="utf-8")) == []


def test_append_result_serializes_values_safely(monkeypatch, tmp_path) -> None:
    results_file = tmp_path / "results.json"
    monkeypatch.setattr(storage, "RESULTS_FILE", results_file)

    storage.append_result({"company_name": "Example", "unusual_value": tmp_path})

    results = storage.read_results()
    assert results[0]["company_name"] == "Example"
    assert results[0]["unusual_value"] == str(tmp_path)


def test_initialize_results_file_recovers_from_malformed_json(monkeypatch, tmp_path) -> None:
    results_file = tmp_path / "results.json"
    results_file.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(storage, "RESULTS_FILE", results_file)

    storage.initialize_results_file()

    assert json.loads(results_file.read_text(encoding="utf-8")) == []
    assert len(list(tmp_path.glob("results.json.corrupt-*"))) == 1
