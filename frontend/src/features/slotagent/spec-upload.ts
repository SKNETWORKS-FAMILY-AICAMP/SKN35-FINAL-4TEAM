import { JSON_SCHEMA, load } from "js-yaml";
import type { RegisterAgentRequest } from "@/types/contracts";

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
  if (file.size > maxBytes) throw new Error("1MB 이하의 설정 파일을 골라 주세요.");
  if (!/\.(json|ya?ml)$/i.test(file.name)) throw new Error("확장자가 .json, .yaml, .yml인 설정 파일을 골라 주세요.");

  const source = (await file.text()).replace(/^\uFEFF/, "");
  let value: unknown;
  try {
    value = /\.json$/i.test(file.name) ? JSON.parse(source) : load(source, { schema: JSON_SCHEMA });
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
    throw new Error("파일 내용을 읽지 못했어요. JSON·YAML 문법이 맞는지 확인해 주세요. YAML에서 같은 내용을 되풀이해 가리키는 참조(앵커·별칭)는 쓸 수 없어요.");
  }

  const version = object(value) && value.version;
  const spec = object(version) && version.spec;
  // Check fields consumed by the form. FastAPI validates the full contract before writing.
  if (!object(value) || typeof value.name !== "string" ||
      (value.purpose !== undefined && typeof value.purpose !== "string") ||
      !object(version) || version.connection_type !== connectionType || version.control_level !== "C2" ||
      !Object.values(modelProviders).some((provider) => provider === version.model_provider) ||
      typeof version.model !== "string" || typeof version.instructions !== "string" ||
      typeof version.temperature !== "number" || version.temperature < 0 || version.temperature > 2 ||
      !object(spec) || spec.schema_version !== 1 || !Array.isArray(spec.tools) || !spec.tools.length ||
      !spec.tools.every((tool) => object(tool) && typeof tool.name === "string" &&
        (tool.access === "read" || tool.access === "write"))) {
    throw new Error("설정 파일 형식이나 도구의 읽기·쓰기 값이 맞지 않아요. 화면의 예시 파일을 받아 고쳐 써 보세요.");
  }

  return value as unknown as RegisterAgentRequest;
}
