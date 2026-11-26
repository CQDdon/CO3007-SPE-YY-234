# Unit tests for LadderQueue and PriorityQueue bug fixes
import sys
import os
import unittest

# Ensure hk261_spe_BKsyspeEvsim is in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from bkitevsim.core.event import Event, create_event
from bkitevsim.queues.ladder_queue import LadderQueue
from bkitevsim.queues.priority_queue import PriorityQueue


class TestQueues(unittest.TestCase):
    def test_ladder_queue_wrap_around_fix(self):
        """Verify that events with timestamp > 1024 are NOT wrapped around to 0..1023 bucket index."""
        lq = LadderQueue(bucket_width=1.0, num_buckets=1024)
        e1 = create_event(50.0, 0, 1, "EVENT_50")
        e2 = create_event(1030.0, 0, 1, "EVENT_1030")
        e3 = create_event(5.0, 0, 1, "EVENT_5")
        e4 = create_event(2050.0, 0, 1, "EVENT_2050")
        e5 = create_event(1024.0, 0, 1, "EVENT_1024")

        # Push in random order
        lq.push(e2)
        lq.push(e1)
        lq.push(e4)
        lq.push(e3)
        lq.push(e5)

        self.assertEqual(lq.size(), 5)
        self.assertEqual(lq.peek_timestamp(), 5.0)
        self.assertEqual(lq.peek().timestamp, 5.0)

        # Pop order MUST be strictly ascending: 5.0, 50.0, 1024.0, 1030.0, 2050.0
        popped = []
        while not lq.is_empty():
            popped.append(lq.pop().timestamp)

        self.assertEqual(popped, [5.0, 50.0, 1024.0, 1030.0, 2050.0])
        self.assertEqual(lq.size(), 0)

    def test_ladder_queue_peek_timestamp(self):
        """Verify that peek_timestamp returns correct min timestamp without dead code."""
        lq = LadderQueue(bucket_width=1.0)
        self.assertIsNone(lq.peek_timestamp())
        self.assertIsNone(lq.peek())

        e1 = create_event(12.5, 0, 1, "EVT")
        lq.push(e1)
        self.assertEqual(lq.peek_timestamp(), 12.5)
        self.assertEqual(lq.peek().timestamp, 12.5)

        e0 = create_event(2.1, 0, 1, "EVT_EARLY")
        lq.push(e0)
        self.assertEqual(lq.peek_timestamp(), 2.1)
        self.assertEqual(lq.peek().timestamp, 2.1)

    def test_priority_queue_events(self):
        """Verify PriorityQueue with Event objects."""
        pq = PriorityQueue(bucket_width=1.0)
        e1 = create_event(50.0, 0, 1, "E50")
        e2 = create_event(1030.0, 0, 1, "E1030")
        e3 = create_event(1.0, 0, 1, "E1")

        pq.push(e2)
        pq.push(e1)
        pq.push(e3)

        self.assertEqual(pq.size(), 3)
        self.assertEqual(pq.peek_priority(), 1.0)

        self.assertEqual(pq.pop().timestamp, 1.0)
        self.assertEqual(pq.pop().timestamp, 50.0)
        self.assertEqual(pq.pop().timestamp, 1030.0)
        self.assertTrue(pq.is_empty())

    def test_priority_queue_mixed(self):
        """Verify PriorityQueue with both Event objects and arbitrary items with explicit priority."""
        pq = PriorityQueue(bucket_width=1.0)
        e1 = create_event(20.0, 0, 1, "EVENT_20")
        e2 = create_event(100.0, 0, 1, "EVENT_100")

        pq.push(e1)                       # Event at 20.0
        pq.push("non_event_5", priority=5.0) # Non-event at 5.0
        pq.push(e2)                       # Event at 100.0
        pq.push("non_event_50", priority=50.0)

        self.assertEqual(pq.size(), 4)
        self.assertEqual(pq.peek_priority(), 5.0)
        self.assertEqual(pq.peek(), "non_event_5")

        self.assertEqual(pq.pop(), "non_event_5")
        self.assertEqual(pq.pop().timestamp, 20.0)
        self.assertEqual(pq.pop(), "non_event_50")
        self.assertEqual(pq.pop().timestamp, 100.0)
        self.assertTrue(pq.is_empty())


if __name__ == '__main__':
    unittest.main()
