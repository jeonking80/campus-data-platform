import { ChevronLeft } from 'lucide-react'
import Link from 'next/link'
import type { ReactNode } from 'react'
import { SOURCES, type Release } from '@/lib/dashboard'
import { Terms, TipBox, TipRow } from './tip'

const time = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' })

type Props = {
  title: ReactNode
  /** 제목 옆 물음표의 도움말 */
  tip?: ReactNode
  /** 한 단계 위의 화면 */
  back?: { href: string; name: string }
  /** 제목 대신 보여줄 고르는 줄. 제목은 화면 낭독기에만 읽어준다 */
  tabs?: ReactNode
  release?: Release | null
  version?: number
  terms?: readonly (readonly [string, string])[]
  /** 연도나 기준일을 고르는 줄, 단추 */
  children?: ReactNode
}

/** 화면의 맨 위 한 줄. 왼쪽은 어디인지, 오른쪽은 언제의 무엇을 볼지 */
export function PageHead({ title, tip, back, tabs, release, version, terms, children }: Props) {
  return (
    <>
      <div className={`flex flex-wrap items-center justify-between gap-x-6 gap-y-2 ${tabs ? 'border-b border-line [&_.subtabs]:border-0' : 'min-h-9'}`}>
        {tabs ? (
          <>
            <h1 className="sr-only">{title}</h1>
            {tabs}
          </>
        ) : (
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
            {back && (
              <Link className="button small" href={back.href} prefetch={false}>
                <ChevronLeft size={15} aria-hidden="true" />
                {back.name}
              </Link>
            )}
            <TipRow id="page" tip={tip}>
              <h1>{title}</h1>
            </TipRow>
          </div>
        )}
        <div className={`flex flex-wrap items-center gap-2 ${tabs ? 'pb-1.5' : ''}`}>
          {terms && <Terms items={terms} />}
          {release && <ReleaseChip release={release} version={version} />}
          {children}
        </div>
      </div>
      {release?.failure && (
        <p className="alert" role="status">
          <strong>갱신 실패</strong> {release.failure.asOf} 처리가 끝나지 않았습니다. 실패한 원천: {release.failure.sources.map((s) => SOURCES[s] ?? s).join(', ')}.{' '}
          {release.asOf ? `아래는 ${release.asOf} 기준의 직전 결과입니다.` : '아직 게시한 결과가 없습니다.'}
        </p>
      )}
    </>
  )
}

/** 언제의 데이터인지. 가리키면 게시 시각과 파일, 산식 버전까지 보인다 */
function ReleaseChip({ release: { asOf, publishedAt, industryReceivedAt, failure }, version }: { release: Release; version?: number }) {
  return (
    <>
      <button type="button" className={`tip-word ${failure ? 'warn' : asOf ? 'good' : 'mute'}`} data-tip="release" aria-describedby="release">
        <span className="size-2 rounded-full bg-tone-mark" aria-hidden="true" />
        {asOf ? `${asOf} 기준` : '게시 전'}
      </button>
      <TipBox id="release">
        <dl className="facts">
          <dt>데이터 기준일</dt>
          <dd>{asOf ?? '데이터 없음'}</dd>
          {publishedAt && (
            <>
              <dt>게시 시각</dt>
              <dd>{time.format(publishedAt)}</dd>
            </>
          )}
          {asOf && (
            <>
              <dt>산학협력 실적 파일</dt>
              <dd>{industryReceivedAt ? `${time.format(industryReceivedAt)} 받음` : '받은 파일 없음'}</dd>
            </>
          )}
          {version !== undefined && (
            <>
              <dt>산식 버전</dt>
              <dd>{version}</dd>
            </>
          )}
        </dl>
      </TipBox>
    </>
  )
}
