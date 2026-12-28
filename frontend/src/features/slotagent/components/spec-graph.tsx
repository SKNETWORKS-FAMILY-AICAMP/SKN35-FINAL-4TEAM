import type { RegisterAgentRequest } from "@/types/contracts";

type Spec = RegisterAgentRequest["version"]["spec"];
type Edge = NonNullable<NonNullable<Spec["routing"]>["edges"]>[number];
type When = NonNullable<Edge["when"]>;

function whenText(when: When): string {
  if ("field" in when) return `${when.field} ${when.op} ${JSON.stringify(when.value)}`;
  return "all" in when ? when.all.map(whenText).join(" 그리고 ") : when.any.map(whenText).join(" 또는 ");
}

function edgeText(edge: Edge) {
  return [edge.parallel ? `${edge.parallel.join(", ")} 동시에 → ${edge.to}` : edge.to, edge.starts_with && `답이 ‘${edge.starts_with}’로 시작할 때`, edge.when && `${whenText(edge.when)}일 때`,
    edge.max_times && `최대 ${edge.max_times}번`].filter(Boolean).join(" · ");
}

/** 설정 파일에 적힌 역할과 연결. 등록 전에 파일이 뜻대로 읽혔는지 확인하는 용도라 고칠 수 없다. */
export function SpecGraph({ spec, model }: { spec: Spec; model: string }) {
  if (!spec.roles?.length) return null;
  const edges: Edge[] = spec.routing?.edges ?? spec.roles.slice(1).map((role, i) => ({ from: spec.roles![i].name, to: role.name }));
  return <section className="mt-6" aria-labelledby="spec-graph-title">
    <h2 id="spec-graph-title">에이전트 구조</h2>
    <p className="muted small mb-4">설정 파일에 적힌 역할과 실행 순서입니다. 바꾸려면 파일을 고쳐 다시 올려 주십시오.</p>
    <ol className="grid gap-3">{spec.roles.map((role) => <li key={role.name}>
      <b>{role.name}</b> <span className="small muted">{role.model ?? model}{role.provider ? ` (${role.provider})` : ""}{role.temperature !== undefined ? ` · 온도 ${role.temperature}` : ""}{role.reasoning_effort ? ` · 추론 ${role.reasoning_effort}` : ""} · 도구 {role.tools.length}개{role.receive_tool_results ? " · 앞 노드의 도구 결과도 받음" : ""}{role.entry ? " · 시작" : ""}{role.final ? " · 답 제출" : ""}</span>
      {edges.filter((edge) => edge.from === role.name).map((edge, i) => <p className="small" key={i}>→ {edgeText(edge)}</p>)}
    </li>)}</ol>
  </section>;
}
