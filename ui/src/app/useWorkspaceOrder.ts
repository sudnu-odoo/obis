import { useCallback, useEffect, useMemo, useState } from "react";
import type { ProjectInfo } from "../lib/types";

type Order = { projects: string[]; sessions: string[] };
const KEY = "workspace-order";

function readOrder(): Order {
  try {
    const value = JSON.parse(localStorage.getItem(KEY) ?? "null");
    const names = (items: unknown): string[] =>
      Array.isArray(items)
        ? [...new Set(items.filter((item): item is string => typeof item === "string"))]
        : [];
    return { projects: names(value?.projects), sessions: names(value?.sessions) };
  } catch {
    return { projects: [], sessions: [] };
  }
}

function reconcile(saved: string[], available: string[]) {
  const valid = new Set(available);
  const known = new Set(saved);
  return [...saved.filter((name) => valid.has(name)), ...available.filter((name) => !known.has(name))];
}

function move(items: string[], source: string, target: string, after: boolean) {
  if (source === target || !items.includes(source) || !items.includes(target)) return items;
  const next = items.filter((item) => item !== source);
  next.splice(next.indexOf(target) + Number(after), 0, source);
  return next;
}

/** Where each item stands in a list; unknown ones come last. */
function positions(items: string[]) {
  const rank = new Map(items.map((item, index) => [item, index]));
  return (item: string) => rank.get(item) ?? Number.MAX_SAFE_INTEGER;
}

export function useWorkspaceOrder(projects: ProjectInfo[]) {
  const [order, setOrder] = useState(readOrder);
  useEffect(() => {
    if (!projects.length) return;
    setOrder((current) => {
      const next = {
        projects: reconcile(
          current.projects,
          projects.map((project) => project.name),
        ),
        sessions: reconcile(
          current.sessions,
          projects.flatMap((project) => project.sessions.map((session) => session.id)),
        ),
      };
      return JSON.stringify(next) === JSON.stringify(current) ? current : next;
    });
  }, [projects]);
  useEffect(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(order));
    } catch {
      // Ordering remains available for this run when browser storage is unavailable.
    }
  }, [order]);

  const addProject = useCallback(
    (name: string) =>
      setOrder((current) => ({
        ...current,
        projects: [name, ...current.projects.filter((item) => item !== name)],
      })),
    [],
  );
  const addSession = useCallback(
    (id: string) =>
      setOrder((current) => ({
        ...current,
        sessions: [id, ...current.sessions.filter((item) => item !== id)],
      })),
    [],
  );
  const reorderProject = useCallback(
    (source: string, target: string, after = false) =>
      setOrder((current) => ({ ...current, projects: move(current.projects, source, target, after) })),
    [],
  );
  const reorderSession = useCallback(
    (source: string, target: string, after = false) =>
      setOrder((current) => ({ ...current, sessions: move(current.sessions, source, target, after) })),
    [],
  );
  // The same list until something in it changes: readers reload on a new one.
  const { sorted, sessionPosition } = useMemo(() => {
    const projectPosition = positions(order.projects);
    const sessionPosition = positions(order.sessions);
    const sorted = [...projects]
      .sort((a, b) => projectPosition(a.name) - projectPosition(b.name))
      .map((project) => ({
        ...project,
        sessions: [...project.sessions].sort((a, b) => sessionPosition(a.id) - sessionPosition(b.id)),
      }));
    return { sorted, sessionPosition };
  }, [projects, order]);
  return { projects: sorted, addProject, addSession, reorderProject, reorderSession, sessionPosition };
}
