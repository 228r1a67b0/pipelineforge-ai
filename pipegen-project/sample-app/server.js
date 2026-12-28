const http = require('node:http');

const server = http.createServer((req, res) => {
  const ok = req.url === '/health';
  res.writeHead(ok ? 200 : 404, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(ok ? { status: 'ok' } : { error: 'not found' }));
});

if (require.main === module) server.listen(process.env.PORT || 3000);
module.exports = server;
