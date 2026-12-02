import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App from "./App";
import ProjectManager from "./ProjectManager";
import AnimationManager from "./AnimationManager";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function response(data: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(data) });
}

describe("dashboard", () => {
  it("renders real system and project API responses", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) return response({ data: { status: "ok", database: "ok", database_path: "C:/StoryForgeData/storyforge.sqlite3", database_bytes: 2048, sqlite_version: "3.50.2", entities: [], storage_total_bytes: 100000, storage_free_bytes: 80000 } });
      if (url.endsWith("/api/v1/projects")) return response({ data: [{ id: "p1", name: "River Lantern", description: "A local project", status: "active" }] });
      return response({ data: [] });
    }));
    render(<App />);
    expect(await screen.findByText("River Lantern")).toBeInTheDocument();
    expect(screen.getByText("SQLite 3.50.2")).toBeInTheDocument();
    expect(screen.getAllByText("Connected")).toHaveLength(2);
    expect(screen.getByText("Nothing in production")).toBeInTheDocument();
  });

  it("shows API errors and allows navigation between workspace sections", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) return response({ error: { message: "API is offline" } }, false, 503);
      if (url.endsWith("/api/v1/projects")) return response({ error: { message: "Project store unavailable" } }, false, 503);
      return response({ data: [] });
    }));
    render(<App />);
    expect((await screen.findAllByText("Couldn’t load this information")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Storyboard" }));
    expect(screen.getByRole("heading", { name: "Scene manager" })).toBeInTheDocument();
    expect(screen.getByText(/choose a project to start planning its storyboard/i)).toBeInTheDocument();
  });

  it("opens and cancels the project confirmation dialog", async () => {
    vi.stubGlobal("fetch", vi.fn(() => response({ data: [] })));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("button", { name: /new project/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /new project/i }));
    expect(screen.getByRole("dialog", { name: "Create a project" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("loads a project and persists an episode through the manager form", async () => {
    let episodes: Array<{ id: string; project_id: string; number: number; title: string; status: string; synopsis: string | null; target_duration_minutes: number | null; progress: number }> = [];
    const project = { id: "p1", name: "River Lantern", description: "A tale", status: "active", language: "hi", genre: "folklore", target_duration_minutes: 18, creative_guidelines: "Keep the tone warm." };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/projects?status=all")) return response({ data: [project] });
      if (url.endsWith("/api/v1/projects/p1/episodes") && init?.method === "POST") {
        const payload = JSON.parse(String(init.body));
        episodes = [{ ...payload, id: "e1", project_id: "p1", status: "draft", progress: 0 }];
        return response({ data: episodes[0] });
      }
      if (url.endsWith("/api/v1/projects/p1/episodes")) return response({ data: episodes });
      if (url.endsWith("/api/v1/projects/p1")) return response({ data: project });
      return response({ data: [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ProjectManager section="Episodes" initialProjectId="p1" onSelectProject={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: /new episode/i }));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "The First Light" } });
    const dialog = screen.getByRole("dialog", { name: "Create an episode" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create episode" }));
    expect(await screen.findByText("The First Light")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/api/v1/projects/p1/episodes"), expect.objectContaining({ method: "POST" }));
  });
});

describe("animation workspace", () => {
  it("loads the selected project and shows an honest empty animation state", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/projects/p1/animation/scenes")) return response({ data: [] });
      if (url.endsWith("/api/v1/projects/p1/assets")) return response({ data: [] });
      if (url.endsWith("/api/v1/approvals?project_id=p1")) return response({ data: [] });
      return response({ data: [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AnimationManager projects={[{ id: "p1", name: "River Lantern", description: null, status: "active", language: "hi", genre: "drama", target_duration_minutes: 8, creative_guidelines: "" }]} selectedProject="p1" onSelectProject={() => undefined} />);
    expect(await screen.findByText("No saved animation scenes for this project yet.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Animation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save scene" })).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/api/v1/projects/p1/animation/scenes"), undefined);
  });
});
