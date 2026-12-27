// 가짜 LLM. 시험이 질문마다 정해 둔 답을 차례로 돌려주고, 받은 요청을 그대로 모아 둔다. 바깥과 통신하지 않는다
import { createServer } from 'node:http'
import { json } from 'node:stream/consumers'

const [scripts, seen] = [new Map(), new Map()]

createServer(async (request, response) => {
  const url = new URL(request.url, 'http://fake')
  const send = (status, body) => response.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify(body))
  if (request.method === 'GET') return send(200, seen.get(url.searchParams.get('question')) ?? [])
  const body = await json(request)
  if (url.pathname === '/script') {
    scripts.set(body.question, body.replies)
    return send(200, {})
  }
  const question = body.messages?.[1]?.content
  seen.set(question, [...(seen.get(question) ?? []), { key: request.headers.authorization, body }])
  const { status = 200, wait = 0, content = null, calls } = scripts.get(question)?.shift() ?? { status: 500 }
  await new Promise((done) => setTimeout(done, wait))
  if (status !== 200) return send(status, { error: question })
  const tool_calls = calls?.map(([name, input], i) => ({ id: `call${i}`, type: 'function', function: { name, arguments: typeof input === 'string' ? input : JSON.stringify(input) } }))
  send(200, { choices: [{ message: { role: 'assistant', content, tool_calls } }] })
}).listen(Number(process.argv[2]), '127.0.0.1')
