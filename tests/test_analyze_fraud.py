"""End-to-end checks on the sample data in data/.

These guard the business outcome: confirmed fraud must be flagged.
"""
import pytest

from analyze_fraud import load_inputs, score_transactions, summarize_results


@pytest.fixture(scope="module")
def scored_and_chargebacks():
    accounts, transactions, chargebacks = load_inputs()
    return score_transactions(transactions, accounts), chargebacks


def test_every_transaction_is_scored_once(scored_and_chargebacks):
    scored, _ = scored_and_chargebacks
    assert scored["transaction_id"].is_unique
    assert len(scored) == 20
    assert scored["risk_score"].between(0, 100).all()


def test_all_confirmed_fraud_is_flagged(scored_and_chargebacks):
    scored, chargebacks = scored_and_chargebacks
    fraud = scored[scored["transaction_id"].isin(chargebacks["transaction_id"])]
    missed = fraud[fraud["risk_label"] == "low"]
    assert missed.empty, f"Fraud scored low: {missed['transaction_id'].tolist()}"


def test_most_confirmed_fraud_is_high_risk(scored_and_chargebacks):
    scored, chargebacks = scored_and_chargebacks
    fraud = scored[scored["transaction_id"].isin(chargebacks["transaction_id"])]
    assert (fraud["risk_label"] == "high").mean() >= 0.75


def test_no_legitimate_transaction_is_high_risk(scored_and_chargebacks):
    scored, chargebacks = scored_and_chargebacks
    legit = scored[~scored["transaction_id"].isin(chargebacks["transaction_id"])]
    false_highs = legit[legit["risk_label"] == "high"]
    assert false_highs.empty, f"Legitimate tx scored high: {false_highs['transaction_id'].tolist()}"


def test_summary_counts_every_chargeback(scored_and_chargebacks):
    scored, chargebacks = scored_and_chargebacks
    summary = summarize_results(scored, chargebacks)
    assert summary["transactions"].sum() == len(scored)
    assert summary["chargebacks"].sum() == len(chargebacks)
    high = summary.set_index("risk_label").loc["high"]
    assert high["chargeback_rate"] > 0.5
