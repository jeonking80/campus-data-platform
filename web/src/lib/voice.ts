import { useEffect, useRef, useState, useSyncExternalStore } from 'react'

/** 브라우저의 음성 인식. TypeScript에 아직 정의가 없어 쓰는 것만 적는다 */
type Recognition = {
  lang: string
  interimResults: boolean
  onstart: () => void
  onresult: (event: { results: SpeechRecognitionResultList }) => void
  onerror: (event: { error: string }) => void
  onend: () => void
  start: () => void
  stop: () => void
  abort: () => void
}
type Browser = { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition; speechSynthesis?: SpeechSynthesis }

const recognizer = () => (window as Browser).SpeechRecognition ?? (window as Browser).webkitSpeechRecognition
/** 브라우저에 기능이 있는지. 서버에서 그릴 때는 모르므로 null */
const useSupport = (check: () => boolean) => useSyncExternalStore<boolean | null>(() => () => {}, check, () => null)

const DENIED = '마이크 사용이 허용되지 않아 말로 물을 수 없습니다. 브라우저의 설정에서 허용하거나 글로 물어보세요.'
const UNHEARD = '말소리를 알아듣지 못했습니다. 다시 말하거나 글로 물어보세요.'
const BROKEN = '이 브라우저의 음성 인식을 지금 쓸 수 없습니다. 글로 물어보세요.'
const PROBLEMS: { [error: string]: string } = { 'not-allowed': DENIED, 'service-not-allowed': DENIED, 'audio-capture': '마이크를 찾지 못했습니다. 글로 물어보세요.', 'no-speech': UNHEARD, aborted: UNHEARD }

export type Listening = 'off' | 'starting' | 'listening' | 'closing'

/** 말을 글로 바꾼다. 말소리는 브라우저가 다루며 이 코드는 글만 받는다. done에는 쓸 수 없었던 이유를 넘긴다 */
export function useListen(heard: (text: string) => void, done: (problem: string | null) => void) {
  const supported = useSupport(() => !!recognizer())
  const [state, setState] = useState<Listening>('off')
  const current = useRef<Recognition | null>(null)
  const cancel = () => {
    const old = current.current
    current.current = null // 그만둔 뒤에 늦게 오는 결과는 받지 않는다
    old?.abort()
    setState('off')
  }
  useEffect(() => cancel, [])

  const start = () => {
    const speech = new (recognizer()!)()
    let [text, problem] = ['', '']
    const finish = () => {
      if (current.current !== speech) return
      current.current = null
      setState('off')
      done(problem || (text ? null : UNHEARD))
    }
    current.current = speech
    setState('starting')
    speech.lang = 'ko-KR'
    speech.interimResults = true
    speech.onstart = () => current.current === speech && setState('listening')
    speech.onresult = ({ results }) => {
      if (current.current !== speech) return
      text = Array.from(results, (r) => r[0]?.transcript ?? '').join('').trim()
      if (text) heard(text)
    }
    speech.onerror = ({ error }) => (problem = PROBLEMS[error] ?? BROKEN)
    speech.onend = finish
    try {
      speech.start()
    } catch {
      problem = BROKEN
      finish()
    }
  }
  /** 듣는 중이면 거기까지를 글로 바꾸고, 응답이 없는 브라우저면 그만둔다 */
  const stop = () => {
    if (state !== 'listening') return cancel()
    setState('closing')
    current.current?.stop()
  }
  return { supported, state, start, stop }
}

/** 글을 소리로 읽는다. 한 번에 하나만 읽는다 */
export function useSpeak() {
  const supported = useSupport(() => 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window)
  const [reading, setReading] = useState<number | null>(null)
  const [problem, setProblem] = useState<{ id: number; text: string } | null>(null)
  // 끝날 때까지 쥐고 있지 않으면 크롬이 버려서 끝난 것을 알 수 없다
  const current = useRef<SpeechSynthesisUtterance[] | null>(null)
  const stop = () => {
    if (current.current) speechSynthesis.cancel()
    current.current = null
    setReading(null)
  }
  useEffect(() => {
    // 크롬은 처음 물을 때부터 목소리를 준비한다
    if ('speechSynthesis' in window) speechSynthesis.getVoices()
    return stop
  }, [])

  const read = (id: number, lines: string[]) => {
    stop()
    setProblem(null)
    const all = speechSynthesis.getVoices()
    const korean = all.filter((v) => /^ko/i.test(v.lang))
    // 다른 언어의 목소리는 숫자만 읽거나 단위를 빼고 읽는다
    if (all.length && !korean.length) return setProblem({ id, text: '이 기기에 한국어 목소리가 없어 읽을 수 없습니다. 글로 확인하세요.' })
    const voice = korean.find((v) => v.localService) ?? korean[0]
    const parts = lines.map((line) => Object.assign(new SpeechSynthesisUtterance(line), { lang: 'ko-KR' }, voice && { voice }))
    current.current = parts
    setReading(id)
    for (const part of parts) {
      part.onend = () => current.current === parts && part === parts.at(-1) && stop()
      part.onerror = () => {
        if (current.current !== parts) return
        stop()
        setProblem({ id, text: '소리로 읽지 못했습니다. 글로 확인하세요.' })
      }
      speechSynthesis.speak(part)
    }
  }
  return { supported, reading, problem, read, stop }
}
