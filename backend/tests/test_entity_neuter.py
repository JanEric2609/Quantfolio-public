from app.lab.forward_lab import entity_neuter as en


def test_the_company_and_its_ticker_are_masked_and_other_words_stay():
    out = en.neuter("Apple's iPhone sales beat estimates; AAPL up (NASDAQ: AAPL)", ["AAPL"], ["apple"])
    assert "Apple" not in out and "AAPL" not in out and "iPhone sales beat estimates" in out
    assert out.startswith("the company iPhone") or "the company" in out


def test_a_ticker_inside_a_longer_word_is_left_alone():
    assert en.neuter("The CATALYST was strong", ["CAT"], []) == "The CATALYST was strong"


def test_repeated_masks_collapse():
    out = en.neuter("Apple AAPL rises", ["AAPL"], ["apple"])
    assert out == "the company rises"


def test_binomial_p_is_one_at_a_coin_and_small_for_a_clear_edge():
    assert en.binomial_p_two_sided(5, 10) == 1.0
    assert en.binomial_p_two_sided(0, 0) is None
    assert en.binomial_p_two_sided(95, 100) < 1e-10


def test_compare_counts_only_rows_with_both_ratings_and_pairs_the_disagreements():
    rows = [
        {"move": 0.02, "named": "up", "neutered": "up"},
        {"move": -0.01, "named": "down", "neutered": "up"},   # named right, neutered wrong
        {"move": 0.01, "named": "up", "neutered": "down"},    # named right, neutered wrong
        {"move": 0.01, "named": "up", "neutered": "unclear"}, # dropped
    ]
    out = en.compare(rows)
    assert out["n"] == 3 and out["named_hit_rate"] == 1.0 and abs(out["neutered_hit_rate"] - 1 / 3) < 1e-9
    assert out["disagreements"] == 2 and out["named_right_when_they_disagree"] == 2 and out["estimate"] is True


def test_a_flat_day_is_kept_not_dropped_as_falsy():
    out = en.compare([{"move": 0.0, "named": "up", "neutered": "down"}])
    assert out["n"] == 1 and out["disagreements"] == 1
