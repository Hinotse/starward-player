import unittest

from result_gate import ResultGate


class ResultGateTests(unittest.TestCase):
    def test_late_result_does_not_restart_direct_track(self):
        gate = ResultGate()
        gate.attach(10)
        self.assertTrue(gate.allows_result('RESULT_WIN'))
        gate.played('RESULT_WIN')
        self.assertFalse(gate.allows_result('RESULT_WIN'))
        self.assertFalse(gate.allows_result('RESULT_LOSE'))
        self.assertTrue(gate.allows_result('LOBBY'))

    def test_new_match_rearms_and_same_attachment_does_not(self):
        gate = ResultGate()
        gate.attach(10)
        gate.played('RESULT_LOSE')
        gate.attach(10)
        self.assertFalse(gate.allows_result('RESULT_LOSE'))
        gate.attach(11)
        self.assertTrue(gate.allows_result('RESULT_WIN'))

    def test_log_fallback_and_new_log_match(self):
        gate = ResultGate()
        self.assertTrue(gate.allows_result('RESULT_LOSE'))
        gate.played('RESULT_LOSE')
        self.assertFalse(gate.allows_result('RESULT_LOSE'))
        gate.new_log_battle()
        self.assertTrue(gate.allows_result('RESULT_WIN'))


if __name__ == '__main__':
    unittest.main()
