"""Unreleased candidate adapter: scoped retry provenance, not the active pilot server."""

import argparse
import asyncio
from pathlib import Path

from pilot_server import PilotData
from server import serve


class ReviewData(PilotData):
    def call(self, name, arguments):
        if name == 'query_issue_ids' and (not isinstance(arguments, dict) or arguments.get('source_id') != self.scope.get('scenario_id')):
            raise ValueError('Source does not match trusted task scope')
        result = super().call(name, arguments)
        if name == 'query_issue_ids':
            result = {**result, 'source_id': self.scope['scenario_id'], 'repo': arguments['repo']}
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--task-code', required=True)
    options = parser.parse_args()
    asyncio.run(serve(ReviewData(options.manifest, options.data_dir, options.task_code)))
