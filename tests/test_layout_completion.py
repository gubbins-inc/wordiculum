"""Exercise the production resize path and minimum targets, not a substitute UI."""
import ast
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import flet as ft
from test_flet_compatibility import production_functions
import ui_helpers

class LayoutCompletionTests(unittest.TestCase):
    def test_landscape_board_and_input_fit_supported_short_windows(self):
        for width, height, safe in ((844,390,0),(851,393,48),(740,320,0),(1280,800,48)):
            with self.subTest(width=width,height=height,safe=safe):
                layout=ui_helpers.landscape_board_layout(width,height,safe)
                tile=int(layout["tile_base"]*1.3)
                self.assertGreaterEqual(tile,48)
                self.assertLessEqual(4*tile+15+56+8,layout["available_height"])
                self.assertLessEqual(4*tile+65,layout["left_width"])
                self.assertLessEqual(layout["left_width"]+layout["right_width"]+10,width-26)

    def test_shared_switch_has_target_and_accessible_description(self):
        switch,label,column=ui_helpers.create_switch_with_label("Animations On")
        self.assertGreaterEqual(switch.height,48)
        self.assertGreaterEqual(switch.width,48)
        self.assertEqual(switch.tooltip,"Animations On")
        self.assertEqual(label.value,"Animations On")
        self.assertIs(column.controls[0],switch)

    def test_actual_sidebar_factory_has_targets_labels_and_unchanged_persistence(self):
        settings={"show_dead_letters":False,"highscore":17}
        save=Mock()
        ns={"ft":ft,"settings":settings,"debounced_save_settings":save,
            "page":SimpleNamespace(update=Mock())}
        production_functions({"create_settings_switch"},ns)
        column,switch,label=ns["create_settings_switch"]("show_dead_letters","Show Dead Letters")
        self.assertEqual((switch.width,switch.height),(56,48))
        self.assertEqual(switch.tooltip,"Show Dead Letters")
        self.assertFalse(switch.value)
        self.assertIs(column.controls[0],switch)
        switch.value=True
        switch.on_change(None)
        self.assertEqual(settings,{"show_dead_letters":True,"highscore":17})
        save.assert_called_once_with(settings)
        self.assertEqual(label.value,"Show Dead Letters")

    def test_dynamic_sidebar_description_does_not_announce_a_stale_state(self):
        ns={"ft":ft,"settings":{"do_animations":False}}
        production_functions({"create_settings_switch"},ns)
        _,switch,_=ns["create_settings_switch"]("do_animations","Animations On",dynamic_label=True)
        self.assertEqual(switch.tooltip,"Animations")
        self.assertEqual((switch.width,switch.height),(56,48))
        self.assertFalse(switch.value)
        ns["settings"]["show_dice_ids"]=True
        _,other,_=ns["create_settings_switch"]("show_dice_ids","Show Dice IDs",dynamic_label=True)
        self.assertEqual(other.tooltip,"Show Dice IDs")

    def test_production_rotation_reuses_live_grid_controls_and_selection(self):
        controls=[ft.Container() for _ in range(7)]
        details=[ft.Container(content=ft.Column()),ft.Container(content=ft.Column())]
        grid=ft.Column([ft.Row([ft.Text("unchanged tile")])])
        row=grid.controls[0]
        page=SimpleNamespace(width=844,height=390,media=SimpleNamespace(padding=ft.Padding.all(0)),update=Mock())
        state=SimpleNamespace(selected_positions=[(1,1)],grid=[["A"]*4 for _ in range(4)],dice_grid=[])
        ns={"page":page,"game":SimpleNamespace(gridstates=state, settings=SimpleNamespace(playstyle=0), state=True),"ft":ft,"ph_const":1.1,
            "landscape_board_layout":ui_helpers.landscape_board_layout,
            "set_container_widths":Mock(),"update_grid":Mock(),"big_word_progress_updater":Mock(),"layout_play_panels":Mock(),
            "get_adjacent_positions":ui_helpers.get_adjacent_positions,
            "portrait_controls":controls,"landscape_controls":details,"grid_view":grid,
            "main_content":ft.Container(content=ft.Column(controls)),
            "right_stuff":ft.Container(content=ft.Column(details)),
            "duplicate_found_words_container":details[0],"duplicate_word_list":details[1]}
        for name in ("input_row","grid_container","controls_layout","buttonmessagecontainer",
                     "score_stack","score_vis_container","score_display_container","score_visualiser",
                     "hint_visualiser","score_under","score_display","words_progress_stack",
                     "points_progress_stack","points_visualiser","outer_container",
                     "markers_container","progress_stack","word_list","found_words_container"):
            ns[name]=ft.Container()
        production_functions({"on_resize"},ns)
        ns["on_resize"](None)
        self.assertEqual(ns["main_content"].content.controls,controls[3:])
        self.assertEqual(ns["right_stuff"].content.controls,controls[:3]+details)
        self.assertIs(grid.controls[0],row)
        self.assertEqual(state.selected_positions,[(1,1)])
        self.assertIs(ns["update_grid"].call_args.args[0],grid)
        self.assertEqual(ns["update_grid"].call_count,1)
        page.width,page.height=390,844
        ns["on_resize"](None)
        self.assertEqual(ns["main_content"].content.controls,controls)
        self.assertEqual(ns["right_stuff"].content.controls,details)
        self.assertFalse(ns["right_stuff"].visible)
        self.assertEqual(state.selected_positions,[(1,1)])
        self.assertIs(grid.controls[0],row)
        page.width,page.height=320,740
        ns["on_resize"](None)
        base,factor=state.letter_tile_dims
        full_row=4*int(round(base/16)*factor)+15+25+10+15
        self.assertLessEqual(full_row,page.width-26)
        self.assertIs(grid.controls[0],row)

if __name__=="__main__": unittest.main()
