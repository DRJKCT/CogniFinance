"""
test_merchant_normalizer_single_source.py -- one merchant identity, everywhere.

Merchant Memory learns under merchant_normalization.normalize_merchant's
merchant_key. The reconciliation matcher used to have its own, different
normaliser, so the same descriptor produced two identities and a pattern
learned under one was invisible to the other (e.g. "SQ *STARBUCKS #0234").
"""
import merchant_normalization
import reconciliation_matcher

# Descriptors that exercise the shapes the two normalisers disagreed on:
# payment-processor prefixes, store numbers, trailing location noise, and
# bank-statement decoration.
DESCRIPTORS = [
    "SQ *STARBUCKS #0234",
    "SQ* STARBUCKS #0234",
    "TST* STARBUCKS",
    "PAYPAL *SOMEMERCHANT",
    "STARBUCKS STORE #01234 SEATTLE WA 98101",
    "POS PURCHASE CORNER SHOP 02/03",
    "AMAZON.COM*A1B2C3",
    "ONLINE BANKING TRANSFER",
    "",
    "   ",
]


def test_matcher_and_memory_agree_on_every_descriptor():
    for description in DESCRIPTORS:
        merchant_key, _display = merchant_normalization.normalize_merchant(description)
        assert (reconciliation_matcher._normalize_description_for_dupes(description)
                == merchant_key.lower()), description


def test_a_processor_wrapped_starbucks_reaches_the_same_identity():
    key, _display = merchant_normalization.normalize_merchant("SQ *STARBUCKS #0234")

    assert key == "STARBUCKS #0234"
    assert reconciliation_matcher._normalize_description_for_dupes(
        "SQ *STARBUCKS #0234") == key.lower()


def test_a_parsed_statement_line_uses_the_shared_identity():
    candidate = reconciliation_matcher.parsed_tx_to_candidate({
        "date": "2026-01-02",
        "amount": "-5.25",
        "description": "SQ *STARBUCKS #0234",
    })

    assert candidate is not None
    assert candidate.description == merchant_normalization.normalize_merchant(
        "SQ *STARBUCKS #0234")[0].lower()
