const test = require('node:test');
const assert = require('node:assert');
const server = require('../server');

test('GET /health returns ok', async () => {
  await new Promise(resolve => server.listen(0, resolve));
  const res = await fetch(`http://127.0.0.1:${server.address().port}/health`);
  assert.strictEqual(res.status, 200);
  assert.deepStrictEqual(await res.json(), { status: 'ok' });
  server.close();
});
