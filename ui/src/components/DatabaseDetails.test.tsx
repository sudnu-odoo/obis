import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import DatabaseDetails, { type DatabaseDetailsActions } from "./DatabaseDetails";
import type { ProjectContext } from "../lib/bindings/ProjectContext";
import type { ProjectDatabase } from "../lib/bindings/ProjectDatabase";

const OWNER = ".databases/specs_sales";

function actions() {
  let ctx: ProjectContext = {
    instructions: "",
    memory: "",
    databases: ["specs_sales"],
    files: [],
    modules: [],
    moduleFolders: [],
  } as never;
  let states: ProjectDatabase["moduleStates"] = [];
  const a = {
    ownCustomizations: vi.fn(async () => OWNER),
    load: vi.fn(async () => ctx),
    addModuleFolder: vi.fn(async (_o: string, path: string) => {
      const f = { path, modules: ["acme_sale"] };
      ctx = { ...ctx, moduleFolders: [f] };
      return f;
    }),
    installModules: vi.fn(async () => {
      states = [{ name: "acme_sale", state: { kind: "upToDate" } }];
    }),
    projectDatabases: vi.fn(
      async (): Promise<ProjectDatabase[]> => [
        {
          name: "specs_sales",
          label: "Sales demo",
          version: "19.0",
          enterprise: false,
          isDefault: false,
          clientModules: true,
          studio: true,
          running: false,
          lastUsed: 0,
          chats: 1,
          moduleStates: states,
          studioState: null,
          sizeBytes: 0,
          customLines: 0,
        },
      ],
    ),
    installCustomization: vi.fn(async () => {}),
    openDatabase: vi.fn(async () => {}),
    stopDatabase: vi.fn(async () => {}),
    setDefaultDatabase: vi.fn(async () => {}),
    pickFolder: vi.fn(async () => "/home/odoo/acme"),
    pickFile: vi.fn(async () => null),
  };
  return a as typeof a & DatabaseDetailsActions;
}

describe("DatabaseDetails", () => {
  it("adds custom modules to a database outside projects and installs them on it", async () => {
    const a = actions();
    render(
      <DatabaseDetails database="specs_sales" project={null} sessions={2} actions={a} onClose={() => {}} />,
    );

    expect(await screen.findByRole("button", { name: "View custom modules" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "View instructions" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "View custom modules" }));
    await userEvent.click(screen.getByRole("button", { name: "Add folder" }));

    expect(a.addModuleFolder).toHaveBeenCalledWith(OWNER, "/home/odoo/acme");
    await waitFor(() => expect(a.installModules).toHaveBeenCalledWith(OWNER));
    await userEvent.click(screen.getAllByRole("button", { name: "Close" })[0]);
    const states = await screen.findByRole("list", { name: "Custom modules" });
    expect(within(states).getByText("acme_sale")).toBeTruthy();
  });

  it("shows a project's database, its own facts and the project's customizations", async () => {
    const a = actions();
    render(
      <DatabaseDetails database="specs_sales" project="Acme" sessions={2} actions={a} onClose={() => {}} />,
    );
    const details = await screen.findByRole("region", { name: "Sales demo details" });
    expect(details).toHaveTextContent("19.0 Community");
    expect(details).toHaveTextContent("Sessions2");
    expect(a.ownCustomizations).not.toHaveBeenCalled();
    await userEvent.click(within(details).getByRole("button", { name: "Set as default" }));
    expect(a.setDefaultDatabase).toHaveBeenCalledWith("Acme", "specs_sales");
  });

  it("says so when the database is gone", async () => {
    const a = actions();
    a.projectDatabases.mockResolvedValue([]);
    render(
      <DatabaseDetails database="specs_sales" project="Acme" sessions={0} actions={a} onClose={() => {}} />,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer there");
  });
});
