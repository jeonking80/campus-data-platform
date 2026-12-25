import { type Release, SOURCES } from '@/lib/dashboard'

const time = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' })

/** 언제의 데이터인지와 갱신이 실패했는지. 지표가 있는 모든 화면의 맨 위에 둔다 */
export function ReleaseStatus({ release, version }: { release: Release; version?: number }) {
  const { asOf, publishedAt, industryReceivedAt, failure } = release
  return (
    <>
      <dl className="facts">
        <div>
          <dt>데이터 기준일</dt>
          <dd>{asOf ?? '데이터 없음'}</dd>
        </div>
        {publishedAt && (
          <div>
            <dt>게시 시각</dt>
            <dd>{time.format(publishedAt)}</dd>
          </div>
        )}
        {asOf && (
          <div>
            <dt>산학협력 실적 파일</dt>
            <dd>{industryReceivedAt ? `${time.format(industryReceivedAt)} 받음` : '받은 파일 없음'}</dd>
          </div>
        )}
        {version !== undefined && (
          <div>
            <dt>산식 버전</dt>
            <dd>{version}</dd>
          </div>
        )}
      </dl>
      {failure && (
        <p className="alert" role="status">
          <strong>갱신 실패</strong> {failure.asOf} 처리가 끝나지 않았습니다. 실패한 원천: {failure.sources.map((s) => SOURCES[s] ?? s).join(', ')}.{' '}
          {asOf ? `아래는 ${asOf} 기준의 직전 결과입니다.` : '아직 게시한 결과가 없습니다.'}
        </p>
      )}
    </>
  )
}
