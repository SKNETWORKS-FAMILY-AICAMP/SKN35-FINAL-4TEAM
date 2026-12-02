"""A/B review interface: broad lists versus explicit source-record filters, no computed answers."""

import argparse
import asyncio
import copy
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator
from server import PracticeData, serve


class FilterData(PracticeData):
    def __init__(self, manifest_path, data_dir):
        super().__init__(manifest_path, data_dir)
        self.tools = {name: copy.deepcopy(self.tools[name]) for name in
                      ['list_deployments', 'list_issues', 'list_operation_releases']}
        for name, base, filters in [
            ('query_deployments', 'list_deployments', ['environment', 'status', 'finished_from', 'finished_before']),
            ('query_issues', 'list_issues', ['state', 'label', 'unassigned', 'updated_before']),
        ]:
            tool = copy.deepcopy(self.tools[base])
            tool['name'] = name
            tool['input_schema']['required'] = ['repo']
            tool['input_schema']['minProperties'] = 2
            tool['input_schema']['properties'].update({key: {'type': 'boolean'} if key == 'unassigned'
                                                      else {'type': 'string', 'minLength': 1} for key in filters})
            tool['semantics'] = ('저장소와 조건 하나 이상을 지정해 원문 레코드를 조회합니다. 계산된 정답이나 정렬 결과를 제공하지 않습니다. '
                                 + ('environment/status는 정확 일치, finished_from 포함·finished_before 제외입니다. 시각은 timezone 필수입니다.'
                                    if name == 'query_deployments' else
                                    'state는 정확 일치, label은 포함, unassigned=true는 미배정/false는 배정입니다. updated_before는 경계 제외이며 timezone 필수입니다.'))
            self.tools[name] = tool

    @staticmethod
    def _time(value):
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError('Timezone required')
        return parsed

    def call(self, name, arguments):
        if name not in {'query_deployments', 'query_issues'}:
            return super().call(name, arguments)
        Draft202012Validator(self.tools[name]['input_schema']).validate(arguments)
        if 'finished_from' in arguments and 'finished_before' in arguments and self._time(arguments['finished_from']) >= self._time(arguments['finished_before']):
            raise ValueError('Nonempty ordered time interval required')
        base = 'list_deployments' if name == 'query_deployments' else 'list_issues'
        rows = super().call(base, {'repo': arguments['repo']})
        for key in ['environment', 'status', 'state']:
            if key in arguments:
                rows = [row for row in rows if row[key] == arguments[key]]
        if 'label' in arguments:
            rows = [row for row in rows if arguments['label'] in row['labels']]
        if 'unassigned' in arguments:
            rows = [row for row in rows if (not row['assignees']) == arguments['unassigned']]
        for arg, field, inclusive in [('finished_from', 'finished_at', True), ('finished_before', 'finished_at', False),
                                      ('updated_before', 'updated_at', False)]:
            if arg not in arguments:
                continue
            cutoff = self._time(arguments[arg])
            if any(field not in row for row in rows):
                raise ValueError('Time field unavailable; not an empty result')
            rows = [row for row in rows if (self._time(row[field]) >= cutoff if inclusive else self._time(row[field]) < cutoff)]
        return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('servers.json'))
    parser.add_argument('--data-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'data')
    options = parser.parse_args()
    asyncio.run(serve(FilterData(options.manifest, options.data_dir)))
