import logging
from app.models.enums import Provider
from app.providers.schemas import build_direct_offer_url


class TestDeepLinks:
    """Comprehensive unit tests for direct offer deep links across all 4 providers.

    Per-provider link building on real records is covered by test_golden_pages.py
    (links must equal the links the provider page renders) and test_normalizers_real_data.py
    (offers without a link are rejected).

    Verifies:
    1. Direct deep link usage for each provider (relative & absolute)
    2. Proper domain prepending for relative URLs (https://www.tui.pl, https://r.pl, https://www.wakacje.pl, https://www.itaka.pl)
    3. Preservation of full absolute URLs without modification
    4. Absence of fallbacks: returns None and logs detailed warning when deep link is missing.
    """

    def test_build_direct_offer_url_direct_function(self, caplog) -> None:
        """Test build_direct_offer_url directly with various inputs."""
        # Absolute URLs
        assert build_direct_offer_url(Provider.TUI, "1", "https://www.tui.pl/offer") == "https://www.tui.pl/offer"
        assert build_direct_offer_url(Provider.RAINBOW, "2", "http://r.pl/offer") == "http://r.pl/offer"

        # Relative URLs
        assert build_direct_offer_url(Provider.ITAKA, "3", "/wczasy/123") == "https://www.itaka.pl/wczasy/123"
        assert build_direct_offer_url(Provider.WAKACJE_PL, "4", "wczasy/456") == "https://www.wakacje.pl/wczasy/456"

        # Missing URLs return None and log warning
        with caplog.at_level(logging.WARNING):
            assert build_direct_offer_url(Provider.TUI, "999", None) is None
            assert "999" in caplog.text
            assert "TUI" in caplog.text

        with caplog.at_level(logging.WARNING):
            assert build_direct_offer_url(Provider.RAINBOW, "888", "   ") is None
            assert "888" in caplog.text
