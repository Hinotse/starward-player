import unittest

from outcome_observer import OutcomeDetector


def sample(team=1, result=None, battle=1, state=7):
    return dict(ready=True, battle_id=battle, component=battle*100, self_team=team,
                team_result=result, battle_state=state, team_life=(3000, 0),
                server_end=False, server_result=False)


class OutcomeTests(unittest.TestCase):
    def test_both_team_perspectives(self):
        for team, result, expected in [(1, (1, 0), "victory"), (1, (0, 1), "defeat"),
                                       (2, (1, 0), "defeat"), (2, (0, 1), "victory")]:
            with self.subTest(team=team, result=result):
                detector = OutcomeDetector()
                detector.update(sample(team=team))
                self.assertEqual(detector.update(sample(team=team, result=result)), [])
                events = detector.update(sample(team=team, result=result))
                self.assertEqual(events[0]["outcome"], expected)
                self.assertFalse(events[0]["server_result"])
                self.assertEqual(detector.update(sample(team=team, result=result)), [])

    def test_attach_after_finish_does_not_replay(self):
        detector = OutcomeDetector()
        self.assertTrue(detector.update(sample(result=(1, 0)))[0]["already_finished"])
        self.assertEqual(detector.update(sample(result=(1, 0))), [])

    def test_double_defeat_requires_finished_state(self):
        detector = OutcomeDetector()
        detector.update(sample())
        detector.update(sample(result=(0, 0)))
        self.assertEqual(detector.update(sample(result=(0, 0))), [])
        self.assertEqual(detector.update(sample(result=(0, 0), state=9))[0]["outcome"], "defeat")

    def test_transient_partial_value_is_not_committed(self):
        detector = OutcomeDetector()
        detector.update(sample())
        detector.update(sample(result=(0, 0)))
        self.assertEqual(detector.update(sample(result=(1, 0))), [])
        self.assertEqual(detector.update(sample(result=(1, 0)))[0]["outcome"], "victory")

    def test_new_battle_rearms(self):
        detector = OutcomeDetector()
        for battle in [1, 2]:
            detector.update(sample(battle=battle))
            detector.update(sample(battle=battle, result=(0, 1)))
            self.assertEqual(detector.update(sample(battle=battle, result=(0, 1)))[0]["outcome"], "defeat")


if __name__ == "__main__":
    unittest.main()
