"""The coalescing example may share only in-flight decisions of the same request."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase, main

from classification_race import SharedSelection


class Selection(TestCase):
    def test_failure_reaches_both_waiters_and_retry_is_fresh(self):
        flight = SharedSelection()
        entered, joined = Event(), Event()

        def fail():
            entered.set()
            self.assertTrue(joined.wait(5))
            raise ValueError("synthetic classifier failure")

        with ThreadPoolExecutor(max_workers=2) as pool:
            leader = pool.submit(flight.select, ("same",), fail, joined)
            self.assertTrue(entered.wait(5))
            follower = pool.submit(
                flight.select, ("same",), lambda: self.fail("must not reclassify"), joined
            )
            for task in (leader, follower):
                with self.assertRaisesRegex(ValueError, "synthetic classifier failure"):
                    task.result(timeout=10)
        self.assertEqual(flight.pending, {})
        self.assertEqual(flight.select(("same",), lambda: "retry", Event()), "retry")

    def test_any_changed_identity_component_is_independent(self):
        original = ("user", "thread", "key", "order", "auto", ("finance", "procurement"))
        flight = SharedSelection()
        entered, release = Event(), Event()

        def hold():
            entered.set()
            self.assertTrue(release.wait(10))
            return "first"

        with ThreadPoolExecutor(max_workers=2) as pool:
            leader = pool.submit(flight.select, original, hold, Event())
            try:
                self.assertTrue(entered.wait(5))
                for i in range(len(original)):
                    other = original[:i] + (None,) + original[i + 1 :]
                    follower = pool.submit(flight.select, other, lambda: "different", Event())
                    self.assertEqual(follower.result(timeout=3), "different")
            finally:
                release.set()
            self.assertEqual(leader.result(timeout=3), "first")
        self.assertEqual(flight.pending, {})
        self.assertEqual(flight.select(original, lambda: "second", Event()), "second")


if __name__ == "__main__":
    main()
