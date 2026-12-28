export type Dict = Record<string, string>;

/**
 * One area of the interface in both languages. The keys come from `tr`; a key
 * that `en` lacks or has on its own does not compile.
 */
export function messages<K extends string>(m: {
  tr: Record<K, string>;
  en: Record<NoInfer<K>, string>;
}): { tr: Record<K, string>; en: Record<K, string> } {
  return m;
}
