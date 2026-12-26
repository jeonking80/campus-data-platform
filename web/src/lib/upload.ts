import { spawn } from 'node:child_process'
import { join } from 'node:path'
import { buffer } from 'node:stream/consumers'

/** 받은 파일을 둘 폴더. 파이프라인이 있는 로컬에서만 정한다. 비어 있으면 파일을 받지 않는다 */
export const inbox = () => process.env.INDUSTRY_INBOX || null

const WAIT = 60_000

/**
 * 파일을 파이프라인의 명령에 넘긴다. 검사와 저장은 모두 pipeline/industry.py가 한다.
 * {표: 행 수}나 거부한 이유를 돌려준다. univ는 요청이 아니라 로그인한 계정에서 와야 한다.
 */
export async function submit(file: File, univ: string, folder: string): Promise<{ rows: Record<string, number> } | { rejected: string }> {
  const body = Buffer.from(await file.arrayBuffer())
  const child = spawn('uv', ['run', '--no-sync', 'python', '-m', 'pipeline.industry', '--univ', univ, '--inbox', folder], {
    cwd: join(/* turbopackIgnore: true */ process.cwd(), '..'),
    stdio: ['pipe', 'pipe', 'inherit'],
    timeout: WAIT,
  })
  const done = new Promise<number | null>((resolve, reject) => child.on('error', reject).on('close', resolve))
  child.stdin.on('error', () => {}) // 다 읽기 전에 끝난 것. 아래의 종료 코드로 알린다
  child.stdin.end(body)
  const [code, out] = await Promise.all([done, buffer(child.stdout)])
  if (code !== 0) throw new Error(`실적 파일을 검사하는 명령이 끝나지 않음 (종료 코드 ${code})`)
  return JSON.parse(out.toString())
}
