import { useEffect, useState } from "react";

/** A set of names remembered on this computer under `key`. */
export function useRememberedNames(key: string) {
  const [names, setNames] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(key) ?? "[]") as string[]);
    } catch {
      return new Set();
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify([...names]));
    } catch {
      // Not remembered this time; nothing else depends on it.
    }
  }, [key, names]);
  const change = (edit: (next: Set<string>) => void) =>
    setNames((current) => {
      const next = new Set(current);
      edit(next);
      return next;
    });
  return {
    has: (name: string) => names.has(name),
    add: (name: string) => change((next) => next.add(name)),
    remove: (name: string) => change((next) => next.delete(name)),
    toggle: (name: string) => change((next) => (next.has(name) ? next.delete(name) : next.add(name))),
  };
}
