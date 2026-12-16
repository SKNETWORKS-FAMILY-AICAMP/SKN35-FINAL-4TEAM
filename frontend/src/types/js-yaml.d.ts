declare module "js-yaml" {
  export const JSON_SCHEMA: object;
  export function load(text: string, options: { schema: object }): unknown;
}
