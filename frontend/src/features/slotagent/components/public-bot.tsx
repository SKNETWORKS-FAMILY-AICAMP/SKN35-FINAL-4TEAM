"use client";

import { defaultDesign, sampleAgent, type DemoComparison } from "../mocks/demo";
import { DemoChat } from "./demo-chat";

// 소개 페이지(평가 방법·자주 묻는 질문·문의·요금제)에도 SlotBot 을 띄운다. 로그인 페이지에는 두지 않는다.
// 홈과 같은 예시 비교(slotagent-app.tsx 의 exampleComparison)를 기준으로 답한다. 값이 바뀌면 같이 고친다.
const example: DemoComparison = { id: "example", agent: { ...sampleAgent }, candidates: ["C", "A"], preference: "cost", targets: ["run"], date: "", dailyCalls: 300, design: { ...defaultDesign } };

export function PublicBot() {
  return <DemoChat home getComparison={() => example} />;
}
