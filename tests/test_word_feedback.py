"""Production presenter/renderer regressions; real mounted journeys live in release evidence."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch, AsyncMock

import flet as ft

from test_android_upgrade import source_functions
from game_logic import WordiculumGame
from word_feedback import (AcceptedWord, WordFeedback, arrow_polygon, MOTION_SPEED,
                           LETTER_PHASE_SECONDS, COMBINE_PHASE_SECONDS)
from test_flet_compatibility import production_functions
from ui_helpers import board_hud_snapshot, filter_found_words


class Page:
    def __init__(self):
        self.updates = 0
        self.tasks = []

    def update(self):
        self.updates += 1

    def run_task(self, fn, *args):
        task = asyncio.create_task(fn(*args))
        self.tasks.append(task)
        return task


class WordFeedbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.page = Page()
        self.on = True
        self.frames = []
        self.points = []
        self.reconciles = 0
        def reconcile():
            self.reconciles += 1
        self.feedback = WordFeedback(
            self.page, enabled=lambda: self.on,
            render=lambda *a: self.frames.append(deepcopy(a)),
            show_points=self.points.append, reconcile=reconcile,
            tile_width=lambda: 72, padding_top=lambda: 24)
        self.feedback.sizes = dict(overlay=(390, 844), header=(390, 60),
                                   score=(330, 60), controls=(390, 55),
                                   grid_container=(390, 327), grid=(340, 303))
        self.now = 0.0
        self.feedback._clock = lambda: self.now
        self.job = AcceptedWord('feet', ((2, 1), (1, 0), (2, 0), (3, 0)),
                                {(r, c): 0 for r in range(4) for c in range(4)}, 0, 4)

    def advance_clock(self, seconds, token):
        self.feedback._live(token)
        self.now += seconds
        if self.feedback._deadline is not None:
            self.feedback._deadline += seconds

    async def finish(self):
        for task in self.page.tasks:
            await task

    async def test_ordered_counts_columns_flight_fade_and_actual_score_reconciliation(self):
        observations = []
        async def advance(seconds, token, **kwargs):
            self.advance_clock(seconds, token)
            observations.append((self.feedback.phase, self.feedback.source,
                                 tuple(self.feedback.columns), self.feedback.marks.opacity))
        with patch.object(self.feedback, '_pause', advance):
            self.assertTrue(self.feedback.start([self.job]))
            await self.finish()
        lit = [f[0] for f in self.frames if f[0]]
        self.assertEqual(lit[:4], [set(self.job.path[:n]) for n in range(1, 5)])
        self.assertEqual(lit[4:], [set(self.job.path)])  # native fade is armed before colour changes
        for index, frame in enumerate(self.frames[:4]):
            for pos in self.job.path:
                self.assertEqual(frame[1][pos], int(pos in self.job.path[:index + 1]))
        self.assertEqual(self.points, [0, 4])
        self.assertTrue(any(p == 'combine' and cols == (3, 1, 0, 0) for p, _, cols, _ in observations))
        self.assertTrue(any(p == 'fading' and opacity == 0 for p, _, _, opacity in observations))
        self.assertFalse(self.feedback.active)
        self.assertEqual(self.feedback.marks.shapes, [])
        self.assertFalse(self.feedback.sprite.visible)
        self.assertEqual(self.frames[-1], (set(), None, True, 120))

    async def test_cancel_during_flight_prevents_old_repaint_and_reconciles_immediately(self):
        entered = asyncio.Event()
        resume = asyncio.Event()
        async def pause(seconds, token, **kwargs):
            if self.feedback.phase == 'flight':
                entered.set()
                await resume.wait()
            self.advance_clock(seconds, token)
        with patch.object(self.feedback, '_pause', pause):
            self.feedback.start([self.job])
            await asyncio.wait_for(entered.wait(), 1)
            self.feedback.cancel()
            frames = deepcopy(self.frames)
            resume.set()
            await self.finish()
        self.assertEqual(self.frames, frames)
        self.assertEqual(self.feedback.phase, 'idle')
        self.assertIsNone(self.feedback.source)
        self.assertEqual(self.feedback.edge.shapes, [])
        self.assertEqual(self.points, [0])  # cancellation reconciles authoritative state, not a guessed +4.

    async def test_off_and_missing_geometry_schedule_no_presentation_or_sleeps(self):
        self.on = False
        self.assertFalse(self.feedback.start([self.job]))
        self.on = True
        self.feedback.sizes.clear()
        self.assertFalse(self.feedback.start([self.job]))
        self.assertEqual(self.page.tasks, [])
        self.assertEqual(self.frames, [])

    async def test_native_travel_uses_one_third_duration_but_preserves_mount_guard(self):
        pauses = []
        async def advance(seconds, token, **kwargs):
            self.advance_clock(seconds, token)
            pauses.append(seconds)
        control = ft.Container(width=4, height=4)
        self.feedback.active = True
        with patch.object(self.feedback, '_pause', advance):
            await self.feedback._move(control, [(0,0),(0,90)], .330 / MOTION_SPEED, self.feedback.generation)
        self.assertEqual(MOTION_SPEED, 3)
        self.assertEqual(pauses[0], .016)
        self.assertAlmostEqual(pauses[1], .330 / 3)
        self.assertEqual(control.animate_position.duration, round(330 / 3))
        self.assertFalse(control.visible)

    async def test_fixed_phase_budget_scales_letters_and_preserves_score_fade_and_guards(self):
        observed = []
        async def advance(seconds, token, **kwargs):
            self.advance_clock(seconds, token)
            observed.append((self.feedback.phase, self.feedback.source, seconds,
                             getattr(self.feedback.edge.animate_opacity, 'duration', None)))
        with patch.object(self.feedback, '_pause', advance):
            self.feedback.start([self.job])
            await self.finish()
        self.assertEqual(observed[0][2], .120)  # Layout settling, not a visual hold.
        charges = [s for phase, source, s, edge in observed if phase == 'letters' and source is not None]
        self.assertEqual(len(charges), len(self.job.path))
        letter_motion = LETTER_PHASE_SECONDS / len(self.job.path) - .016
        self.assertTrue(all(abs(s - letter_motion * .280 / .680) < 1e-12 for s in charges))
        self.assertTrue(any(phase == 'letters' and source is None and abs(s - letter_motion * .070 / .680) < 1e-12 for phase, source, s, edge in observed))
        self.assertTrue(any(phase == 'combine' and abs(s - .180 / 3) < 1e-12 for phase, source, s, edge in observed))
        self.assertTrue(any(phase == 'score' and abs(s - .380 / 3) < 1e-12 for phase, source, s, edge in observed))
        self.assertEqual([s for phase, source, s, edge in observed if phase == 'fading'], [.032, 1.100 / 3])
        self.assertTrue(all(edge == round((.016 + letter_motion * .330 / .680) * 1000) for phase, source, s, edge in observed if phase == 'flight'))
        self.assertEqual([frame[3] for frame in self.frames if not frame[2]], [round(1050 / 3)] * 2)

    async def test_every_path_length_and_occupied_column_count_has_same_three_letter_budget(self):
        snake = tuple((r, c) for r in range(4) for c in (range(4) if r % 2 == 0 else range(3, -1, -1)))
        paths = [snake[:n] for n in range(2, 17)]
        paths += [tuple((r, c) for r in range(4) for c in range(cols)) for cols in range(1, 5)]
        expected = (.120 + LETTER_PHASE_SECONDS + COMBINE_PHASE_SECONDS + .180 / 3
                    + .016 + .300 / 3 + .380 / 3 + .032 + 1.100 / 3)
        for path in paths:
            with self.subTest(tiles=len(path), columns=len({c for r,c in path})):
                waits = []
                async def advance(seconds, token, **kwargs):
                    self.advance_clock(seconds, token)
                    waits.append(seconds)
                with patch.object(self.feedback, '_pause', advance):
                    self.feedback.start([AcceptedWord('x' * len(path), path, {}, 0, len(path))])
                    assert self.feedback.task is not None
                    await self.feedback.task
                self.assertAlmostEqual(sum(waits), expected)
                self.assertTrue(all(s >= 0 for s in waits))
                self.assertEqual(self.points[-1], len(path))

    async def test_deadline_absorbs_render_work_but_never_removes_native_frame_guards(self):
        sleeps = []
        async def sleep(seconds):
            sleeps.append(seconds)
            self.now += seconds
        self.feedback.active = True
        self.feedback._deadline = 0.0
        self.now = .040  # measured work consumes part of the next phase, not extra time
        with patch('word_feedback.asyncio.sleep', new=AsyncMock(side_effect=sleep)):
            await self.feedback._pause(.100, self.feedback.generation)
            self.assertAlmostEqual(sleeps[-1], .060)
            self.now += .050
            await self.feedback._pause(.016, self.feedback.generation, guard=True)
            self.assertEqual(sleeps[-1], .016)
            await self.feedback._pause(.100, self.feedback.generation)
            self.assertAlmostEqual(self.now, .216)
        self.assertTrue(all(s >= 0 for s in sleeps))

    async def test_start_holds_points_synchronously_before_queued_presentation(self):
        self.feedback.start([self.job])
        self.assertEqual(self.points, [0])
        self.assertEqual(self.feedback.phase, 'queued')
        self.feedback.cancel(refresh=False)
        await self.finish()

    async def test_waypoints_publish_only_overlay_and_tile_score_changes_include_their_targets(self):
        publications = []
        self.feedback.publish = lambda **kw: publications.append((self.feedback.phase, self.feedback.source, kw))
        async def advance(seconds, token, **kwargs): self.advance_clock(seconds, token)
        with patch.object(self.feedback, '_pause', advance):
            self.feedback.start([self.job])
            assert self.feedback.task is not None
            await self.feedback.task
        charges = [kw for phase, source, kw in publications if phase == 'letters' and source]
        self.assertEqual(charges, [{'board': True}] * len(self.job.path))
        self.assertTrue(all(not kw for phase, source, kw in publications if phase == 'flight'))
        self.assertEqual([kw for phase, source, kw in publications if phase == 'score' and kw], [{'score': True}])
        self.assertEqual(publications[-1], ('idle', None, {'board': True, 'score': True}))

    async def test_automatic_plural_batch_preserves_order_and_each_submission_total(self):
        first = AcceptedWord('air', ((0,0),(0,1),(0,2)), self.job.before_usage, 0, 3)
        usage = dict(first.before_usage)
        for pos in first.path:
            usage[pos] += 1
        second = AcceptedWord('airs', (*first.path,(0,3)), usage, 3, 4)
        async def advance(seconds, token, **kwargs):
            self.advance_clock(seconds, token)
        with patch.object(self.feedback, '_pause', advance):
            self.feedback.start([first, second])
            await self.finish()
        self.assertEqual(self.points, [0,3,3,7])
        self.assertFalse(self.feedback.active)
        self.assertEqual(self.feedback.marks.shapes, [])

    async def test_preference_disabled_mid_sequence_cancels_and_releases_all_visuals(self):
        async def pause(seconds, token, **kwargs):
            self.on = False
            self.advance_clock(seconds, token)
        with patch.object(self.feedback, '_pause', pause):
            self.feedback.start([self.job])
            await self.finish()
        self.assertFalse(self.feedback.active)
        self.assertEqual(self.feedback.marks.shapes, [])
        self.assertEqual(self.frames[-1], (set(), None, True, 120))

    async def test_resize_cancels_instead_of_moving_an_old_path_to_new_geometry(self):
        self.feedback.active = True
        self.feedback.measure('grid')(NS(width=300, height=303))
        self.assertFalse(self.feedback.active)
        self.assertEqual(self.frames[-1], (set(), None, True, 120))

    async def test_submission_layout_events_settle_before_queued_motion(self):
        self.feedback.active = True
        self.feedback.phase = 'queued'
        self.feedback.measure('grid_container')(NS(width=390, height=338))
        self.assertTrue(self.feedback.active)
        self.assertEqual(self.feedback.sizes['grid_container'], (390, 338))

    async def test_adjacent_thermometer_height_does_not_cancel_or_move_top_aligned_board(self):
        before = self.feedback.geometry()
        self.feedback.active = True
        self.feedback.phase = 'letters'
        self.feedback.measure('grid_container')(NS(width=390, height=338))
        self.assertTrue(self.feedback.active)
        self.assertEqual(self.feedback.geometry(), before)

    def test_straight_arrow_width_one_third_without_lengthening(self):
        points = arrow_polygon((36, 36), (113, 36), 72)
        self.assertAlmostEqual(points[0][1], 36 - 72 / 6)
        self.assertAlmostEqual(points[1][1], 36 - 72 / 6)
        self.assertAlmostEqual(points[0][0], 36 + 72 * .46)
        self.assertAlmostEqual(points[3][0], 113 - 72 * .46)
        diagonal = arrow_polygon((36, 36), (113, 113), 72)
        self.assertEqual(len(diagonal), 7)
        self.assertEqual(arrow_polygon((1, 1), (1, 1), 72), [])

    def test_light_theme_path_changes_colour_not_approved_geometry(self):
        geo = self.feedback.geometry()
        dark = self.feedback._path(self.job.path, geo)
        self.page.theme_mode = ft.ThemeMode.LIGHT
        light = self.feedback._path(self.job.path, geo)
        self.assertTrue(all(shape.paint.color == '#493146' for shape in light))
        self.assertEqual([shape.elements for shape in light], [shape.elements for shape in dark])


class SubmissionHudTests(unittest.IsolatedAsyncioTestCase):
    """Actual acceptance/HUD functions with recording UI and the real bundled solver."""
    def harness(self, mode=0, animations=True, plurals=False):
        game = WordiculumGame()
        game.gridstates.grid = [list(r.lower()) for r in ('MTOX', 'EVOW', 'EFNO', 'TRTL')]
        game.gridstates.grid2 = game.create_q_grid(game.gridstates.grid)
        game.initialize_game()
        game.state = True
        game.settings.playstyle, game.settings.do_animations = mode, animations
        game.settings.plurals = plurals
        page = Page()
        page.theme_mode = ft.ThemeMode.DARK
        snapshots, saved = [], []
        async def noop(*args, **kwargs): pass
        ns = dict(ft=ft, asyncio=asyncio, game=game, page=page, AcceptedWord=AcceptedWord,
            board_hud_snapshot=board_hud_snapshot, filter_found_words=filter_found_words,
            score_hud_state={}, game_mode_switch=NS(value=True), focus_switch=NS(value=False),
            word_input=ft.TextField(value='feet'), grid_view=ft.Column(),
            on_resize=lambda *a: None, notifier=lambda *a, **kw: None, hint_now_check=noop,
            update_highscore=lambda *a: None, sync_found_words=lambda *a: None,
            save_game_state=lambda g: saved.append((g.scores.total_score, deepcopy(g.words.found_words))),
            update_grid=lambda *a, **kw: page.update(), sync_scores=noop, add_medal=lambda: None,
            undo_selection=lambda *a: None, add_time_to_rush_timer=lambda *a: None)
        for name in ('score_display', 'score_metric_label', 'game_buttons_message', 'message_display'):
            ns[name] = ft.Text()
        for name in ('points_visualiser', 'hint_visualiser', 'score_visualiser', 'score_under'):
            ns[name] = ft.ProgressBar(value=0)
        production_functions({'check_word', 'on_input_change', 'score_hud_values', 'refresh_score_hud',
                              'show_feedback_points', 'reconcile_feedback_points'}, ns)
        feedback = WordFeedback(page,
            enabled=lambda: game.state and game.settings.playstyle == 0 and game.settings.do_animations,
            render=lambda *a: page.update(), show_points=ns['show_feedback_points'],
            reconcile=ns['reconcile_feedback_points'], tile_width=lambda: 72, padding_top=lambda: 24)
        feedback.sizes = dict(overlay=(390,844), header=(390,60), score=(330,60), controls=(390,55),
                              grid_container=(390,327), grid=(340,303))
        ns['feedback'] = feedback
        ns['grid_view'].data = {'feedback': feedback}
        def snapshot():
            snapshots.append((feedback.phase, game.scores.total_score, ns['points_visualiser'].value))
        page.update = snapshot
        ns['show_snack'] = lambda *a, **kw: page.update()
        ns['big_word_progress_updater'] = lambda *a, **kw: (ns['refresh_score_hud'](), 0)[1]
        ns['refresh_score_hud']()
        return ns, page, snapshots, saved

    async def test_accepted_score_is_saved_immediately_but_bar_only_advances_at_arrival(self):
        ns, page, frames, saved = self.harness()
        feedback = ns['feedback']
        async def advance(seconds, token, **kwargs): feedback._live(token)
        with patch.object(feedback, '_pause', advance):
            await ns['check_word'](None)
            self.assertEqual(ns['game'].scores.total_score, 4)
            self.assertEqual(saved[0][0], 4)
            self.assertEqual(ns['points_visualiser'].value, 0)
            self.assertEqual(ns['word_input'].value, '')
            for task in page.tasks: await task
        fractions = [fraction for phase, actual, fraction in frames]
        self.assertEqual(fractions, sorted(fractions))
        self.assertTrue(all(fraction == 0 for phase, actual, fraction in frames
                            if phase in ('idle','queued','letters','flight','combine') and fraction != 4 / 208))
        first_delivery = next(frame for frame in frames if frame[2] > 0)
        self.assertEqual(first_delivery, ('score', 4, 4 / 208))
        self.assertEqual(fractions[-1], 4 / 208)

    async def test_real_new_input_during_queue_reconciles_and_stale_task_never_rewinds(self):
        ns, page, frames, saved = self.harness()
        await ns['check_word'](None)
        ns['word_input'].value = 'm'
        ns['on_input_change'](None)
        self.assertEqual(ns['word_input'].value, 'm')
        self.assertEqual(ns['points_visualiser'].value, 4 / 208)
        for task in page.tasks: await task
        self.assertFalse(ns['feedback'].active)
        self.assertEqual(frames[-1][2], 4 / 208)

    async def test_off_blitz_rush_commit_and_display_without_queuing_feedback(self):
        for mode, animations in ((0,False), (1,True), (2,True)):
            with self.subTest(mode=mode, animations=animations):
                ns, page, frames, saved = self.harness(mode, animations)
                await ns['check_word'](None)
                self.assertEqual(saved[0][0], 4)
                self.assertEqual(ns['points_visualiser'].value, 4 / 208)
                self.assertEqual(page.tasks, [])
                self.assertFalse(ns['feedback'].active)


class NativeRendererFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.game = WordiculumGame()
        self.game.gridstates.grid = [list(r.lower()) for r in ('MTOX', 'EVOW', 'EFNO', 'TRTL')]
        self.game.gridstates.grid2 = self.game.create_q_grid(self.game.gridstates.grid)
        self.game.gridstates.dice_grid = [[11,3,4,16],[1,5,6,13],[9,14,12,10],[8,2,7,15]]
        self.game.gridstates.letter_tile_dims = [1000, 1.3]
        self.game.initialize_game()
        self.ns = source_functions(self.game)
        self.view = ft.Column()

    def draw(self, **kwargs):
        self.ns['update_grid'](self.view, self.game.gridstates.grid,
                               self.game.gridstates.dice_grid, **kwargs)

    def test_timed_modes_have_no_existing_tile_or_path_tweens(self):
        for mode in (1, 2):
            self.game.settings.playstyle = mode
            self.game.settings.do_animations = True
            self.draw(path=[(0, 0), (0, 1)], highlighted_positions={(0, 0), (0, 1)})
            for row in self.view.controls:
                for tile in row.controls:
                    self.assertEqual(tile.animate.duration, 0)
            registry = self.ns['tile_animations']
            self.assertIsNone(registry.first_letter_container.animate_scale)
            self.assertTrue(all(c.animate_scale is None for c in registry.arrow_containers.values()))

    def test_usage_override_changes_presentation_only_and_cancel_draw_is_instant(self):
        self.game.words.letter_usage[(0, 0)] = 4
        prior = deepcopy((self.game.words.letter_usage, self.game.words.found_words,
                          self.game.scores.total_score, self.game.words.remaining_words))
        self.draw(highlighted_positions={(0, 0)}, usage_override={(0, 0): 3}, instant=True)
        tile = self.view.controls[0].controls[0]
        self.assertEqual(tile.animate.duration, 0)
        self.assertEqual(self.view.data['tiles'][(0, 0)][0][-2], 3)
        self.assertEqual((self.game.words.letter_usage, self.game.words.found_words,
                          self.game.scores.total_score, self.game.words.remaining_words), prior)
        self.draw(instant=True)
        self.assertEqual(self.view.controls[0].controls[0].animate.duration, 0)
        self.assertEqual(self.view.data['tiles'][(0, 0)][0][-2], 4)

    def test_nonzero_to_zero_replaces_running_native_tween_but_then_retains_cache(self):
        self.draw(highlighted_positions={(2,0)}, transition_ms=1050)
        fading = self.view.controls[2].controls[0]
        self.assertEqual(fading.animate.duration, 1050)
        self.draw(instant=True)
        plain = self.view.controls[2].controls[0]
        self.assertIsNot(plain, fading)  # New native key abandons old interpolation.
        self.assertEqual(plain.animate.duration, 0)
        self.assertEqual(plain.bgcolor, ft.Colors.BLUE_GREY_900)
        self.draw(instant=True)
        self.assertIs(self.view.controls[2].controls[0], plain)

    def test_actual_new_tile_handler_keeps_final_interruption_redraw_instant(self):
        feedback = NS(active=True)
        def cancel(refresh=False):
            was_active = feedback.active
            feedback.active = False
            return was_active
        feedback.cancel = cancel
        self.view.data = {'feedback': feedback}
        self.ns.update(grid_view=self.view, notifier=lambda **kw: None,
                       on_input_change=lambda event: None, word_input=ft.TextField(),
                       is_adjacent=lambda a,b: max(abs(a[0]-b[0]),abs(a[1]-b[1])) <= 1,
                       get_alternative_paths=lambda *args: [])
        self.game.state = True
        self.game.words.wordcomplete = True
        self.draw(highlighted_positions={(1,2),(2,2)}, feedback_frame=True)
        self.view.controls[0].controls[0].on_click(None)
        self.assertFalse(feedback.active)
        self.assertEqual(self.game.gridstates.selected_positions, [(0,0)])
        self.assertEqual(self.ns['word_input'].value, 'M')
        # The handler's final selected/next-move draw must not restore120ms.
        self.assertTrue(all(tile.animate.duration == 0 for row in self.view.controls for tile in row.controls))


if __name__ == '__main__':
    unittest.main()
