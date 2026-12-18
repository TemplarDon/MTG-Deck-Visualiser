/**
 * For `memo` on custom React Flow nodes that draw from `data` alone: while the physics moves a node, React Flow
 * moves its wrapper, so the node's content need not render again.
 */
export function sameData(before: { data: unknown }, after: { data: unknown }): boolean {
  return before.data === after.data;
}
