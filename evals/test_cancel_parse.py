"""Cancellation never turns a partial adapter response into a prediction."""
import io
import threading
import unittest
from concurrent.futures import CancelledError
from unittest.mock import patch

import collect_predictions as collector


class CancelParseTests(unittest.TestCase):
    def test_stop_during_parsing_interrupts_before_the_next_line(self):
        stop = threading.Event()

        def lines():
            yield '{"case_id":"a","predicted_skill":null}\n'
            stop.set()
            yield '{"case_id":"b","predicted_skill":null}\n'
            self.fail("read more lines after cancellation")

        with self.assertRaises(CancelledError):
            collector.load_predictions(collector.checked_lines(lines(), stop),
                                       "batch", {"a": None, "b": None})

    def test_stopped_request_does_not_start_an_adapter(self):
        stop = threading.Event()
        stop.set()
        with patch.object(collector.subprocess, "Popen") as start, self.assertRaises(CancelledError):
            collector.collect_batch(["unused"], {"a": "prompt"}, 1.0, 1, stop)
        start.assert_not_called()

    def test_normal_and_invalid_responses_still_reach_the_parser(self):
        for valid in (True, False):
            with self.subTest(valid=valid):
                source = io.StringIO('{"case_id":"a","predicted_skill":null}\n' if valid else "invalid\n")
                lines = collector.checked_lines(source, threading.Event())
                if valid:
                    predictions = collector.load_predictions(lines, "batch", {"a": None})
                    self.assertEqual(predictions, {"a": "<none>"})
                else:
                    with self.assertRaises(ValueError):
                        collector.load_predictions(lines, "batch", {"a": None})


if __name__ == "__main__":
    unittest.main()
