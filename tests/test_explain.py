import numpy as np
import pytest
from scipy.special import expit

from aegis.comparison import challenger
from aegis.explain import explain_rows, source_columns
from aegis.split import FEATURES


def test_tree_explanations_keep_sign_and_group_status_indicators():
    rng = np.random.default_rng(84)
    status = FEATURES.index("PAY_0")
    x = np.zeros((300, len(FEATURES)))
    x[:, status] = rng.choice([-2, 0, 2], size=len(x))
    y = (x[:, status] == 2).astype(int)
    model = challenger().set_params(tree__n_estimators=10, tree__max_depth=2).fit(x, y)
    examples = np.zeros((4, len(FEATURES)))
    examples[:, status] = [-2, 0, 2, 8]  # Includes an unseen code
    base, grouped, margin, p = explain_rows(model, examples)
    assert grouped.shape == (4, len(FEATURES))
    assert grouped[2, status] > 0 > grouped[0, status]
    np.testing.assert_array_equal(np.delete(grouped, status, axis=1), 0)
    np.testing.assert_allclose(base + grouped[:, status], margin, atol=1e-5)
    np.testing.assert_allclose(expit(base + grouped[:, status]), p, atol=1e-6)


@pytest.mark.parametrize("names", [["amounts__PAY_0"], ["repayment_status__PAY_22_2"],
                                   ["amounts__BILL_AMT1"], ["new__LIMIT_BAL"]])
def test_unknown_or_incomplete_mapping_fails(names):
    with pytest.raises(ValueError):
        source_columns(names)
