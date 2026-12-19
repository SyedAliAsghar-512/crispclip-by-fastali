"""Graphics check: which NVIDIA DLSS level a computer supports."""

from crispclip.core import gpu


def test_rtx_series_and_dlss_levels():
    cases = {
        "NVIDIA GeForce RTX 5090": (50, True, True),
        "NVIDIA GeForce RTX 5060 Laptop GPU": (50, True, True),
        "NVIDIA GeForce RTX 4070 Ti SUPER": (40, False, True),
        "NVIDIA GeForce RTX 3060": (30, False, True),
        "NVIDIA GeForce RTX 2080": (20, False, True),
        "NVIDIA GeForce GTX 1080": (None, False, False),
        "AMD Radeon RX 9070 XT": (None, False, False),
        "Intel(R) UHD Graphics 630": (None, False, False),
        "Apple M4 Max": (None, False, False),
    }
    for name, (series, dlss5, dlss) in cases.items():
        info = gpu.classify([name])
        assert (info.rtx_series, info.dlss5, info.dlss) == (series, dlss5, dlss), name


def test_best_card_wins_on_laptops_with_two_gpus():
    info = gpu.classify(["Intel(R) UHD Graphics", "NVIDIA GeForce RTX 5070 Laptop GPU"])
    assert info.dlss5 and info.primary == "NVIDIA GeForce RTX 5070 Laptop GPU"
    assert "DLSS 5" in info.dlss_text


def test_no_cards_found():
    info = gpu.classify([])
    assert info.primary == "Unknown graphics" and not info.dlss
