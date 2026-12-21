import numpy as np
from bin_companion_astrometry import average_vectors, split_bins


def test_binning_preserves_epochs_and_gaps():
    t = np.r_[np.arange(2501) * 0.01, 100 + np.arange(240) * 0.2]
    bins = split_bins(t)
    np.testing.assert_array_equal(np.concatenate(bins), np.arange(len(t)))
    assert [len(b) for b in bins] == [834, 834, 833, 240]
    assert all(np.max(np.diff(t[b]), initial=0) <= 1 for b in bins)


def test_mean_cancels_signed_shifts_and_uses_actual_uncertainties():
    vectors = np.tile([0.03, 0.0], (1000, 1))
    a = average_vectors(vectors, np.ones(1000))
    np.testing.assert_allclose(a["sigma_mean_axis_mas"], 1 / np.sqrt(1000))
    np.testing.assert_allclose(a["mean_vector_over_stacked_sigma"], 0.03 * np.sqrt(1000))
    vectors[500:] *= -1
    a = average_vectors(vectors, np.ones(1000))
    assert a["mean_vector_length_mas"] < 1e-14
    b = average_vectors(np.array([[2.0, 1.0], [4.0, 3.0]]), np.array([1.0, 3.0]))
    np.testing.assert_allclose(b["mean_x_mas"], 3.0)
    np.testing.assert_allclose(b["mean_y_mas"], 2.0)
    np.testing.assert_allclose(b["sigma_mean_axis_mas"], np.sqrt(10) / 2)
