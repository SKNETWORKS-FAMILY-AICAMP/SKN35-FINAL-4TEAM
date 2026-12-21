import { rangeText, signed, type Range } from "../mocks/example-verdict";

const at = (value: number) => `${((value + 30) / 80) * 100}%`; // 축은 -30 ~ +50%p

/** 정답률 차이가 흔들리는 범위. 홈과 결과 화면이 같이 쓴다. */
export function RangeFigure({ range }: { range: Range }) {
  return <figure className="range-figure">
    <div className="range-axis" aria-hidden="true">
      <i className="five" style={{ left: at(-5) }} /><i className="zero" style={{ left: at(0) }} />
      <b style={{ left: at(range.from), right: `calc(100% - ${at(range.to)})` }} />
      <span style={{ left: at(range.from) }}>{signed(range.from, 1)}</span><span style={{ left: at(range.to) }}>{signed(range.to, 1)}%p</span>
    </div>
    <figcaption>정답률 차이가 흔들리는 범위는 {rangeText(range)}예요. 실선은 지금 도구와 같은 점수, 점선은 5%p 낮은 점수예요. 공유 데모에 있던 예시 값이고, 다시 계산한 신뢰구간은 아니에요.</figcaption>
  </figure>;
}
