import { rangeText, signed, type Range } from "../mocks/example-verdict";

const at = (value: number) => `${((value + 30) / 80) * 100}%`; // 축은 -30 ~ +50%p

/** 정답률 차이가 흔들리는 범위. 홈과 결과 화면이 같이 쓴다. */
export function RangeFigure({ range }: { range: Range }) {
  return <figure className="range-figure">
    <div className="range-axis" aria-hidden="true">
      <i className="limit-zone" style={{ right: `calc(100% - ${at(-5)})` }} />
      <i className="five" style={{ left: at(-5) }} /><i className="zero" style={{ left: at(0) }} />
      <b style={{ left: at(range.from), right: `calc(100% - ${at(range.to)})` }} />
      <span className="end" style={{ left: at(range.from) }}>{signed(range.from, 1)}%p</span><span className="end" style={{ left: at(range.to) }}>{signed(range.to, 1)}%p</span>
      <em className="line-label five-label" style={{ left: at(-5) }}>허용 한도 −5%p</em><em className="line-label zero-label" style={{ left: at(0) }}>0 · 지금과 같음</em>
    </div>
    <figcaption>정답률 차이가 흔들리는 범위는 {rangeText(range)}입니다. 막대가 허용 한도(−5%p)보다 오른쪽에 있으면 크게 나빠지지 않는다는 뜻입니다. 예시 기록의 값입니다.</figcaption>
  </figure>;
}
