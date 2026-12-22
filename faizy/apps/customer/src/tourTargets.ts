// Parts of the real screens the app tour points at. A screen registers a
// view under a name; the tour asks where it is on the glass.

export type TourRect = { x: number; y: number; width: number; height: number };

type Measurable = { measureInWindow?: (done: (x: number, y: number, width: number, height: number) => void) => void };

const nodes = new Map<string, Measurable>();

export const tourRef = (name: string) => (node: unknown) => {
  if (node) nodes.set(name, node as Measurable);
  else nodes.delete(name);
};

export function measureTarget(name: string): Promise<TourRect | null> {
  const node = nodes.get(name);
  return new Promise((resolve) => {
    if (!node || typeof node.measureInWindow !== "function") { resolve(null); return; }
    try {
      node.measureInWindow((x, y, width, height) => resolve(width > 0 && height > 0 ? { x, y, width, height } : null));
    } catch { resolve(null); }
  });
}
