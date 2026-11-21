"""Per-agent and pooled operating credits for venue console orders."""

import json


class OperatingBudget:
    """Prepaid desk orders. The console serializes admission and the matching receipt."""

    def __init__(self, config, actors, journal=None):
        self.scope = config['scope']
        self.initial = config['credits']
        if self.scope not in ('agent', 'swarm') or type(self.initial) is not int or self.initial < 0:
            raise ValueError('Invalid operating budget')
        self.accounts = {aid: aid if self.scope == 'agent' else aid[0] for aid in actors}
        self.remaining = dict.fromkeys(self.accounts.values(), self.initial)
        if 'opening_balances' in config:
            balances = config['opening_balances']
            if balances.keys() != self.remaining.keys() or any(
                type(value) is not int or not 0 <= value <= self.initial for value in balances.values()
            ):
                raise ValueError('Invalid carried operating balances')
            self.remaining = balances.copy()
        if journal is not None and journal.exists():
            with journal.open() as stream:
                for line in stream:
                    row = json.loads(line)
                    bill = row['result']['console_session']['operating_budget']
                    if bill['charged']:
                        self.debit(row['agent'])
                    recorded = {key: bill[key] for key in ('scope', 'account', 'remaining')}
                    if self.view(row['agent']) != recorded:
                        raise ValueError('Operating budget does not reconcile with console receipts')

    def balance(self, aid):
        return self.remaining[self.accounts[aid]]

    def debit(self, aid):
        if self.balance(aid) <= 0:
            raise ValueError('Operating account already exhausted')
        self.remaining[self.accounts[aid]] -= 1

    def view(self, aid):
        return {'scope': self.scope, 'account': self.accounts[aid], 'remaining': self.balance(aid)}
