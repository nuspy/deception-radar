// La rete ridotta del volto, la stessa del motore (radar/assets/mesh.json).
import mesh from "../../../radar/assets/mesh.json";

export interface MeshDef {
  subset: number[];
  edges: [number, number][];
  zones: string[];
  zone_of: string[];
  anchors: Record<string, number>;
}

export const MESH = mesh as unknown as MeshDef;
export const K = MESH.subset.length;
/** zona di ogni punto del sottoinsieme */
export const SUB_ZONE: string[] = MESH.subset.map((i) => MESH.zone_of[i]);
/** posizione nel sottoinsieme dei punti di riferimento */
export const SUB_INDEX: Record<number, number> = Object.fromEntries(MESH.subset.map((v, i) => [v, i]));

export function anchor(name: string): number {
  return SUB_INDEX[MESH.anchors[name]] ?? 0;
}
