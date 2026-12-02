"""Production UI controls/value handlers; no device or player/account writes."""
import ast
import copy
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock
from test_flet_compatibility import production_functions, source_tree
import flet as ft
from ui_helpers import board_hud_snapshot, thermometer_caption, create_app_theme


class UiPolishTests(unittest.TestCase):
    def game(self):
        return NS(words=NS(all_words={("cat", (1,)), ("cater", (2,)), ("*it", (3,))},
                           found_words={("cat", (1,))}, big_word_threshold=4),
                  scores=NS(total_score=3), settings=NS(do_animations=True, playstyle=0), state=True)

    def handlers(self, show_max=True):
        game = self.game()
        ns = {"ft": ft, "game": game, "page": NS(update=Mock(), width=390, height=844, theme_mode=ft.ThemeMode.LIGHT, media=NS(padding=ft.Padding.all(0))),
              "score_hud_state": {"thermometer":0},
              "game_mode_switch":NS(value=show_max), "board_hud_snapshot":board_hud_snapshot,
              "thermometer_caption":thermometer_caption,
              "create_vertical_text":lambda label, **kw: ft.Column([ft.Text(label)]),
              "big_words_text":ft.Column(), "thermometer_target":ft.Container(),
              "score_display":ft.Text(), "score_metric_label":ft.Text(), "game_buttons_message":ft.Text(),
              "score_display_container":ft.Container(), "hint_visualiser":ft.ProgressBar(),
              "score_under":ft.ProgressBar(), "score_visualiser":ft.ProgressBar(), "points_visualiser":ft.ProgressBar(),
              "word_list":ft.Container(), "duplicate_word_list":ft.Container(),
              "found_words_container":ft.Container(), "main_content":ft.Container(content=ft.Column())}
        return production_functions({"score_hud_values", "refresh_score_hud",
                                     "refresh_thermometer", "cycle_thermometer",
                                     "game_mode_changed", "layout_play_panels"}, ns)

    def test_word_point_metrics_preserve_encoded_scoring_and_input_state(self):
        g=self.game(); before=copy.deepcopy(g)
        words=board_hud_snapshot(g.words.all_words,g.words.found_words,g.scores.total_score)
        points=board_hud_snapshot(g.words.all_words,g.words.found_words,g.scores.total_score,"points")
        self.assertEqual(words["label"],"1 / 3 words")
        self.assertAlmostEqual(words["fraction"],1/3)
        self.assertEqual(points["label"],"3 / 11 points")
        self.assertAlmostEqual(points["fraction"],3/11)
        self.assertEqual(g,before)

    def test_empty_board_and_disabled_maximum(self):
        self.assertEqual(board_hud_snapshot(set(),set(),0)["fraction"],0)
        g=self.game()
        for metric in ("words","points"):
            self.assertNotIn("/",board_hud_snapshot(g.words.all_words,g.words.found_words,3,metric,False)["label"])
        self.assertEqual(thermometer_caption(set(),5,1)[0],"NO WORDS")

    def test_actual_bars_show_independent_fractions_and_preserve_game(self):
        ns=self.handlers(); before=copy.deepcopy(ns["game"])
        ns["refresh_score_hud"]()
        self.assertEqual(ns["score_metric_label"].value,"1 / 3 words")
        self.assertEqual(ns["score_display"].value,"3 / 11 points")
        self.assertAlmostEqual(ns["score_visualiser"].value,1/3)
        self.assertAlmostEqual(ns["points_visualiser"].value,3/11)
        self.assertTrue(ns["hint_visualiser"].visible)
        for mode,color in ((ft.ThemeMode.DARK,ft.Colors.WHITE),(ft.ThemeMode.LIGHT,ft.Colors.BLACK)):
            ns["page"].theme_mode=mode
            ns["refresh_score_hud"]()
            for name in ("score_display","score_metric_label","game_buttons_message"):
                self.assertEqual(ns[name].color,color)
        self.assertEqual(ns["game"],before)
        ns["game"].words.found_words.add(("cater",(2,)))
        ns["game"].scores.total_score=8
        ns["refresh_score_hud"](update_bars=False)
        self.assertAlmostEqual(ns["score_visualiser"].value,1/3)
        self.assertAlmostEqual(ns["points_visualiser"].value,8/11)
        ns["refresh_score_hud"]()
        self.assertAlmostEqual(ns["score_visualiser"].value,2/3)
        self.assertAlmostEqual(ns["points_visualiser"].value,8/11)

    def test_maximum_setting_controls_both_labels_without_arrow_or_toggle(self):
        ns=self.handlers(show_max=False)
        ns["refresh_score_hud"]()
        self.assertEqual(ns["score_metric_label"].value,"1 word found")
        self.assertEqual(ns["score_display"].value,"3 points")
        source=ast.unparse(source_tree())
        self.assertNotIn("maximum_panel",source)
        self.assertNotIn("toggle_score_metric",source)

    def test_actual_thermometer_cycles_four_states_without_changing_game(self):
        ns=self.handlers(); before=copy.deepcopy(ns["game"])
        labels=[]
        for _ in range(4):
            ns["cycle_thermometer"](None)
            labels.append(ns["big_words_text"].controls[0].value)
        self.assertEqual(labels,["BIG: 5+","LONGEST: 5","COUNT: 1","BIG WORDS"])
        self.assertEqual(ns["game"],before)

    def test_active_classic_removes_redundant_panel_and_enlarges_found_list(self):
        ns=self.handlers()
        ns["game_mode_changed"](None)
        self.assertFalse(ns["word_list"].visible)
        self.assertFalse(ns["duplicate_word_list"].visible)
        self.assertTrue(ns["found_words_container"].expand)
        self.assertIsNone(ns["found_words_container"].height)
        self.assertEqual(ns["main_content"].height,844)
        self.assertIsNone(ns["main_content"].content.scroll)

    def test_short_viewport_and_results_restore_scroll_instead_of_overflow(self):
        ns=self.handlers()
        ns["game_mode_changed"](None)
        ns["page"].height=430
        ns["layout_play_panels"]()
        self.assertFalse(ns["found_words_container"].expand)
        self.assertEqual(ns["main_content"].content.scroll,ft.ScrollMode.AUTO)
        ns["page"].height=844
        ns["word_list"].visible=True
        ns["game"].state=False
        ns["layout_play_panels"]()
        self.assertFalse(ns["found_words_container"].expand)
        self.assertEqual(ns["main_content"].content.scroll,ft.ScrollMode.AUTO)

    def test_actual_glyph_text_obeys_exact_approved_mapping(self):
        factory=next(n for n in ast.walk(source_tree()) if isinstance(n,ast.FunctionDef) and n.name=="create_letter_tile")
        assignment=next(n for n in factory.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="letter_text" for t in n.targets))
        for uses in (0,1,6,40,10000):
            ns={"ft":ft,"letter":"W","tile_dim_ph":960,"times_used":uses,"is_dead":False,
                "game":NS(settings=NS(dead_reveal=False)),"page":NS(theme_mode=ft.ThemeMode.DARK)}
            exec(compile(ast.Module(body=[assignment],type_ignores=[]),"actual-glyph","exec"),ns)
            text=ns["letter_text"]
            self.assertAlmostEqual(text.size,32*(1+0.40*uses/(uses+6)))
            self.assertEqual(text.color,ft.Colors.WHITE)
            self.assertEqual(text.font_family,"dicefont")
            self.assertTrue(text.no_wrap)

    def test_shared_theme_constructs_with_existing_identity_font(self):
        theme=create_app_theme()
        self.assertEqual(theme.font_family,"mainfont")
        self.assertEqual(theme.material_tap_target_size,ft.MaterialTapTargetSize.PADDED)


if __name__=="__main__":unittest.main()
