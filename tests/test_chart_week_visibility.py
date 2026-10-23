import unittest
from unittest.mock import patch, MagicMock

from music_domain.charts_ui import verified_weekly_records, render_period_summary


class ChartWeekVisibilityTests(unittest.TestCase):
    def test_only_confirmed_hot100_ranks_remain_in_original_date_order(self):
        weeks = [{"date": str(i), "song_rank": rank} for i, rank in enumerate([None, 15, 0, 101, 1, True, "5", 100])]
        self.assertEqual(verified_weekly_records({"window": weeks}), [weeks[1], weeks[4], weeks[7]])
        self.assertEqual(len(weeks), 8)

    def test_unconfirmed_period_has_no_weekly_records_expander(self):
        data = {"period": {"start": "1997-02-15", "end_exclusive": "1997-05-10", "weeks": 12},
                "window": [{"date": "1997-02-15", "song_rank": None, "top10": []}]}
        with patch("streamlit.caption"), patch("streamlit.columns", return_value=[MagicMock() for _ in range(3)]), \
             patch("streamlit.info"), patch("streamlit.expander") as expander, patch("streamlit.markdown") as markdown:
            render_period_summary(data)
        expander.assert_not_called()
        markdown.assert_not_called()

    def test_mixed_period_shows_only_verified_week_and_no_unknown_placeholder(self):
        data = {"period": {"start": "1997-02-15", "end_exclusive": "1997-05-10", "weeks": 12},
                "stats": {"peak": 12, "observed_weeks": 1, "longest_consecutive_weeks": 1,
                          "first_date": "1997-02-22", "entry_rank": 12, "last_date": "1997-02-22"}, "history": [],
                "window": [{"date": "1997-02-15", "song_rank": None, "top10": []},
                           {"date": "1997-02-22", "song_rank": 12, "top10": []}]}
        with patch("streamlit.caption") as caption, patch("streamlit.columns", return_value=[MagicMock() for _ in range(3)]), \
             patch("streamlit.expander"), patch("streamlit.markdown") as markdown, patch("music_domain.charts_ui.render_history_plot"):
            render_period_summary(data)
        markdown.assert_called_once_with("**1997-02-22** · 선택 곡 **12위**")
        self.assertFalse(any("미확인" in str(call) for call in caption.call_args_list))
