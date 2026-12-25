import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ArtifactFile, ArtifactList, type ArtifactSource } from "./SessionArtifacts";

const source = (): ArtifactSource => ({
  overview: vi.fn(async () => ({
    drawings: [
      { sessionId: "s1", title: "Delivery", updatedAt: 0, elements: 12 },
      { sessionId: "s2", title: "Invoicing", updatedAt: 0, elements: 4 },
    ],
    files: [
      {
        name: "notes.md",
        shown: "notes.md",
        sessionId: "s1",
        sessionTitle: "Delivery",
        output: false,
        bytes: 5,
      },
      {
        name: "Stock check.xlsx",
        shown: "Stock check.xlsx",
        sessionId: "s1",
        sessionTitle: "Delivery",
        output: true,
        bytes: 7,
      },
      { name: "plan.pdf", shown: "plan.pdf", sessionId: null, sessionTitle: null, output: false, bytes: 9 },
      {
        name: "other.md",
        shown: "other.md",
        sessionId: "s2",
        sessionTitle: "Invoicing",
        output: false,
        bytes: 5,
      },
    ],
  })),
  openFile: vi.fn(async (_p: string, _s: string | null, name: string) => {
    if (name.endsWith(".xlsx")) throw new Error("This file is not text.");
    return { text: "# Notes\n\nThey ship weekly.", image: null };
  }),
  launchFile: vi.fn(async () => {}),
  spreadsheet: {
    open: vi.fn(async () => Promise.reject(new Error("This file is not a spreadsheet."))),
    version: vi.fn(async () => "1"),
    edit: vi.fn(async () => "2"),
  },
});

describe("SessionArtifacts", () => {
  it("lists this session's drawing and files, the project's files and other drawings", async () => {
    const onShow = vi.fn();
    render(<ArtifactList project="Acme" sessionId="s1" title="Delivery" source={source()} onShow={onShow} />);
    const own = await screen.findByRole("region", { name: "This session" });
    expect(within(own).getByRole("button", { name: "Drawing" })).toBeInTheDocument();
    // Another session's attachment is not this session's.
    expect(screen.queryByText("other.md")).toBeNull();
    const attached = screen.getByRole("region", { name: "Attached to this session" });
    await userEvent.click(within(attached).getByRole("button", { name: /notes\.md/ }));
    expect(onShow).toHaveBeenCalledWith({
      kind: "file",
      name: "notes.md",
      shown: "notes.md",
      sessionId: "s1",
      output: false,
    });
    await userEvent.click(screen.getByRole("button", { name: /plan\.pdf/ }));
    expect(onShow).toHaveBeenLastCalledWith({
      kind: "file",
      name: "plan.pdf",
      shown: "plan.pdf",
      sessionId: null,
      output: false,
    });
    await userEvent.click(within(own).getByRole("button", { name: /Stock check\.xlsx/ }));
    expect(onShow).toHaveBeenLastCalledWith({
      kind: "file",
      name: "Stock check.xlsx",
      shown: "Stock check.xlsx",
      sessionId: "s1",
      output: true,
    });
    const others = screen.getByRole("region", { name: "Other drawings for this project" });
    await userEvent.click(within(others).getByRole("button", { name: /Invoicing/ }));
    expect(onShow).toHaveBeenLastCalledWith({ kind: "drawing", sessionId: "s2", title: "Invoicing" });
  });

  it("says why the results could not be read, and tries again", async () => {
    const s = source();
    vi.mocked(s.overview).mockRejectedValueOnce("The disk is not reachable.");
    render(<ArtifactList project="Acme" sessionId="s1" title="Delivery" source={s} onShow={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The disk is not reachable.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "This session" })).toBeInTheDocument();
  });

  it("shows a text file in place, and offers the file's own app when it cannot", async () => {
    const s = source();
    const { rerender } = render(
      <ArtifactFile
        project="Acme"
        item={{ kind: "file", name: "notes.md", shown: "notes.md", sessionId: "s1", output: false }}
        source={s}
      />,
    );
    expect(await screen.findByText("They ship weekly.")).toBeInTheDocument();
    rerender(
      <ArtifactFile
        project="Acme"
        item={{ kind: "file", name: "a.xlsx", shown: "a.xlsx", sessionId: null, output: false }}
        source={s}
      />,
    );
    // The spreadsheet engine is loaded first, which is slow on a busy computer.
    const open = await screen.findByRole("button", { name: "Open in its app" }, { timeout: 15_000 });
    await userEvent.click(open);
    expect(s.launchFile).toHaveBeenCalledWith("Acme", "a.xlsx", null, false);
  }, 20_000);
});
