import pytest

from src.data_engine.universe_manifest import coverage, summarize
from src.data_engine.universe_metadata import archive_rows, parse_listing, query_symbol


def test_catalog_xml_bound_to_expected_bucket_and_prefix():
    xml = b"""<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
      <Name>data.binance.vision</Name><Prefix>spot/test/</Prefix><IsTruncated>true</IsTruncated>
      <NextContinuationToken>page2</NextContinuationToken>
      <CommonPrefixes><Prefix>spot/test/ABCUSDT/</Prefix></CommonPrefixes>
      <Contents><Key>spot/test/example.zip</Key><Size>14</Size><ETag>tag</ETag><LastModified>date</LastModified></Contents>
    </ListBucketResult>"""
    prefixes, entries, token = parse_listing(xml, "spot/test/")
    assert prefixes == ["spot/test/ABCUSDT/"]
    assert entries[0]["size"] == 14 and token == "page2"
    with pytest.raises(ValueError, match="Unexpected"):
        parse_listing(xml, "other/")
    with pytest.raises(ValueError, match="Incomplete"):
        parse_listing(xml.replace(b"<NextContinuationToken>page2</NextContinuationToken>", b""), "spot/test/")


def test_only_bounded_monthly_zip_metadata_with_exact_sidecar():
    rows = [{"key": key, "size": 30} for key in (
        "a/ABCUSDT-1h-2021-01.zip", "a/ABCUSDT-1h-2021-01.zip.CHECKSUM",
        "a/ABCUSDT-1h-2021-13.zip", "a/ABCUSDT-1h-2026-01.zip", "a/ABCUSDT-4h-2021-01.zip")]
    result = archive_rows("ABCUSDT", "1h", 2021, rows)
    assert len(result) == 1 and result[0]["month"] == "2021-01" and result[0]["publisher_checksum_key_present"]
    with pytest.raises(ValueError, match="Only"):
        archive_rows("ABCUSDT", "1h", 2026, rows)


def test_query_uses_only_development_date_prefixes(monkeypatch):
    prefixes = []

    def stub(prefix):
        prefixes.append(prefix)
        return [], [], ["receipt"]

    monkeypatch.setattr("src.data_engine.universe_metadata.list_metadata", stub)
    _, data = query_symbol("ABCUSDT", {"ABCUSDT"})
    assert len(prefixes) == 9 and {prefix.split("-")[-2] for prefix in prefixes} == {"2021", "2022", "2023"}
    assert data["fundingRate"]["objects"] == []
    prefixes.clear()
    query_symbol("ABCUSDT", set())
    assert len(prefixes) == 6


def test_gap_accounting_and_optional_funding_preserve_unknown_eligibility():
    rows = [{"month": month, "size": 10, "publisher_checksum_key_present": True}
            for month in ("2021-02", "2021-04")]
    assert coverage(rows)["missing_inside_archive_span"] == ["2021-03"]
    catalog = {"failures": {}, "checked_directories": 1, "spot_directory_count_usdt": 1,
               "historical": {"ABCUSDT": {"1d": {"objects": rows}, "1h": {"objects": rows}, "fundingRate": {"objects": []}}}}
    summary, candidates = summarize(catalog, {"events": [], "audit_review_classes": {}})
    assert summary["potential_core_spot"] == 1 and summary["core_with_any_funding_overlap"] == 0
    assert summary["eligible_universe_count"] is None and candidates[0]["point_in_time_eligible"] is None
    assert candidates[0]["listing_onset"] == "unknown"
