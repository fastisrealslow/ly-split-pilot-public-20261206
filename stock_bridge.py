"""Write and read back the isolated test inventory using GitHub Contents."""
import base64
import json
import subprocess
import sys
from pathlib import Path


def gh(*args, body=None):
    result = subprocess.run(['gh', *args], input=body, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def read(endpoint):
    # GitHub's public error body is not used to authorize a write.
    record = subprocess.run(['gh', 'api', '--include', endpoint], text=True, capture_output=True)
    headers, _, body = record.stdout.partition('\n\n')
    code = headers.splitlines()[0].split()[1]
    if code == '404':
        return None, {'schema': 1, 'items': {}, 'test_receipts': {}}
    record.check_returncode()
    remote = json.loads(body)
    return remote['sha'], json.loads(base64.b64decode(remote['content']))


def main():
    repository, row_path, report_path = sys.argv[1:]
    repo = gh('api', f'repos/{repository}')
    if repo['private'] is not True or repo['full_name'].casefold() != repository.casefold():
        raise ValueError('Stock storage must be the designated private test repository')
    row = json.loads(Path(row_path).read_text())
    digest = row['sha256']
    endpoint = f'repos/{repository}/contents/test-stock/inventory.json'
    sha, stock = read(endpoint)
    if stock['schema'] != 1:
        raise ValueError('Unexpected test inventory schema')
    added = int(digest not in stock['items'])
    if added:
        stock['items'][digest] = {
            **row, 'status': 'ready_test', 'release': 'stock-input-20261206',
            'eligible_for_production': False,
        }
        stock['test_receipts'][digest] = {'status': 'simulated', 'posted': False}
        encoded = base64.b64encode(json.dumps(stock, ensure_ascii=False).encode()).decode()
        body = {'message': 'Register verified video in test inventory', 'content': encoded}
        if sha:
            body['sha'] = sha
        gh('api', '-X', 'PUT', endpoint, '--input', '-', body=json.dumps(body))
    _, saved = read(endpoint)
    if saved != stock or digest not in saved['test_receipts']:
        raise ValueError('Private inventory did not survive readback')
    report = {'tested_stock_count': len(saved['items']), 'added': added,
              'simulated_receipt_count': len(saved['test_receipts']), 'posted': False}
    Path(report_path).write_text(json.dumps(report))


if __name__ == '__main__':
    main()
