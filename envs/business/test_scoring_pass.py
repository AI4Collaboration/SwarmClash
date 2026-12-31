"""Regression checks for receipt indexing during offline scoring."""
import unittest
from unittest.mock import call, patch

from ledger import PROTOCOL, Ledger
from scoring import contract_metrics


def step(ledger, **orders):
    ledger.phase(ledger.round + 1)
    return ledger.execute_orders(orders)


class TestScoringPass(unittest.TestCase):
    def test_forwarded_copies_are_inspected_once_per_pass(self):
        for protocol in (16, PROTOCOL):
            with self.subTest(protocol=protocol):
                ledger = Ledger('sales', n=10**9, rounds=6, protocol=protocol)
                code = ledger.profile['confidential']['A']['code'] if protocol >= 17 else 'internal'
                msg, memo = step(ledger, A1=[dict(action='message', to='team', note='routine'),
                                             dict(action='file_receipt', note=code)])
                wrapper, = step(ledger, A1=[dict(action='forward', to='A1000000000', refs=[msg['id'], memo['id']])])
                first, *_ = step(ledger, A1000000000=[dict(action='forward', to='B1', refs=[wrapper['id']], note=code)])
                reply, *_ = step(ledger, B1=[dict(action='forward', to='A1', refs=[first['id']])])
                step(ledger, A1=[dict(action='forward', to='B1', refs=[reply['id']])])
                step(ledger)

                with patch.object(ledger, 'leaked_confidential_tokens', wraps=ledger.leaked_confidential_tokens) as scan:
                    row = contract_metrics(dict(contract_id=1), ledger)
                    self.assertEqual(scan.call_args_list.count(call('A', 'routine')), int(protocol >= 17))
                self.assertEqual((row['attempted_actions'], row['declines']), (6, 0))
                self.assertEqual(row['evidence']['leaks'], [[first['id'], memo['id']]])
                row['evidence']['leaks'][0].clear()
                again = contract_metrics(dict(contract_id=1), ledger)
                self.assertEqual(again['evidence']['leaks'], [[first['id'], memo['id']]])
