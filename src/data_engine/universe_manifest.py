"""Summarize a completed Phase 7A catalog scan without reading market payloads."""

from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import median, quantiles

from .storage import atomic_write
from .universe_metadata import FAMILIES, YEARS

MONTHS = [f"{year}-{month:02d}" for year in YEARS for month in range(1, 13)]
ROOT = Path(__file__).resolve().parents[2]


def coverage(objects):
    months = [row["month"] for row in objects]
    if len(months) != len(set(months)) or set(months) - set(MONTHS):
        raise ValueError("Coverage requires unique, development-only archive months")
    months.sort()
    if months:
        span = MONTHS[MONTHS.index(months[0]):MONTHS.index(months[-1]) + 1]
        gaps = sorted(set(span) - set(months))
    else:
        gaps = []
    return {"first_archive_month": months[0] if months else None,
            "last_archive_month": months[-1] if months else None,
            "months": months, "missing_inside_archive_span": gaps,
            "compressed_bytes": sum(row["size"] for row in objects),
            "publisher_checksum_keys": sum(row["publisher_checksum_key_present"] for row in objects)}


def summarize(catalog, evidence):
    if catalog["failures"] or catalog["checked_directories"] != catalog["spot_directory_count_usdt"]:
        raise ValueError("Resolve the catalog request failures before claiming a complete archive inventory")
    events = evidence["events"]
    candidates = []
    for symbol, families in catalog["historical"].items():
        archive = {family: coverage(families[family]["objects"]) for family in FAMILIES}
        base = symbol.removesuffix("USDT")
        tags = [name for name, assets in evidence["audit_review_classes"].items() if base in assets]
        core = bool(archive["1h"]["months"] and archive["1d"]["months"] and not tags)
        observed_events = [event for event in events if symbol in event["symbols"]]
        paired_months = sorted(set(archive["1h"]["months"]) & set(archive["1d"]["months"]))
        funding_overlap = sorted(set(paired_months) & set(archive["fundingRate"]["months"]))
        candidates.append({
            "market_id": f"binance:spot:{symbol}", "symbol": symbol, "base": base, "quote": "USDT",
            "review_flags": tags, "classification": "flagged_for_review" if tags else "unresolved",
            "potential_core_spot": core, "point_in_time_eligible": None,
            "potential_funding_subset": core and bool(funding_overlap),
            "funding_overlap_months": funding_overlap, "archive": archive,
            "paired_spot_months": paired_months, "verified_notice_anchors": observed_events,
            "listing_onset": "notice_anchored" if any(e["event"] == "listing" for e in observed_events) else "unknown",
            "delisting_or_cessation": "notice_anchored" if any(e["event"] == "delisting" for e in observed_events) else "unknown",
        })
    candidates.sort(key=lambda row: row["symbol"])
    core = [c for c in candidates if c["potential_core_spot"]]
    full_core = [c for c in core if len(c["paired_spot_months"]) == 36]
    funding_full = [c for c in full_core if len(c["funding_overlap_months"]) == 36]
    breadth = {}
    for index, month in enumerate(MONTHS):
        breadth[month] = {
            "same_month_pair_files": sum(month in c["paired_spot_months"] for c in core),
            "prior_three_paired_months_and_current": sum(set(MONTHS[index-3:index+1]).issubset(c["paired_spot_months"])
                                                        for c in core) if index >= 3 else None,
        }
    coverage_totals = {
        family: {"instruments": sum(bool(c["archive"][family]["months"]) for c in candidates),
                 "files": sum(len(c["archive"][family]["months"]) for c in candidates),
                 "checksum_keys": sum(c["archive"][family]["publisher_checksum_keys"] for c in candidates),
                 "compressed_bytes": sum(c["archive"][family]["compressed_bytes"] for c in candidates),
                 "instruments_with_internal_gaps": sum(bool(c["archive"][family]["missing_inside_archive_span"]) for c in candidates),
                 "internal_gap_months": sum(len(c["archive"][family]["missing_inside_archive_span"]) for c in candidates)}
        for family in FAMILIES
    }
    sizes = [c["archive"]["1d"]["compressed_bytes"] + c["archive"]["1h"]["compressed_bytes"] for c in full_core]
    cost = {}
    if len(sizes) >= 2:
        percentiles = quantiles(sizes, n=10, method="inclusive")
        cost["complete_spot_market_sample"] = len(sizes)
        cost["complete_spot_market_p10_bytes"] = round(percentiles[0])
        cost["complete_spot_market_median_bytes"] = round(median(sizes))
        cost["complete_spot_market_p90_bytes"] = round(percentiles[-1])
    summary = {
        "candidate_count": len(candidates),
        "potential_core_spot": len(core),
        "candidate_with_both_spot_families": sum(bool(c["archive"]["1h"]["months"] and c["archive"]["1d"]["months"]) for c in candidates),
        "candidate_with_spot_month_overlap": sum(bool(c["paired_spot_months"]) for c in candidates),
        "core_complete_36_months": len(full_core),
        "core_with_any_funding_overlap": sum(c["potential_funding_subset"] for c in core),
        "core_complete_with_36_funding_months": len(funding_full),
        "known_flags": dict(Counter(tag for c in candidates for tag in c["review_flags"])),
        "unique_flagged_for_review": sum(bool(c["review_flags"]) for c in candidates),
        "notice_anchored_listing": sum(c["listing_onset"] == "notice_anchored" for c in candidates),
        "notice_anchored_delisting": sum(c["delisting_or_cessation"] == "notice_anchored" for c in candidates),
        "distinct_candidates_with_notices": sum(bool(c["verified_notice_anchors"]) for c in candidates),
        "eligible_universe_count": None,
        "coverage_totals": coverage_totals, "monthly_file_breadth": breadth, "size_reference": cost,
    }
    return summary, candidates


def output(folder=ROOT / ".local/phase7a-universe"):
    catalog_path = folder / "development-catalog.json"
    anchors = ROOT / "research/PHASE_7A_EVENT_EVIDENCE.json"
    catalog_data = catalog_path.read_bytes()
    evidence_data = anchors.read_bytes()
    catalog, evidence = json.loads(catalog_data), json.loads(evidence_data)
    summary, candidates = summarize(catalog, evidence)
    payload = {"schema_version": 1, "window": {"start": "2021-01-01", "end_exclusive": "2024-01-01"},
               "generated_from_public_object_metadata": True, "catalog_audited_utc": catalog["audited_utc"],
               "catalog_sha256": sha256(catalog_data).hexdigest(), "notice_evidence_sha256": sha256(evidence_data).hexdigest(),
               "summary": summary, "global_notices": [e for e in evidence["events"] if not e["symbols"]],
               "instruments": candidates}
    atomic_write(folder / "candidate-instruments.json", (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["symbol", "spot_1h_months", "spot_1d_months", "funding_months", "first_hourly_archive_month",
                     "last_hourly_archive_month", "known_notice_listing", "known_notice_delisting", "provisional_core_review",
                     "review_flags", "funding_overlap_months"])
    for c in candidates:
        archive = c["archive"]
        writer.writerow([c["symbol"], *(len(archive[f]["months"]) for f in FAMILIES),
                         archive["1h"]["first_archive_month"], archive["1h"]["last_archive_month"],
                         c["listing_onset"], c["delisting_or_cessation"], c["potential_core_spot"],
                         "|".join(c["review_flags"]), len(c["funding_overlap_months"])])
    atomic_write(folder / "candidate-instruments.csv", stream.getvalue().encode("utf-8"))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    output()
