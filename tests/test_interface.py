"""Regressions for the synchronization of solver events and physical travel."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import time
import unittest
from unittest.mock import patch

import pygame

from interface import App
from tsp import solve_tsp_brute_force_metric, solve_tsp_dijkstra


class TravelTests(unittest.TestCase):
    def setUp(self):
        self.app = App(fullscreen=False, size=(1024, 768))

    def tearDown(self):
        pygame.quit()

    def finish_animation(self):
        if self.app.animation_at is not None:
            self.app.animation_at -= 100
        self.app.update_animation()
        self.app.ready_at = 0

    def test_arrival_waits_for_marker_and_blocks_next_calculation(self):
        app = self.app
        states = []
        solve_tsp_brute_force_metric(app.vertices, app.graph, progress_callback=states.append)
        app.running = True
        for state in states[:2]:
            app.updates.put(('brute', state))
        with patch('interface.time.perf_counter', return_value=100):
            app.process_updates()
        with patch('interface.time.perf_counter', return_value=100.115):
            app.process_updates()
        self.assertEqual(app.evaluated, 1)
        self.assertEqual(app.arrived_index, 0)
        self.assertAlmostEqual(app.segment_fraction, .5)
        with patch('interface.time.perf_counter', return_value=100.24):
            app.process_updates()
        self.assertEqual(app.current_city, states[0]['current_expanded'][1])
        self.assertEqual(app.arrived_index, 1)
        self.assertEqual(app.evaluated, 1)

    def test_both_runs_preserve_physical_cost_and_repeated_visits(self):
        app = self.app
        for name in ('brute_force', 'dijkstra'):
            with self.subTest(map=name):
                app.load_map(name)
                states = []
                if name == 'brute_force':
                    result = solve_tsp_brute_force_metric(app.vertices, app.graph, progress_callback=states.append)
                else:
                    result = solve_tsp_dijkstra(app.graph, app.vertices, step_callback=states.append)
                positions = dict(app.positions)
                app.running = True
                app.started_at = time.perf_counter()
                for state in states:
                    app.updates.put(('brute' if name == 'brute_force' else 'dijkstra', state))
                app.updates.put(('finished', result))
                for _ in range(150):
                    self.finish_animation()
                    app.process_updates()
                    if not app.running:
                        break
                self.assertFalse(app.running)
                self.assertEqual(app.phase, 'done')
                self.assertEqual(app.positions, positions)
                self.assertEqual(app.travel_route, result['expanded'])
                self.assertEqual(app.arrived_index, len(result['expanded']) - 1)
                self.assertEqual(len(app.history), len(states))
                physical_cost = sum(app.graph[a][b] for a, b in zip(app.travel_route, app.travel_route[1:]))
                self.assertEqual(physical_cost, app.best_cost)
                app.draw()
                for rect, _ in app.visit_chips():
                    self.assertTrue(app.visits_rect.contains(rect))
                if name == 'dijkstra':
                    self.assertGreater(len(app.travel_route), len(app.best_route))

    def test_dijkstra_keeps_previous_arrivals_at_each_new_step(self):
        app = self.app
        app.load_map('dijkstra')
        states = []
        solve_tsp_dijkstra(app.graph, app.vertices, step_callback=states.append)
        app.updates.put(('dijkstra', states[0]))
        app.process_updates()
        self.finish_animation()
        previous = app.arrived_index
        app.updates.put(('dijkstra', states[1]))
        app.process_updates()
        self.assertEqual(app.arrived_index, previous)
        self.assertEqual(app.current_city, states[1]['origin'])
        self.assertEqual(app.travel_route, states[1]['expanded'])

    def test_reset_and_map_change_clear_history_and_keep_selected_start(self):
        app = self.app
        app.set_start('3')
        app.history.append(('route', 10))
        app.reset_result()
        self.assertEqual(app.travel_route, ['3'])
        self.assertEqual(app.history, [])
        app.load_map('dijkstra')
        self.assertEqual(app.travel_route, ['1'])
        self.assertEqual(app.map_control.active, 'dijkstra')
        self.assertEqual(app.updates.qsize(), 0)

    def test_actual_worker_and_keyboard_start_finish(self):
        app = self.app
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        app.handle_events()
        deadline = time.perf_counter() + 5
        while app.running and time.perf_counter() < deadline:
            self.finish_animation()
            app.process_updates()
            time.sleep(.001)
        self.assertEqual(app.phase, 'done')
        self.assertEqual(app.best_cost, 15)
        self.assertEqual(len(app.history), 24)
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertFalse(app.handle_events())


if __name__ == '__main__':
    unittest.main()
