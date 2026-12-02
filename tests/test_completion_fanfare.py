"""Fanfare control phases and actual all-words-completion integration, offline only."""
import ast
import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
from test_flet_compatibility import source_tree
import flet as ft
from ui_helpers import BoardCelebration


class CompletionFanfareTests(unittest.IsolatedAsyncioTestCase):
    def controller(self):
        page=NS(width=390,height=844,media=NS(padding=ft.Padding.all(0)),update=Mock())
        return BoardCelebration(page)

    async def test_native_controls_move_in_bounded_phases_and_clear(self):
        c=self.controller();snapshots=[]
        async def capture(seconds):
            decorations=c.layer.content.controls[0].content.controls
            for balloon in decorations[-6:]:
                self.assertGreaterEqual(balloon.left,8)
                self.assertLessEqual(balloon.left+44,c.page.width-8)
            snapshots.append((seconds,[(x.left,x.top,x.opacity) for x in decorations]))
        with patch("ui_helpers.asyncio.sleep",new=AsyncMock(side_effect=capture)):
            self.assertTrue(await c.play(62,208,animations=True))
        self.assertEqual(len(snapshots[0][1]),3*12+6)
        self.assertTrue(any(a[1]!=b[1] for a,b in zip(snapshots,snapshots[1:])))
        self.assertLessEqual(c.page.update.call_count,8)
        self.assertAlmostEqual(sum(x[0] for x in snapshots),2.9)
        self.assertFalse(c.layer.visible)
        self.assertIsNone(c.layer.content)
        self.assertTrue(c.layer.ignore_interactions)

    async def test_animations_off_has_only_accessible_static_card(self):
        c=self.controller();record=[]
        async def capture(seconds):
            self.assertEqual(len(c.layer.content.controls),1)
            card=c.layer.content.controls[0]
            self.assertIn("62 words",card.content.label)
            self.assertIn("208 points",card.content.label)
            self.assertTrue(card.content.live_region)
            self.assertIsNone(c.layer.animate_opacity)
            record.append(seconds)
        with patch("ui_helpers.asyncio.sleep",new=AsyncMock(side_effect=capture)):
            self.assertTrue(await c.play(62,208,animations=False))
        self.assertEqual(record,[1.6])
        self.assertFalse(c.layer.visible)

    async def test_new_board_cancellation_prevents_old_completion(self):
        c=self.controller()
        async def cancel(seconds):c.cancel()
        with patch("ui_helpers.asyncio.sleep",new=AsyncMock(side_effect=cancel)):
            self.assertFalse(await c.play(62,208))
        self.assertFalse(c.layer.visible)
        self.assertIsNone(c.layer.content)

    async def test_task_cancellation_cleans_up_and_propagates(self):
        c=self.controller()
        with patch("ui_helpers.asyncio.sleep",new=AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):await c.play(62,208)
        self.assertFalse(c.layer.visible)
        self.assertIsNone(c.layer.content)

    async def test_disconnect_cancel_does_not_update_closed_transport(self):
        c=self.controller()
        async def cancel(seconds):
            count=c.page.update.call_count
            c.cancel(refresh=False)
            self.assertEqual(c.page.update.call_count,count)
        with patch("ui_helpers.asyncio.sleep",new=AsyncMock(side_effect=cancel)):
            self.assertFalse(await c.play(62,208))

    async def test_actual_champion_branch_only_advances_after_current_celebration(self):
        fn=next(n for n in ast.walk(source_tree()) if isinstance(n,ast.AsyncFunctionDef) and n.name=="check_word")
        branch=next(n for n in ast.walk(fn) if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=="champion")
        self.assertNotIn("update_reward()",ast.unparse(branch))
        wrapper=ast.AsyncFunctionDef(name="run",args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[branch],decorator_list=[])
        module=ast.fix_missing_locations(ast.Module(body=[wrapper],type_ignores=[]))
        for champion,completed,expected in ((False,True,0),(True,False,0),(True,True,1)):
            play=AsyncMock(return_value=completed);summary=AsyncMock()
            ns={"champion":champion,"page":NS(update=Mock()),"update_reward":Mock(),"downdate_reward":Mock(),
                "celebration":NS(play=play),"show_all_words":summary,
                "game":NS(words=NS(all_words=set(range(62))),scores=NS(total_score=208),settings=NS(do_animations=True, playstyle=0))}
            exec(compile(module,"actual-champion-branch","exec"),ns)
            await ns["run"]()
            self.assertEqual(summary.await_count,expected)
            self.assertEqual(play.await_count,int(champion))
            if champion:play.assert_awaited_once_with(62,208,animations=True)

    def test_manual_end_has_no_play_and_board_replacement_cancels(self):
        tree=source_tree()
        for name in ("new_game","update_display","show_all_words"):
            fn=next(n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name)
            self.assertIn("celebration.cancel()",ast.unparse(fn))
            if name=="show_all_words":self.assertNotIn("celebration.play",ast.unparse(fn))
        self.assertIn("page.on_disconnect",ast.unparse(tree))


if __name__=="__main__":unittest.main()
