import { dump, JSON_SCHEMA, load } from "js-yaml";
import type { GithubSpecRequest, RegisterAgentRequest } from "@/types/contracts";

export const modelProviders = {
  Claude: "anthropic",
  GPT: "openai",
  Gemini: "google",
  DeepSeek: "deepseek",
} as const;

const maxBytes = 1024 * 1024;
const object = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === "object" && !Array.isArray(value);

export async function readAgentSpec(file: File, connectionType: "spec_upload" | "runner" = "spec_upload"): Promise<RegisterAgentRequest> {
  if (file.size > maxBytes) throw new Error("1MB 이하의 설정 파일을 골라 주십시오.");
  if (!/\.(json|ya?ml)$/i.test(file.name)) throw new Error("확장자가 .json, .yaml, .yml인 설정 파일을 골라 주십시오.");

  let value: unknown;
  try { value = parseSpecText(await file.text(), /\.json$/i.test(file.name) ? "json" : "yaml"); }
  catch (e) { throw new Error(`파일 ${e instanceof Error ? e.message : "내용을 읽지 못했습니다."}`); }
  const problem = specProblem(value, connectionType);
  if (problem) throw new Error(`설정 파일 형식이 맞지 않습니다. ${problem} 화면의 예시 파일과 비교해 고친 뒤 다시 올려 주십시오.`);
  return value as RegisterAgentRequest;
}

export type SpecFormat = "json" | "yaml";

/** JSON·YAML 글을 값으로 읽는다. 파일 올리기와 형식 안내 팝업의 변환기가 같은 검사를 쓴다. */
export function parseSpecText(text: string, format: SpecFormat): unknown {
  const source = text.replace(/^\uFEFF/, "");
  if (source.length > maxBytes) throw new Error("1MB 이하의 내용만 읽을 수 있습니다.");
  let value: unknown;
  try {
    value = format === "json" ? JSON.parse(source) : load(source, { schema: JSON_SCHEMA });
    // Bound YAML alias expansion before the result becomes a request body.
    const seen = new WeakSet();
    let characters = 0;
    JSON.stringify(value, (key, item: unknown) => {
      characters += key.length + (typeof item === "string" ? item.length : 1);
      if (characters > maxBytes) throw new Error();
      if (item && typeof item === "object") {
        if (seen.has(item)) throw new Error();
        seen.add(item);
      }
      if (typeof item === "number" && !Number.isFinite(item)) throw new Error();
      return item;
    });
  } catch {
    throw new Error(`내용을 읽지 못했습니다. ${format === "json" ? "JSON" : "YAML"} 문법이 맞는지 확인해 주십시오. YAML에서 같은 내용을 되풀이해 가리키는 참조(앵커·별칭)는 쓸 수 없습니다.`);
  }
  return value;
}

/** 읽은 값을 다른 형식의 글로 바꾼다. 브라우저 안에서만 바꾸고 어디에도 보내지 않는다. */
export function formatSpec(value: unknown, format: SpecFormat): string {
  return format === "json" ? `${JSON.stringify(value, null, 2)}\n` : dump(value, { schema: JSON_SCHEMA, lineWidth: -1, noRefs: true });
}

/** 등록 화면이 쓰는 칸에서 처음 틀린 것 하나. 없으면 빈 글. */
export function specProblem(value: unknown, connectionType: "spec_upload" | "runner"): string {
  // Check fields consumed by the form. FastAPI validates the full contract before writing.
  if (!object(value)) return "파일 맨 위에 name과 version이 있어야 합니다.";
  if (typeof value.name !== "string") return "name(에이전트 이름)을 글자로 적어 주십시오.";
  if (value.purpose !== undefined && typeof value.purpose !== "string") return "purpose(맡은 일)는 글자로 적어 주십시오.";
  const version = value.version;
  if (!object(version)) return "version 아래에 모델과 도구 정보를 적어 주십시오.";
  if (version.connection_type !== connectionType) return `이 등록 방식에서는 version.connection_type이 ${connectionType}이어야 합니다.`;
  if (version.control_level !== "C2") return "version.control_level은 C2로 적어 주십시오.";
  if (!Object.values(modelProviders).some((provider) => provider === version.model_provider)) return `version.model_provider는 ${Object.values(modelProviders).join(", ")} 중 하나여야 합니다.`;
  if (typeof version.model !== "string") return "version.model(모델 이름)을 글자로 적어 주십시오.";
  if (typeof version.instructions !== "string") return "version.instructions(기본 지시)를 글자로 적어 주십시오.";
  if (typeof version.temperature !== "number" || version.temperature < 0 || version.temperature > 2) return "version.temperature는 0~2 사이 숫자로 적어 주십시오.";
  const spec = version.spec;
  if (!object(spec)) return "version.spec 아래에 services와 tools를 적어 주십시오.";
  if (spec.schema_version !== 1) return "version.spec.schema_version은 1로 적어 주십시오.";
  if (!Array.isArray(spec.tools) || !spec.tools.length) return "version.spec.tools에 도구를 하나 이상 적어 주십시오.";
  for (const [i, tool] of spec.tools.entries()) {
    if (!object(tool) || typeof tool.name !== "string") return `${i + 1}번째 도구의 name을 글자로 적어 주십시오.`;
    if (tool.access !== "read" && tool.access !== "write") return `도구 ${tool.name}의 access는 read(읽기)나 write(쓰기)여야 합니다.`;
  }
  return "";
}

/** Parse a GitHub file page URL only to prefill editable fields. The server
 * constructs its own fixed-host URL; no supplied URL is ever fetched. */
export function parseGithubFileUrl(value: string): GithubSpecRequest {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "https:" || url.hostname !== "github.com" || url.port || url.username || url.password || url.search || url.hash) throw new Error();
    const parts = url.pathname.slice(1).split("/").map(decodeURIComponent);
    if (parts.length < 5 || parts[2] !== "blob" || parts.some((part) => !part || part === "." || part === ".." || /[\\/]/.test(part))) throw new Error();
    const [owner, repo, , ref, ...file] = parts;
    if (!/\.(json|ya?ml)$/i.test(file[file.length - 1])) throw new Error();
    return { repository: `${owner}/${repo}`, ref, path: file.join("/") };
  } catch {
    throw new Error("https://github.com/소유자/저장소/blob/브랜치/명세파일 형태의 JSON·YAML 파일 주소를 입력해 주십시오.");
  }
}
