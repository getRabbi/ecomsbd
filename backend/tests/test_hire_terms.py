"""V6 WP-H0.2: placement formats catalogue and hire terms (spec §2.2, §2.3, H3)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.hires.formats import API_PLATFORMS, CPM_MODELS, get_formats
from app.hires.terms import (
    CpaTerms,
    CpcTerms,
    CpmTerms,
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
    check_format,
    funding_paisa,
    parse_terms,
    pricing_models,
)
from app.market.terms import TermsV1

SPEC_FORMATS = {
    "MIDROLL_SEGMENT",
    "DEDICATED_VIDEO",
    "SHORT_VIDEO",
    "OVERLAY_LOWER_THIRD",
    "OVERLAY_CORNER",
    "OVERLAY_TOP_BANNER",
    "END_CARD",
    "PINNED_LINK",
    "STORY_SET",
    "LIVE_SHOUTOUT",
    "LIVE_SELLING",
    "UGC_ASSET",
    "GIVEAWAY",
    "BUNDLE",
}


def test_catalogue_has_every_spec_format() -> None:
    catalogue = get_formats()
    assert set(catalogue.codes()) == SPEC_FORMATS
    for fmt in catalogue.formats:
        assert fmt.sla_days > 0 and fmt.proofs and fmt.name_bn
        assert set(fmt.cpm_platforms) <= set(API_PLATFORMS)


@pytest.mark.parametrize("platform", ["facebook_profile", "facebook_group", "whatsapp", None])
@pytest.mark.parametrize("model", sorted(CPM_MODELS))
def test_cpm_is_never_allowed_without_an_api(platform: str | None, model: str) -> None:
    for fmt in get_formats().formats:
        assert not fmt.allows(model, platform)


@pytest.mark.parametrize(
    ("code", "platform", "model", "allowed"),
    [
        ("MIDROLL_SEGMENT", "youtube", "CPM", True),
        ("MIDROLL_SEGMENT", "tiktok", "FLAT", False),
        ("SHORT_VIDEO", "instagram", "FLAT_PLUS_CPM", True),
        ("OVERLAY_CORNER", "facebook_profile", "FLAT", True),
        ("OVERLAY_CORNER", "facebook_profile", "CPM", False),
        ("END_CARD", "youtube", "CPM", False),
        ("PINNED_LINK", "youtube", "CPC", True),
        ("PINNED_LINK", "youtube", "FLAT", False),
        ("STORY_SET", "instagram", "CPC", True),
        ("UGC_ASSET", None, "FLAT", True),
        ("UGC_ASSET", "youtube", "FLAT", False),
        ("LIVE_SELLING", "facebook_page", "HYBRID", True),
        ("DEDICATED_VIDEO", "youtube", "HYBRID", False),
    ],
)
def test_format_allows(code: str, platform: str | None, model: str, allowed: bool) -> None:
    assert get_formats().require(code).allows(model, platform) is allowed


def test_check_format_reasons() -> None:
    formats = get_formats()
    cpm = CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000)
    assert check_format(formats.require("MIDROLL_SEGMENT"), "youtube", cpm) == []
    assert check_format(formats.require("OVERLAY_CORNER"), "facebook_profile", cpm) == [
        "CPM_NOT_ALLOWED"
    ]
    hybrid = HybridTerms(base=cpm, cpa=CpaTerms(commission=TermsV1(rate_bps=1000)))
    assert check_format(formats.require("MIDROLL_SEGMENT"), "youtube", hybrid) == []
    assert check_format(formats.require("LIVE_SELLING"), "facebook_page", hybrid) == [
        "CPM_NOT_ALLOWED"
    ]
    ugc = formats.require("UGC_ASSET")
    assert check_format(ugc, None, FlatTerms(price_paisa=1_000)) == ["LICENCE_REQUIRED"]
    assert check_format(ugc, None, FlatTerms(price_paisa=1_000, licence="PERPETUAL")) == []
    assert check_format(
        formats.require("SHORT_VIDEO"), "youtube", FlatTerms(price_paisa=1, licence="PERPETUAL")
    ) == ["LICENCE_NOT_ALLOWED"]


@pytest.mark.parametrize(
    "raw",
    [
        {"model": "CPM", "rate_per_1000_paisa": 0, "cap_paisa": 1},
        {"model": "CPM", "rate_per_1000_paisa": 1, "cap_paisa": 1, "settle_days": 10},
        {"model": "FLAT", "price_paisa": 1, "surprise": True},
        {"model": "FLAT_PLUS_CPM", "base_paisa": 5, "rate_per_1000_paisa": 1, "cap_paisa": 4},
        {"model": "AUCTION", "price_paisa": 1},
        {"model": "CPC", "rate_per_click_paisa": -1, "cap_paisa": 1},
        {
            "model": "HYBRID",
            "base": {"model": "CPA", "commission": {"rate_bps": 1}},
            "cpa": {"model": "CPA", "commission": {"rate_bps": 1}},
        },
        {"model": "FLAT", "price_paisa": 1.5},
    ],
)
def test_invalid_terms_are_refused(raw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        parse_terms(raw)


def test_terms_round_trip_and_models() -> None:
    hybrid = parse_terms(
        {
            "model": "HYBRID",
            "settle_days": 14,
            "base": {"model": "FLAT", "price_paisa": 300_000},
            "cpa": {"model": "CPA", "commission": {"rate_bps": 800}},
        }
    )
    assert isinstance(hybrid, HybridTerms)
    assert pricing_models(hybrid) == ("HYBRID", "FLAT", "CPA")
    assert hybrid.base.settle_days == 14
    again = parse_terms(hybrid.dump())
    assert again == hybrid


@pytest.mark.parametrize(
    ("terms", "funded"),
    [
        (FlatTerms(price_paisa=300_000), 300_000),
        (CpmTerms(rate_per_1000_paisa=15_000, cap_paisa=800_000), 800_000),
        (FlatPlusCpmTerms(base_paisa=100, rate_per_1000_paisa=1, cap_paisa=900), 900),
        (CpcTerms(rate_per_click_paisa=500, cap_paisa=100_000), 100_000),
        (CpaTerms(commission=TermsV1(rate_bps=1000)), 0),
        (
            HybridTerms(
                base=CpcTerms(rate_per_click_paisa=1, cap_paisa=7),
                cpa=CpaTerms(commission=TermsV1(rate_bps=1)),
            ),
            7,
        ),
    ],
)
def test_funding(terms: object, funded: int) -> None:
    assert funding_paisa(terms) == funded  # type: ignore[arg-type]
