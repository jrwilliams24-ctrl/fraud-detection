import pytest

from risk_rules import label_risk, score_transaction


def make_tx(**overrides):
    """A low-risk baseline transaction that scores 0. Override one field to test one rule."""
    tx = {
        "device_risk_score": 10,
        "is_international": 0,
        "amount_usd": 50,
        "velocity_24h": 1,
        "failed_logins_24h": 0,
        "prior_chargebacks": 0,
    }
    tx.update(overrides)
    return tx


# --- Labels ---------------------------------------------------------------

def test_label_risk_thresholds():
    assert label_risk(10) == "low"
    assert label_risk(35) == "medium"
    assert label_risk(75) == "high"


@pytest.mark.parametrize(
    "score, expected",
    [(0, "low"), (29, "low"), (30, "medium"), (59, "medium"), (60, "high"), (100, "high")],
)
def test_label_risk_boundaries(score, expected):
    assert label_risk(score) == expected


# --- Each rule on its own ---------------------------------------------------

def test_baseline_transaction_scores_zero():
    assert score_transaction(make_tx()) == 0


def test_large_amount_adds_risk():
    tx = {
        "device_risk_score": 10,
        "is_international": 0,
        "amount_usd": 1200,
        "velocity_24h": 1,
        "failed_logins_24h": 0,
        "prior_chargebacks": 0,
    }
    assert score_transaction(tx) >= 25


# Each row: field, value, expected points added on top of the baseline.
# Values sit exactly on each threshold so an off-by-one change is caught.
RULE_CASES = [
    ("device_risk_score", 39, 0),
    ("device_risk_score", 40, 10),
    ("device_risk_score", 69, 10),
    ("device_risk_score", 70, 25),
    ("is_international", 1, 15),
    ("amount_usd", 499.99, 0),
    ("amount_usd", 500, 10),
    ("amount_usd", 999.99, 10),
    ("amount_usd", 1000, 25),
    ("velocity_24h", 2, 0),
    ("velocity_24h", 3, 5),
    ("velocity_24h", 5, 5),
    ("velocity_24h", 6, 20),
    ("failed_logins_24h", 1, 0),
    ("failed_logins_24h", 2, 10),
    ("failed_logins_24h", 4, 10),
    ("failed_logins_24h", 5, 20),
    ("prior_chargebacks", 1, 5),
    ("prior_chargebacks", 2, 20),
    ("prior_chargebacks", 5, 20),
]


@pytest.mark.parametrize("field, value, points", RULE_CASES)
def test_each_rule_adds_expected_points(field, value, points):
    assert score_transaction(make_tx(**{field: value})) == points


# --- Direction: a riskier value must never lower the score -------------------

RISKIER_STEPS = {
    "device_risk_score": [0, 40, 70, 95],
    "is_international": [0, 1],
    "amount_usd": [10, 500, 1000, 5000],
    "velocity_24h": [1, 3, 6, 12],
    "failed_logins_24h": [0, 2, 5, 10],
    "prior_chargebacks": [0, 1, 2, 4],
}


@pytest.mark.parametrize("field", sorted(RISKIER_STEPS))
def test_riskier_value_never_lowers_score(field):
    # Start from a moderately risky transaction so a wrong-way rule would show
    # up as a drop instead of being hidden by the 0 floor.
    base = make_tx(device_risk_score=50, amount_usd=600, velocity_24h=3, failed_logins_24h=2)
    scores = [score_transaction({**base, field: v}) for v in RISKIER_STEPS[field]]
    assert scores == sorted(scores), f"{field} lowers risk as it gets riskier: {scores}"


# --- Business scenarios ------------------------------------------------------

def test_international_high_velocity_takeover_is_high_risk():
    tx = make_tx(
        device_risk_score=81,
        is_international=1,
        velocity_24h=7,
        failed_logins_24h=6,
    )
    assert label_risk(score_transaction(tx)) == "high"


def test_small_domestic_purchase_from_clean_account_is_low_risk():
    tx = make_tx(amount_usd=35, device_risk_score=9)
    assert label_risk(score_transaction(tx)) == "low"


def test_large_purchase_alone_is_not_high_risk():
    # A big, otherwise clean purchase should be reviewed at most, not blocked.
    assert label_risk(score_transaction(make_tx(amount_usd=2400))) == "low"


# --- Bounds ------------------------------------------------------------------

def test_score_is_capped_at_100():
    tx = make_tx(
        device_risk_score=99,
        is_international=1,
        amount_usd=10_000,
        velocity_24h=20,
        failed_logins_24h=20,
        prior_chargebacks=10,
    )
    assert score_transaction(tx) == 100


def test_score_never_negative():
    assert score_transaction(make_tx(device_risk_score=0, amount_usd=0, velocity_24h=0)) >= 0


def test_missing_account_history_does_not_crash():
    # Transactions whose account is missing from accounts.csv get NaN after the merge.
    tx = make_tx(prior_chargebacks=float("nan"))
    assert score_transaction(tx) == 0
